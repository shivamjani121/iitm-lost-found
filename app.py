import os, re, secrets, mimetypes
from datetime import datetime
from difflib import SequenceMatcher
from functools import wraps
from urllib.parse import quote

import requests
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db_url = os.getenv("DATABASE_URL", "sqlite:///lost_found.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)
# Railway/Supabase commonly provide postgres URLs; psycopg2-binary is included.
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
db = SQLAlchemy(app)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
BUCKET_DEFAULT = "iitm-lost-found"


class Report(db.Model):
    __tablename__ = "report"
    id = db.Column(db.Integer, primary_key=True)
    report_type = db.Column(db.String(10), nullable=False)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(60), default="Other")
    location = db.Column(db.String(180), nullable=False)
    event_time = db.Column(db.String(80), nullable=False)
    reporter_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(25), nullable=False)
    image_url = db.Column(db.String(500))
    status = db.Column(db.String(20), default="pending")
    claim_note = db.Column(db.Text)  # retained for compatibility with the old database
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Claim(db.Model):
    __tablename__ = "claim"
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id", ondelete="CASCADE"), nullable=False)
    claimant_name = db.Column(db.String(100), nullable=False)
    claimant_phone = db.Column(db.String(25), nullable=False)
    claim_note = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default="pending", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    report = db.relationship("Report", backref=db.backref("claims", lazy=True, cascade="all, delete-orphan"))


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def upload_image(file):
    if not file or not file.filename:
        return None
    original = secure_filename(file.filename)
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Please upload a JPG, PNG or WEBP image.")
    data = file.read()
    if not data:
        raise ValueError("The selected image is empty.")
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("Image must be 8 MB or smaller.")

    supa_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    bucket = os.getenv("SUPABASE_BUCKET", BUCKET_DEFAULT).strip()
    if not supa_url or not service_key:
        raise ValueError("Supabase URL or service-role key is missing. Configure them in Railway variables.")
    filename = f"{secrets.token_hex(16)}.{ext}"
    endpoint = f"{supa_url}/storage/v1/object/{quote(bucket, safe='')}/{filename}"
    content_type = file.mimetype or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    try:
        response = requests.post(
            endpoint,
            headers={"Authorization": f"Bearer {service_key}", "apikey": service_key,
                     "Content-Type": content_type, "x-upsert": "false"},
            data=data, timeout=35
        )
        if not response.ok:
            app.logger.error("Supabase upload failed %s: %s", response.status_code, response.text[:500])
            raise ValueError(f"Image upload failed (HTTP {response.status_code}). Check bucket name and Storage settings.")
        # This URL requires the bucket to be public. For a private bucket, use signed URLs instead.
        return f"{supa_url}/storage/v1/object/public/{quote(bucket, safe='')}/{quote(filename, safe='')}"
    except requests.RequestException as exc:
        app.logger.exception("Supabase Storage request failed")
        raise ValueError("Could not connect to Supabase Storage.") from exc


def clean_text(value):
    return re.sub(r"[^a-z0-9 ]", " ", (value or "").lower()).strip()


def similarity(a, b):
    a, b = clean_text(a), clean_text(b)
    if not a or not b:
        return 0
    sequence = SequenceMatcher(None, a, b).ratio()
    wa, wb = set(a.split()), set(b.split())
    overlap = len(wa & wb) / max(1, len(wa | wb))
    return round((0.60 * sequence + 0.40 * overlap) * 100)


def find_matches(report, limit=12):
    opposite = "found" if report.report_type == "lost" else "lost"
    candidates = Report.query.filter_by(report_type=opposite).filter(
        Report.status.notin_(["rejected", "claimed"])
    ).order_by(Report.created_at.desc()).all()
    scored = []
    for candidate in candidates:
        title_score = similarity(report.title, candidate.title)
        detail_score = similarity(
            f"{report.description} {report.category} {report.location}",
            f"{candidate.description} {candidate.category} {candidate.location}"
        )
        category_score = 100 if (report.category or "").lower() == (candidate.category or "").lower() else 0
        score = round(title_score * 0.60 + detail_score * 0.30 + category_score * 0.10)
        if score >= 12:
            scored.append((score, candidate))
    return sorted(scored, key=lambda row: row[0], reverse=True)[:limit]


@app.context_processor
def inject_globals():
    return {"year": datetime.now().year}


@app.route("/")
def index():
    return render_template(
        "index.html",
        lost_count=Report.query.filter_by(report_type="lost").count(),
        found_count=Report.query.filter_by(report_type="found").count(),
        matched_count=Report.query.filter(Report.status.in_(["matched", "claimed"])).count()
    )


