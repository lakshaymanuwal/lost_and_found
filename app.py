import os, re, uuid
import requests
from flask import Flask, render_template, request, redirect, url_for, flash, abort

# --- tiny .env loader (no extra package needed) ---
if os.path.exists(".env"):
    for line in open(".env"):
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ.setdefault(k, v)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")

URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
AUTH = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
TABLE = f"{URL}/rest/v1/items"
BUCKET = "item-photos"
PUBLIC_COLS = "id,kind,title,description,location,event_date,photo_url,contact,status,created_at"
ALLOWED = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def upload_photo(f):
    """Upload an optional image to Supabase Storage, return its public URL."""
    if not f or not f.filename:
        return None
    ext = ALLOWED.get(f.mimetype)
    data = f.read()
    if not ext or len(data) > 4_000_000:
        raise ValueError("Photo must be a JPG, PNG or WebP under 4 MB.")
    name = f"{uuid.uuid4().hex}.{ext}"
    r = requests.post(f"{URL}/storage/v1/object/{BUCKET}/{name}",
                      headers={**AUTH, "Content-Type": f.mimetype}, data=data, timeout=20)
    r.raise_for_status()
    return f"{URL}/storage/v1/object/public/{BUCKET}/{name}"


@app.template_filter("day")
def day(s):
    return (s or "")[:10]


@app.route("/")
def index():
    kind = request.args.get("kind", "")
    q = re.sub(r"[,()*]", " ", request.args.get("q", "")).strip()
    params = {"select": PUBLIC_COLS, "status": "eq.open", "order": "created_at.desc", "limit": 60}
    if kind in ("lost", "found"):
        params["kind"] = f"eq.{kind}"
    if q:
        params["or"] = f"(title.ilike.*{q}*,description.ilike.*{q}*,location.ilike.*{q}*)"
    try:
        r = requests.get(TABLE, headers=AUTH, params=params, timeout=15)
        r.raise_for_status()
        items = r.json()
    except Exception:
        items = []
        flash("Couldn't reach the database. Check your Supabase settings.", "error")
    return render_template("index.html", items=items, kind=kind, q=q)


@app.route("/report", methods=["GET", "POST"])
def report():
    if request.method == "POST":
        f = request.form
        if not f.get("title", "").strip() or not f.get("contact", "").strip():
            flash("Add an item name and a way to contact you.", "error")
            return render_template("report.html", f=f)
        try:
            photo = upload_photo(request.files.get("photo"))
            body = {
                "kind": "found" if f.get("kind") == "found" else "lost",
                "title": f["title"].strip()[:120],
                "description": f.get("description", "").strip()[:1000],
                "location": f.get("location", "").strip()[:160],
                "event_date": f.get("event_date") or None,
                "contact": f["contact"].strip()[:160],
                "photo_url": photo,
            }
            r = requests.post(TABLE, headers={**AUTH, "Prefer": "return=representation"},
                              json=body, timeout=15)
            r.raise_for_status()
            row = r.json()[0]
            return redirect(url_for("item", item_id=row["id"], key=row["secret"], new=1))
        except ValueError as e:
            flash(str(e), "error")
        except Exception:
            flash("Something went wrong saving your post. Try again.", "error")
        return render_template("report.html", f=f)
    return render_template("report.html", f={})


@app.route("/item/<item_id>")
def item(item_id):
    r = requests.get(TABLE, headers=AUTH, params={"id": f"eq.{item_id}", "select": PUBLIC_COLS + ",secret"}, timeout=15)
    rows = r.json() if r.ok else []
    if not rows:
        abort(404)
    row = rows[0]
    key = request.args.get("key", "")
    can_close = bool(key) and key == row.pop("secret")
    return render_template("item.html", it=row, can_close=can_close, key=key, new=request.args.get("new"))


@app.route("/item/<item_id>/resolve", methods=["POST"])
def resolve(item_id):
    key = request.form.get("key", "")
    r = requests.patch(TABLE, headers={**AUTH, "Prefer": "return=representation"},
                       params={"id": f"eq.{item_id}", "secret": f"eq.{key}"},
                       json={"status": "resolved"}, timeout=15)
    if r.ok and r.json():
        flash("Marked as returned. Glad it worked out!", "ok")
    else:
        flash("That link isn't valid for closing this post.", "error")
    return redirect(url_for("index"))


@app.errorhandler(404)
def not_found(_):
    return render_template("base.html", empty="That post doesn't exist or was removed."), 404


if __name__ == "__main__":
    app.run(debug=True, port=5000)
