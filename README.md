# CampusHire

Flask starter for an internship and entry-level job portal. The original Stitch screens are kept unchanged in `stitch_campushire_recruitment_portal/`.

## Run locally

1. Create and activate a virtual environment.
2. Install dependencies with `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and set a random `SECRET_KEY`.
4. Create or upgrade the local SQLite schema with `flask --app app init-db`.
5. Add fictional sample companies and openings with `flask --app app seed-sample-data`.
6. Start the development server with `flask --app app run --debug`.

The SQLite database is stored under `instance/campushire.db`. `DATABASE_URL` accepts SQLite, Render's `postgres://` URL, or a PostgreSQL URL; PostgreSQL URLs are normalized for psycopg 3.

The app factory and extensions live in `campushire/`. Database models are in `campushire/models.py`; templates extend `campushire/templates/base.html`, and shared design tokens/styles are in `campushire/static/css/styles.css`.

## Authentication

Open `/auth/login` to sign in or switch to registration. Student and recruiter accounts are available; admin accounts must be provisioned by an administrator and cannot be self-registered. Recruiter registration creates a company profile using the submitted company name. Protected role-specific starter pages are available at `/auth/student`, `/auth/recruiter`, and `/auth/admin`. Sign-out is a CSRF-protected POST action.

The student dashboard uses the signed-in student's profile, application history, saved jobs, and active database listings. Search filters current openings; recommendations rank jobs by matched profile skills, while “Closing soon” shows active roles with deadlines within seven days. Missing skills, no matches, and no upcoming deadlines have explicit empty states.

Run the test suite with `python -m unittest discover -s tests`.

## Job search

Students can search approved employers' active, unexpired listings at `/auth/jobs`. Search covers role, company, location, skills, and description; job type and work mode filters, newest/highest-pay/closing-soon sorting, pagination, and save/unsave are supported. `seed-sample-data` is safe to rerun: it refreshes the eight fictional sample openings without duplicating them.

## Job details and applications

Open a listing at `/auth/jobs/<job-id>`. Students apply with a shareable HTTP(S) resume link or a private PDF uploaded on their profile. A link is stored on the application and saved to the student's profile; a private PDF is attached to the application by its private storage key. Applications are accepted through the listed deadline, rejected after the deadline or when a job is inactive, and limited to one per student and job. Students can save open listings or submit one report per job with a reason and optional details.

## My applications

Students can review their own applications at `/auth/applications`, filter by status, and inspect saved status-change dates in the timeline. Newly submitted applications record their initial status event; older applications without history use their submission date and do not invent dates for later status changes.

## Student profile

Students can edit their details, skills, projects, and professional links at `/auth/profile`, change their password, or delete their account after confirming their current password and typing `DELETE`. PDF resume uploads are limited to 2 MiB, checked for a `.pdf` extension and PDF signature, and stored outside `static/`. Downloads require authentication and are restricted to the owning student or the recruiter whose company owns an application the resume was attached to. Removing a resume from the profile preserves copies attached to existing applications; deleting the account removes the student's application records and private resume files.

## Recruiter tools

Recruiters manage company details at `/auth/company/profile` and see their own openings and application totals at `/auth/recruiter`. Only companies approved by CampusHire can publish a job; company verification cannot be changed through the profile form. Recruiters can create jobs at `/auth/jobs/new`, edit their own jobs at `/auth/jobs/<job-id>/edit`, and close their own jobs from the dashboard. Job records and controls are scoped to the signed-in recruiter's company.

Recruiters review applicants at `/auth/recruiter/applicants`, with job, status, and skill filters. Applicant records, status updates, and private resume viewing are restricted server-side to applications for the recruiter's company; status changes are added to the student's application timeline.

## Admin panel

Provisioned administrators can access `/auth/admin` to review pending company approvals, approve or reject companies, resolve grouped job reports by dismissing them or removing the listing, and block or unblock student and recruiter accounts. Moderation changes require admin access and CSRF-protected POST requests. Company review and report-resolution outcomes are stored in the database; blocking disables login without deleting the account. `flask --app app init-db` adds these moderation fields to existing databases and preserves previously verified companies.

Provision the first administrator from a trusted shell with `flask --app app create-admin`. The command prompts for an email and a confirmed password; administrator accounts cannot be created through public registration.

## Render deployment

The included `render.yaml` provisions a Render web service and PostgreSQL database. The web service runs Gunicorn, performs the idempotent database setup before deployment, and exposes `/healthz` for health checks. Render's local filesystem is ephemeral, so configure private S3-compatible storage (AWS S3 or Cloudflare R2) for resumes instead of the local development backend.

### Prepare object storage

1. Create a private bucket in AWS S3 or Cloudflare R2 and keep public access disabled.
2. Create an access key limited to `GetObject`, `PutObject`, and `DeleteObject` for the resume prefix. Do not grant public-read or bucket-wide public access.
3. For AWS S3, use the bucket's AWS region and leave `RESUME_S3_ENDPOINT_URL` empty. For Cloudflare R2, use region `auto` and endpoint `https://<account-id>.r2.cloudflarestorage.com`.
4. The application stores random private object keys under `campushire/private-resumes/` and proxies resume access through its existing student/recruiter authorization checks. It does not expose bucket URLs or presigned links.

### Deploy

1. Push the project to a Git provider connected to Render. Keep `.env`, credentials, and uploaded files out of source control.
2. In Render, choose **New → Blueprint**, select the repository, and apply `render.yaml`. The blueprint creates the web service and managed PostgreSQL database in the same region.
3. Provide the prompted object-storage values: `RESUME_S3_BUCKET`, `RESUME_S3_REGION`, and `RESUME_S3_ENDPOINT_URL` (blank for AWS S3); provide `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` for the private bucket key. For R2, use its S3-compatible access key and secret.
4. Confirm Render has generated `SECRET_KEY`, set `FLASK_DEBUG=0`, `SESSION_COOKIE_SECURE=1`, and linked `DATABASE_URL` to the database's internal connection string. Keep `RESUME_STORAGE_BACKEND=s3`.
5. Deploy. The pre-deploy command runs `flask --app app init-db`; it creates missing tables and applies the project's idempotent schema upgrades. For a manually created web service, run the same command once in the Render Shell before starting the service.
6. After deployment, use the Render Shell to run `flask --app app create-admin` and provision the administrator account. Do not run `seed-sample-data` in production.
7. Verify `/healthz`, sign in as the provisioned admin, and smoke-test student registration/profile upload, job search/application, recruiter review, and admin moderation. Confirm uploaded PDFs remain private and can only be viewed by the student or the recruiter authorized for that application.

### Production environment variables

| Variable | Required value |
| --- | --- |
| `SECRET_KEY` | Long random secret; the Blueprint generates one. |
| `FLASK_DEBUG` | `0` in production. |
| `SESSION_COOKIE_SECURE` | `1` when serving over HTTPS. |
| `DATABASE_URL` | Render PostgreSQL internal URL; `postgres://` is normalized to psycopg 3. |
| `RESUME_STORAGE_BACKEND` | `s3` on Render; `local` is for development only. |
| `RESUME_S3_BUCKET` | Private S3-compatible bucket name. |
| `RESUME_S3_REGION` | AWS region or `auto` for R2. |
| `RESUME_S3_ENDPOINT_URL` | Empty for AWS S3; R2 account endpoint otherwise. |
| `RESUME_S3_PREFIX` | Optional object prefix; defaults to `campushire/private-resumes`. |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Storage credentials; use secrets in Render, never commit them. |
