import os, re, secrets, mimetypes
from datetime import datetime
from difflib import SequenceMatcher
from urllib.parse import quote
import requests
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-this-secret-key")
db_url = os.getenv("DATABASE_URL", "sqlite:///lost_found.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
db = SQLAlchemy(app)

ALLOWED = {"png", "jpg", "jpeg", "webp"}
UPLOAD_DIR = os.path.join(app.root_path, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_type = db.Column(db.String(10), nullable=False)  # lost / found
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(60), default="Other")
    location = db.Column(db.String(180), nullable=False)
    event_time = db.Column(db.String(80), nullable=False)
    reporter_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(25), nullable=False)
    image_url = db.Column(db.String(500))
    status = db.Column(db.String(20), default="pending")
    claim_note = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def upload_image(file):
    if not file or not file.filename:
        return None

    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""

    if ext not in ALLOWED:
        raise ValueError("Please upload a JPG, PNG or WEBP image.")

    safe_name = f"{secrets.token_hex(12)}.{ext}"

    supa_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    bucket = os.getenv("SUPABASE_BUCKET", "iitm-lost-found")

    if not supa_url or not service_key:
        raise ValueError("Supabase URL or storage key is missing.")

    content_type = (
        file.mimetype
        or mimetypes.guess_type(safe_name)[0]
        or "application/octet-stream"
    )

    endpoint = f"{supa_url}/storage/v1/object/{quote(bucket, safe='')}/{safe_name}"

    try:
        response = requests.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {service_key}",
                "apikey": service_key,
                "Content-Type": content_type,
                "x-upsert": "false"
            },
            data=file.read(),
            timeout=30
        )

        if response.ok:
            return (
                f"{supa_url}/storage/v1/object/public/"
                f"{quote(bucket, safe='')}/{safe_name}"
            )

        app.logger.error(
            "Supabase upload failed: HTTP %s - %s",
            response.status_code,
            response.text[:1000]
        )

        raise ValueError(
            f"Supabase upload failed (HTTP {response.status_code}). "
            "Please check Render logs."
        )

    except requests.RequestException:
        app.logger.exception("Supabase storage connection failed.")
        raise ValueError("Could not connect to Supabase Storage.")
def similarity(a, b):
    a = re.sub(r"[^a-z0-9 ]", " ", (a or "").lower())
    b = re.sub(r"[^a-z0-9 ]", " ", (b or "").lower())
    seq = SequenceMatcher(None, a, b).ratio()
    wa, wb = set(a.split()), set(b.split())
    overlap = len(wa & wb) / max(1, len(wa | wb))
    return round((0.55 * seq + 0.45 * overlap) * 100)

def find_matches(report):
    opposite = "found" if report.report_type == "lost" else "lost"
    candidates = Report.query.filter_by(report_type=opposite).filter(Report.status != "rejected").all()
    scored = []
    for item in candidates:
        text_score = similarity(
            f"{report.title} {report.description} {report.category} {report.location}",
            f"{item.title} {item.description} {item.category} {item.location}"
        )
        if text_score >= 18:
            scored.append((text_score, item))
    return sorted(scored, key=lambda x: x[0], reverse=True)[:5]

@app.context_processor
def inject_globals():
    return {"year": datetime.now().year}

@app.route("/")
def index():
    return render_template("index.html",
        lost_count=Report.query.filter_by(report_type="lost").count(),
        found_count=Report.query.filter_by(report_type="found").count(),
        matched_count=Report.query.filter_by(status="matched").count())

@app.route("/report/<kind>", methods=["GET", "POST"])
def report(kind):
    if kind not in ("lost", "found"):
        abort(404)
    if request.method == "POST":
        required = ["title", "description", "location", "event_time", "reporter_name", "phone"]
        if any(not request.form.get(k, "").strip() for k in required):
            flash("Please complete all required fields.", "error")
            return render_template("report.html", kind=kind)
        try:
            image_url = upload_image(request.files.get("image"))
            item = Report(
                report_type=kind, title=request.form["title"].strip(),
                description=request.form["description"].strip(),
                category=request.form.get("category", "Other"),
                location=request.form["location"].strip(),
                event_time=request.form["event_time"].strip(),
                reporter_name=request.form["reporter_name"].strip(),
                phone=request.form["phone"].strip(), image_url=image_url
            )
            db.session.add(item)
            db.session.commit()
            matches = find_matches(item)
            return render_template("submitted.html", item=item, matches=matches)
        except ValueError as e:
            flash(str(e), "error")
        except Exception:
            db.session.rollback()
            flash("Could not submit the report. Please check your database/storage configuration.", "error")
    return render_template("report.html", kind=kind)

@app.route("/browse")
def browse():
    kind = request.args.get("type", "")
    query = Report.query.filter(Report.status != "rejected")
    if kind in ("lost", "found"):
        query = query.filter_by(report_type=kind)
    reports = query.order_by(Report.created_at.desc()).limit(100).all()
    return render_template("browse.html", reports=reports, selected=kind)

@app.route("/claim/<int:report_id>", methods=["POST"])
def claim(report_id):
    item = Report.query.get_or_404(report_id)
    note = request.form.get("claim_note", "").strip()
    if not note:
        flash("Please add a short detail to help verify ownership.", "error")
        return redirect(url_for("browse"))
    item.claim_note = note[:1000]
    db.session.commit()
    flash("Your claim has been sent to the campus admin for verification.", "success")
    return redirect(url_for("browse"))

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if request.form.get("password") == os.getenv("ADMIN_PASSWORD", "change-me"):
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("Incorrect admin password.", "error")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("index"))

@app.route("/admin")
def admin():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))
    reports = Report.query.order_by(Report.created_at.desc()).all()
    return render_template("admin.html", reports=reports)

@app.route("/admin/report/<int:report_id>/<action>", methods=["POST"])
def admin_action(report_id, action):
    if not session.get("admin"):
        abort(403)
    item = Report.query.get_or_404(report_id)
    if action == "approve":
        item.status = "approved"
    elif action == "reject":
        item.status = "rejected"
    elif action == "matched":
        item.status = "matched"
    elif action == "delete":
        db.session.delete(item)
    else:
        abort(400)
    db.session.commit()
    flash("Report updated.", "success")
    return redirect(url_for("admin"))

@app.route("/admin/contact/<int:report_id>")
def admin_contact(report_id):
    if not session.get("admin"):
        abort(403)
    item = Report.query.get_or_404(report_id)
    return jsonify({"name": item.reporter_name, "phone": item.phone})

@app.route("/health")
def health():
    return jsonify({"status": "ok"})

with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(debug=True)
