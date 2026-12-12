# Lost & Found (Python + Flask + Supabase + Vercel)

## 1. Supabase (2 min)
1. Create a project at supabase.com.
2. SQL Editor -> paste all of `schema.sql` -> Run (creates the table and the photo bucket).
3. Project Settings -> API: copy the **Project URL** and the **service_role** key.

## 2. Run locally (one install)
    pip install -r requirements.txt
    cp .env.example .env     # then paste your URL and key
    python app.py            # open http://localhost:5000

## 3. Deploy to Vercel
1. Push this folder to a GitHub repo (`.env` is git-ignored).
2. vercel.com -> Add New Project -> import the repo (Vercel detects Flask automatically).
3. Add the env vars `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SECRET_KEY`, `ADMIN_PASSWORD` -> Deploy.

The service_role key stays on the server only. Never put it in a template or commit it.

Admin panel: open `/admin` and sign in with `ADMIN_PASSWORD`.
