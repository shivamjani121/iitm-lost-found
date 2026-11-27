# IITM Lost & Found Portal

A responsive campus Lost & Found portal for Institute of Information Technology & Management (IITM), Janakpuri. Students can report lost/found items, upload photos, browse reports and submit ownership claims. The admin dashboard can approve, reject, mark matched, or delete inappropriate reports.

## Features
- Separate Lost Item and Found Item reporting forms.
- Photo upload (Supabase Storage in production; local uploads for local testing).
- Report browsing and category/location details.
- Automatic text-based matching with a match percentage and top suggestions.
- “This is mine” claim submission for admin verification.
- Admin login and moderation dashboard.
- Responsive light theme and campus-focused branding.
- Health-check endpoint at `/health`.

> Matching is a transparent text-similarity baseline, not an AI identity/ownership decision. Admins must verify claims before sharing contact information.

## Run locally
1. Install Python 3.10+.
2. Create and activate a virtual environment.
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and set at least `SECRET_KEY` and `ADMIN_PASSWORD`. For a quick local test, leave `DATABASE_URL` unset to use SQLite and leave Supabase variables blank.
5. Start:
   ```bash
   python app.py
   ```
6. Open `http://127.0.0.1:5000`.

Default local admin password if you do not set one: `change-me`. Change it before any public deployment.

## Supabase setup (production)
1. Create a Supabase project.
2. In **Project Settings → Database**, copy a PostgreSQL connection string and set it as `DATABASE_URL`. If the URI starts with `postgres://`, the app normalizes it.
3. In **Storage**, create a bucket named `lost-found` and set it as `SUPABASE_BUCKET`. For this implementation, set the bucket to **Public** so uploaded item photos can be displayed. The service-role key is used server-side only and must never be exposed in browser code.
4. Add `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_BUCKET` to the hosting environment.
5. The app creates its table automatically. `schema.sql` is also provided as a reference if you prefer to create the table manually.

## Deploy on GitHub + Render
1. Extract this ZIP.
2. Create a new GitHub repository, for example `iitm-lost-found`.
3. Upload the **contents** of this folder to the repository root (not the enclosing ZIP).
4. Push/commit the files.
5. Sign in to Render and choose **New → Web Service → Build and deploy from a Git repository**.
6. Connect the GitHub repository. Render detects `render.yaml`; use:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app`
7. Add the environment variables from `.env.example` in Render. Set a strong `ADMIN_PASSWORD`, `SECRET_KEY`, `DATABASE_URL`, and Supabase values.
8. Deploy. Test `/health`, submit a test report, browse it, then sign in at `/admin`.

## Important security / production notes
- Never commit `.env` or publish the Supabase service-role key.
- Change the default admin password before deployment.
- Use HTTPS (Render provides it).
- The public report feed intentionally does not display phone numbers. The admin dashboard has a contact reveal action for verification.
- Configure Supabase database backups and storage policies for your institution.
- This starter is suitable as a project deployment baseline. For a real campus-wide launch, add institutional authentication, rate limiting, CAPTCHA, audit logs, and a formal privacy/retention policy.

## Project structure
```text
iitm_lost_found/
├── app.py
├── requirements.txt
├── Procfile
├── render.yaml
├── schema.sql
├── .env.example
├── .gitignore
├── README.md
├── templates/
└── static/
    ├── css/
    ├── js/
    └── uploads/
```