@app.route("/report/<kind>", methods=["GET", "POST"])
def report(kind):
    if kind not in ("lost", "found"):
        abort(404)
    if request.method == "POST":
        required = ["title", "description", "location", "event_time", "reporter_name", "phone"]
        if any(not request.form.get(key, "").strip() for key in required):
            flash("Please complete all required fields.", "error")
            return render_template("report.html", kind=kind)
        try:
            image_url = upload_image(request.files.get("image"))
            item = Report(
                report_type=kind,
                title=request.form["title"].strip()[:120],
                description=request.form["description"].strip(),
                category=request.form.get("category", "Other").strip()[:60] or "Other",
                location=request.form["location"].strip()[:180],
                event_time=request.form["event_time"].strip()[:80],
                reporter_name=request.form["reporter_name"].strip()[:100],
                phone=request.form["phone"].strip()[:25],
                image_url=image_url,
                status="pending"
            )
            db.session.add(item)
            db.session.commit()  # Save first, even when matches are found.
            matches = find_matches(item)
            return render_template("submitted.html", item=item, matches=matches)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        except Exception:
            db.session.rollback()
            app.logger.exception("Report submission failed")
            flash("Could not submit the report. Check database and Supabase configuration.", "error")
    return render_template("report.html", kind=kind)


@app.route("/browse")
def browse():
    kind = request.args.get("type", "")
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    query = Report.query.filter(Report.status != "rejected")
    if kind in ("lost", "found"):
        query = query.filter_by(report_type=kind)
    if search:
        query = query.filter(db.or_(Report.title.ilike(f"%{search}%"), Report.description.ilike(f"%{search}%")))
    if category:
        query = query.filter_by(category=category)
    reports = query.order_by(Report.created_at.desc()).limit(150).all()
    categories = [row[0] for row in db.session.query(Report.category).distinct().all() if row[0]]
    return render_template("browse.html", reports=reports, selected=kind, search=search,
                           selected_category=category, categories=categories)


@app.route("/claim/<int:report_id>", methods=["POST"])
def claim(report_id):
    item = Report.query.get_or_404(report_id)
    if item.report_type != "found":
        abort(400)
    name = request.form.get("claimant_name", "").strip()
    phone = request.form.get("claimant_phone", "").strip()
    note = request.form.get("claim_note", "").strip()
    if not all([name, phone, note]):
        flash("Please provide your name, phone number and an ownership detail.", "error")
        return redirect(request.referrer or url_for("browse"))
    if len(note) < 8:
        flash("Please add a little more detail to help verify ownership.", "error")
        return redirect(request.referrer or url_for("browse"))
    db.session.add(Claim(report_id=item.id, claimant_name=name[:100], claimant_phone=phone[:25], claim_note=note[:1000]))
    db.session.commit()
    flash("Your claim has been sent to the campus admin for verification. The finder's contact is not shared publicly.", "success")
    return redirect(url_for("browse", type="found"))


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        password = os.getenv("ADMIN_PASSWORD", "")
        if password and secrets.compare_digest(request.form.get("password", ""), password):
            session.clear()
            session["admin"] = True
            return redirect(request.args.get("next") or url_for("admin"))
        flash("Incorrect admin password or ADMIN_PASSWORD is not configured.", "error")
    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/admin")
@admin_required
def admin():
    reports = Report.query.order_by(Report.created_at.desc()).all()
    claims = Claim.query.order_by(Claim.created_at.desc()).all()
    stats = {
        "lost": Report.query.filter_by(report_type="lost").count(),
        "found": Report.query.filter_by(report_type="found").count(),
        "pending": Report.query.filter_by(status="pending").count(),
        "claims": Claim.query.filter_by(status="pending").count()
    }
    return render_template("admin.html", reports=reports, claims=claims, stats=stats)


@app.route("/admin/report/<int:report_id>/<action>", methods=["POST"])
@admin_required
def admin_action(report_id, action):
    item = Report.query.get_or_404(report_id)
    if action in ("approve", "reject", "matched", "claimed"):
        item.status = {"approve": "approved", "reject": "rejected",
                       "matched": "matched", "claimed": "claimed"}[action]
    elif action == "delete":
        db.session.delete(item)
    else:
        abort(400)
    db.session.commit()
    flash("Report updated.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/claim/<int:claim_id>/<action>", methods=["POST"])
@admin_required
def admin_claim_action(claim_id, action):
    claim_item = Claim.query.get_or_404(claim_id)
    if action not in ("approve", "reject"):
        abort(400)
    claim_item.status = "approved" if action == "approve" else "rejected"
    if action == "approve":
        claim_item.report.status = "claimed"
    db.session.commit()
    flash("Claim review updated.", "success")
    return redirect(url_for("admin") + "#claims")


@app.route("/admin/contact/<int:report_id>")
@admin_required
def admin_contact(report_id):
    item = Report.query.get_or_404(report_id)
    return jsonify({"name": item.reporter_name, "phone": item.phone})


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.errorhandler(413)
def too_large(_error):
    return "Image is too large. Maximum upload size is 8 MB.", 413


with app.app_context():
    db.create_all()  # Creates the new claim table without dropping existing report records.


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
