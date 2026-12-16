# IITM Smart Campus Lost & Found Portal

Flask + Supabase Lost & Found portal for IITM Janakpuri. This version keeps the existing `report` table and adds a separate `claim` table.

## Features
- Separate Lost and Found reports with item details and optional photo.
- Similarity ranking with percentage scores.
- Lost reports are saved before matching, so a match suggestion never prevents a report from being stored.
- Found item claims collect claimant contact and ownership evidence for admin review.
- Public pages do not expose reporter phone numbers.
- Admin can approve/reject/delete reports, review claims, and mark items matched or claimed.
- Supabase Storage image uploads and PostgreSQL database.
- Railway deployment configuration and `/health` endpoint.

> Matching scores are suggestions only. They do not prove ownership. Admins should verify claims before sharing any contact details.

## Supabase setup
1. Keep your existing Supabase project and `public.report` table.
2. In Storage, use your existing bucket named `iitm-lost-found`. For the current public-image URL implementation, set the bucket to **Public**. If you need a private bucket, signed URLs should be implemented before deployment.
3. Ensure the Supabase service-role key is stored only as a server-side environment variable. Never put it in HTML, JavaScript, GitHub, or a public file.
4. The app automatically creates the `claim` table at startup when connected to the database. Alternatively, run `schema.sql` in Supabase SQL Editor.

## Environment variables
Set these in Railway's service Variables panel:
- `SECRET_KEY`: long random secret.
- `ADMIN_PASSWORD`: strong admin password.
- `DATABASE_URL`: Supabase PostgreSQL connection string (use the Supabase connection mode compatible with your host; session pooler is often suitable).
- `SUPABASE_URL`: Supabase Project URL.
- `SUPABASE_SERVICE_ROLE_KEY`: service-role key; keep private.
- `SUPABASE_BUCKET`: `iitm-lost-found`.

Do not commit `.env`. `.env.example` contains placeholders only.

## Deploy to Railway
1. Push this project folder to your GitHub repository.
2. In Railway, create a project and deploy from the GitHub repository.
3. Set the environment variables listed above.
4. Deploy using the included `railway.json` or start command `gunicorn app:app`.
5. Open the generated `*.up.railway.app` domain and test `/health`.
6. Submit one test Lost report and one Found report; verify database rows and uploaded images in Supabase.
7. Test admin login at `/admin`.

## Local run
```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python app.py
```
Open http://127.0.0.1:5000.

## Existing data
The app does not drop or recreate the existing `report` table. It calls `create_all()` to create missing tables, including `claim`. If your existing database schema differs from the original project schema, back it up before deploying.
