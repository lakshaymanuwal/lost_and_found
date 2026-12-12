import os, re, uuid, hmac
from datetime import datetime, timezone
from difflib import SequenceMatcher
import requests
from flask import Flask, render_template, request, redirect, url_for, flash, abort, session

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
CLAIMS = f"{URL}/rest/v1/claims"
PUBLIC_COLS = "id,kind,title,category,description,location,event_date,photo_url,status,created_at"
CATS = ["phone", "wallet", "keys", "bag", "documents", "electronics", "clothing", "pet", "other"]
PAGE = 12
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


@app.context_processor
def inject():
    return {"cats": CATS}


def matches(it):
    """Suggest open posts of the opposite kind with a similar title/place."""
    p = {"select": PUBLIC_COLS, "status": "eq.open", "order": "created_at.desc", "limit": 40,
         "kind": "eq." + ("found" if it["kind"] == "lost" else "lost")}
    if it.get("category") != "other":
        p["category"] = f"eq.{it['category']}"
    try:
        rows = requests.get(TABLE, headers=AUTH, params=p, timeout=15).json()
    except Exception:
        return []
    if not isinstance(rows, list):
        return []
    def score(r):
        a = SequenceMatcher(None, it["title"].lower(), r["title"].lower()).ratio()
        b = SequenceMatcher(None, (it.get("location") or "").lower(), (r.get("location") or "").lower()).ratio()
        return .7 * a + .3 * b
    return [r for r in sorted(rows, key=score, reverse=True) if score(r) > .4][:3]


@app.template_filter("ago")
def ago(s):
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
        sec = int((datetime.now(timezone.utc) - t).total_seconds())
    except Exception:
        return ""
    for n, u in ((86400, "day"), (3600, "hour"), (60, "min")):
        if sec >= n:
            v = sec // n
            return f"{v} {u}{'s' if v > 1 and u != 'min' else ''} ago"
    return "just now"


@app.route("/")
def index():
    kind = request.args.get("kind", "")
    cat = request.args.get("cat", "")
    sort = "old" if request.args.get("sort") == "old" else ""
    try:
        page = max(int(request.args.get("page", 1)), 1)
    except ValueError:
        page = 1
    q = re.sub(r"[,()*]", " ", request.args.get("q", "")).strip()
    params = {"select": PUBLIC_COLS, "status": "eq.open", "order": "created_at." + ("asc" if sort else "desc"), "limit": PAGE + 1, "offset": (page - 1) * PAGE}
    if kind in ("lost", "found"):
        params["kind"] = f"eq.{kind}"
    if cat in CATS:
        params["category"] = f"eq.{cat}"
    if q:
        params["or"] = f"(title.ilike.*{q}*,description.ilike.*{q}*,location.ilike.*{q}*)"
    items = []
    stats = {"lost": 0, "found": 0, "returned": 0}
    try:
        r = requests.get(TABLE, headers=AUTH, params=params, timeout=15)
        r.raise_for_status()
        items = r.json()
        more = len(items) > PAGE
        items = items[:PAGE]
        rows = requests.get(TABLE, headers=AUTH, params={"select": "kind,status", "limit": 5000}, timeout=15).json()
        for x in rows:
            stats["returned" if x["status"] == "resolved" else x["kind"]] += 1
    except Exception:
        more = False
        flash("Couldn't reach the database. Check your Supabase settings.", "error")
    return render_template("index.html", items=items, kind=kind, q=q, stats=stats, cat=cat, sort=sort, page=page, more=more)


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
                "category": f.get("category") if f.get("category") in CATS else "other",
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
    claims = []
    if can_close:
        c = requests.get(CLAIMS, headers=AUTH, params={"item_id": f"eq.{item_id}", "order": "created_at.desc"}, timeout=15)
        claims = c.json() if c.ok else []
    found = matches(row) if row["status"] == "open" else []
    return render_template("item.html", it=row, can_close=can_close, key=key, new=request.args.get("new"),
                           claims=claims, matches=found)


@app.post("/item/<item_id>/claim")
def claim(item_id):
    f = request.form
    if not f.get("website"):  # hidden honeypot field: bots fill it, people don't
        name, msg, contact = (f.get(k, "").strip() for k in ("name", "message", "contact"))
        if not (name and msg and contact):
            flash("Fill in your name, contact and message.", "error")
        else:
            r = requests.post(CLAIMS, headers=AUTH, timeout=15,
                              json={"item_id": item_id, "name": name[:80], "message": msg[:800], "contact": contact[:160]})
            flash("Message sent. The poster will see it and contact you." if r.ok else "Couldn't send. Try again.",
                  "ok" if r.ok else "error")
    return redirect(url_for("item", item_id=item_id))


def is_admin():
    return session.get("admin") is True


@app.route("/admin", methods=["GET", "POST"])
def admin():
    if request.method == "POST":
        pw = os.environ.get("ADMIN_PASSWORD", "")
        if pw and hmac.compare_digest(request.form.get("password", ""), pw):
            session["admin"] = True
        else:
            flash("Wrong password.", "error")
        return redirect(url_for("admin"))
    rows = None
    if is_admin():
        rows = requests.get(TABLE, headers=AUTH, timeout=15, params={
            "select": "id,kind,title,category,status,contact,created_at", "order": "created_at.desc", "limit": 200}).json()
    return render_template("admin.html", rows=rows)


@app.post("/admin/<action>/<item_id>")
def admin_action(action, item_id):
    if not is_admin():
        abort(403)
    p = {"id": f"eq.{item_id}"}
    if action == "delete":
        requests.delete(TABLE, headers=AUTH, params=p, timeout=15)
    elif action == "resolve":
        requests.patch(TABLE, headers=AUTH, params=p, json={"status": "resolved"}, timeout=15)
    return redirect(url_for("admin"))


@app.post("/admin-logout")
def admin_logout():
    session.clear()
    return redirect(url_for("index"))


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
