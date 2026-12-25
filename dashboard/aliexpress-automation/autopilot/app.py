"""Local-only dashboard API for the autopilot. Binds to 127.0.0.1, checks the Host header (DNS-rebinding guard) and
requires a custom header on every state-changing request (blocks cross-site form posts). Secrets are write-only."""

import json
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import aliexpress_api, engine, feed, picker, publisher, store, taxonomy, trends
from . import settings as S
from .util import iso, local_now, parse_iso, utcnow

PORT = int(os.environ.get("AUTOPILOT_PORT", "8000"))
UI_DIR = Path(__file__).resolve().parent / "ui"
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
_scheduler = None


@asynccontextmanager
async def lifespan(app):
    global _scheduler
    store.init()
    S.PREVIEW.mkdir(parents=True, exist_ok=True)
    S.INBOX.mkdir(parents=True, exist_ok=True)
    if os.environ.get("AUTOPILOT_NO_SCHEDULER") != "1":
        from apscheduler.schedulers.background import BackgroundScheduler
        _scheduler = BackgroundScheduler(timezone="UTC")
        _scheduler.add_job(engine.tick, "interval", seconds=60, max_instances=1, coalesce=True, id="tick",
                           next_run_time=utcnow())
        _scheduler.add_job(engine.weekly_api_discovery, "cron", day_of_week="sun", hour=10, minute=0,
                   timezone=S.load()["timezone"], max_instances=1, coalesce=True, id="weekly_api_discovery")
        _scheduler.start()
    yield
    if _scheduler:
        _scheduler.shutdown(wait=False)


app = FastAPI(title="Ali Secrets Autopilot", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.headers.get("host", "") not in ALLOWED_HOSTS:
        return JSONResponse({"error": "forbidden host"}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-autopilot") != "1":
            return JSONResponse({"error": "missing X-Autopilot header"}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1] not in ALLOWED_HOSTS:
            return JSONResponse({"error": "bad origin"}, status_code=403)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    if not request.url.path.startswith("/preview"):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
    return resp


def _count(sql, args=()):
    r = store.one(sql, args)
    return list(r.values())[0] if r else 0


def _group(sql):
    return {r["k"]: r["n"] for r in store.rows(sql)}


# ── overview ──
@app.get("/api/overview")
def overview():
    cfg = S.load()
    now = utcnow()
    secrets = S.secrets_status()
    ready = {
        "telegram": secrets["telegram_bot_token"] and secrets["telegram_chat_id"],
        "facebook_page": secrets["facebook_page_id"] and secrets["facebook_page_token"],
        "instagram": secrets["instagram_user_id"] and secrets["instagram_token"],
        "bluesky": secrets["bluesky_handle"] and secrets["bluesky_app_password"],
        "mastodon": secrets["mastodon_base_url"] and secrets["mastodon_token"],
        "facebook_group": True,
    }
    last_feed = store.one("SELECT * FROM feeds ORDER BY id DESC LIMIT 1")
    warnings = []
    if not last_feed:
        warnings.append("No feed imported yet. Upload your AliExpress export on the Feed tab.")
    else:
        age = (now - parse_iso(last_feed["imported_at"])).days
        if age > cfg["max_feed_age_days"]:
            warnings.append(f"The last feed is {age} days old; new picks need a fresh feed.")
    for ch, c in cfg["channels"].items():
        if c.get("enabled") and not ready.get(ch):
            warnings.append(f"{ch} is enabled but its credentials are not set.")
    last_tick = store.kv_get("last_tick")
    if last_tick and (now - parse_iso(last_tick)).total_seconds() > 300:
        warnings.append("The autopilot loop has not run for 5+ minutes.")
    upcoming = _count("SELECT COUNT(*) FROM picks WHERE status IN ('approved','planned') AND day>=?",
                      (local_now(cfg["timezone"]).strftime("%Y-%m-%d"),))
    if upcoming == 0 and last_feed:
        warnings.append("No upcoming picks: not enough fresh, eligible items left.")
    return {
        "mode": "paused" if cfg["paused"] else ("dry-run" if cfg["dry_run"] else "live"),
        "dry_run": cfg["dry_run"], "paused": cfg["paused"], "last_tick": last_tick,
        "local_time": local_now(cfg["timezone"]).strftime("%Y-%m-%d %H:%M"),
        "items": _group("SELECT tier AS k, COUNT(*) AS n FROM items GROUP BY tier"),
        "picks": _group("SELECT status AS k, COUNT(*) AS n FROM picks GROUP BY status"),
        "posts": _group("SELECT status AS k, COUNT(*) AS n FROM posts GROUP BY status"),
        "last_feed": last_feed, "warnings": warnings, "ready": ready, "channels": cfg["channels"],
        "next_picks": store.rows("SELECT id, day, slug, title_en, status FROM picks WHERE status IN ('approved','planned') "
                                 "ORDER BY day LIMIT 5"),
        "next_posts": store.rows("SELECT id, channel, kind, scheduled_at, status FROM posts WHERE status IN ('queued','manual') "
                                 "ORDER BY scheduled_at LIMIT 8"),
        "site_base_url": cfg["site_base_url"],
    }


# ── feed ──
@app.get("/api/feeds")
def feeds():
    return store.rows("SELECT * FROM feeds ORDER BY id DESC LIMIT 30")


@app.post("/api/feeds/upload")
async def upload_feed(request: Request, name: str = "feed.xls"):
    base = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(name))[:80] or "feed.xls"
    if not base.lower().endswith((".xls", ".xlsx", ".csv")):
        raise HTTPException(400, "Only .xls, .xlsx or .csv files are accepted")
    body = await request.body()
    if not body or len(body) > 40 * 1024 * 1024:
        raise HTTPException(400, "Empty file or larger than 40 MB")
    S.INBOX.mkdir(parents=True, exist_ok=True)
    (S.INBOX / f"{int(time.time())}-{base}").write_bytes(body)
    results = feed.scan_inbox()
    store.kv_set("last_plan", "")                           # plan again on the next tick
    return {"imported": results}


# ── items ──
@app.get("/api/items")
def items(tier: str = "", q: str = "", cat: str = "", niche: str = "", sort: str = "score", page: int = 1,
          size: int = 50, flagged: int = 0):
    where, args = ["1=1"], []
    if tier in ("feature", "catalog", "reject"):
        where.append("tier=?"); args.append(tier)
    if q:
        where.append("(title LIKE ? OR id LIKE ?)"); args += [f"%{q}%", f"%{q}%"]
    if cat:
        where.append("cat_slug=?"); args.append(cat)
    if niche:
        where.append("niche=?"); args.append(niche)
    if flagged:
        where.append("flags!='[]'")
    order = {"score": "score DESC", "orders": "orders DESC", "price": "price ASC", "new": "first_seen DESC"}.get(sort, "score DESC")
    size = max(10, min(size, 200))
    page = max(1, page)
    w = " AND ".join(where)
    total = _count(f"SELECT COUNT(*) FROM items WHERE {w}", tuple(args))
    rows = store.rows(f"SELECT id, short_name, title, category, cat_slug, niche, image_url, tracking_url, price, orig_price, "
                      f"discount_pct, orders, commission_pct, tier, score, reject_reason, flags, pinned, excluded, "
                      f"last_featured, last_seen FROM items WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?",
                      tuple(args) + (size, (page - 1) * size))
    for r in rows:
        r["flags"] = json.loads(r["flags"] or "[]")
    return {"total": total, "page": page, "size": size, "rows": rows}


@app.get("/api/categories")
def categories():
    return store.rows("SELECT cat_slug, category, COUNT(*) AS n, SUM(tier='feature') AS featured FROM items "
                      "GROUP BY cat_slug ORDER BY n DESC")


@app.post("/api/items/{item_id}")
async def item_action(item_id: str, request: Request):
    body = await request.json()
    it = store.one("SELECT id FROM items WHERE id=?", (item_id,))
    if not it:
        raise HTTPException(404, "Unknown item")
    replanned = 0
    if "excluded" in body:
        store.run("UPDATE items SET excluded=? WHERE id=?", (1 if body["excluded"] else 0, item_id))
        if body["excluded"]:
            replanned = picker.drop_item_from_upcoming(item_id)
    if "pinned" in body:
        store.run("UPDATE items SET pinned=? WHERE id=?", (1 if body["pinned"] else 0, item_id))
    store.log("info", f"Item {item_id} updated: {body}")
    return {"ok": True, "replanned_picks": replanned}


# ── picks ──
@app.get("/api/picks")
def picks(status: str = "", limit: int = 60):
    rows = store.rows("SELECT * FROM picks " + ("WHERE status=? " if status else "") + "ORDER BY day DESC, id DESC LIMIT ?",
                      ((status, limit) if status else (limit,)))
    for r in rows:
        ids = json.loads(r["item_ids"] or "[]")
        r["items"] = [{"id": i["id"], "short_name": i["short_name"], "price": i["price"], "orders": i["orders"],
                       "image_url": i["image_url"], "excluded": i["excluded"]} for i in picker.load_items(ids)]
        r["gate"] = json.loads(r["gate"] or "[]")
    return rows


@app.post("/api/picks/{pick_id}/{action}")
def pick_action(pick_id: int, action: str):
    p = store.one("SELECT * FROM picks WHERE id=?", (pick_id,))
    if not p:
        raise HTTPException(404, "Unknown pick")
    cfg = S.load()
    if action == "approve":
        issues = picker.review_pick(p, cfg)
        if issues:
            raise HTTPException(400, "; ".join(issues))
        if p["kind"] == "trend":                           # trends go out the day you approve them, or they go stale
            today = local_now(cfg["timezone"]).strftime("%Y-%m-%d")
            store.run("UPDATE picks SET day=? WHERE id=?", (today, pick_id))
        store.run("UPDATE picks SET status='approved', gate='[]' WHERE id=?", (pick_id,))
    elif action == "skip":
        if p["status"] == "published":
            raise HTTPException(400, "Already published")
        store.run("UPDATE picks SET status='skipped', note='skipped by you' WHERE id=?", (pick_id,))
        store.kv_set("last_plan", "")
    elif action == "publish":
        if p["status"] == "published":
            raise HTTPException(400, "Already published")
        issues = picker.review_pick(p, cfg)
        if issues:
            raise HTTPException(400, "; ".join(issues))
        res = publisher.publish_pick(p, cfg)
        if not res.get("ok"):
            raise HTTPException(500, res.get("error", "publish failed"))
        return res
    else:
        raise HTTPException(400, "Unknown action")
    return {"ok": True}


# ── posts ──
@app.get("/api/posts")
def posts(status: str = "", limit: int = 100):
    rows = store.rows("SELECT p.*, k.slug AS pick_slug, k.title_en AS pick_title FROM posts p LEFT JOIN picks k ON k.id=p.pick_id "
                      + ("WHERE p.status=? " if status else "") + "ORDER BY p.scheduled_at DESC LIMIT ?",
                      ((status, limit) if status else (limit,)))
    for r in rows:
        r["gate"] = json.loads(r["gate"] or "[]")
    return rows


@app.post("/api/posts/{post_id}/{action}")
def post_action(post_id: int, action: str):
    p = store.one("SELECT * FROM posts WHERE id=?", (post_id,))
    if not p:
        raise HTTPException(404, "Unknown post")
    if action == "cancel" and p["status"] in ("queued", "blocked", "manual"):
        store.run("UPDATE posts SET status='cancelled' WHERE id=?", (post_id,))
    elif action == "done" and p["status"] == "manual":
        store.run("UPDATE posts SET status='sent', sent_at=? WHERE id=?", (iso(utcnow()), post_id))
    elif action == "retry" and p["status"] in ("failed", "expired"):
        store.run("UPDATE posts SET status='queued', attempts=0, error=NULL, scheduled_at=? WHERE id=?", (iso(utcnow()), post_id))
    else:
        raise HTTPException(400, "That action is not allowed for this post")
    return {"ok": True}


# ── settings / secrets / control ──
@app.get("/api/settings")
def get_settings():
    return {"settings": S.load(), "secrets": S.secrets_status(), "categories": {k: v[1] for k, v in taxonomy.CATEGORIES.items()}}


@app.post("/api/settings")
async def post_settings(request: Request):
    patch = await request.json()
    if not isinstance(patch, dict):
        raise HTTPException(400, "Expected an object")
    cur = S.load()
    if "dry_run" in patch:
        want = bool(patch.pop("dry_run"))
        if cur["dry_run"] and not want:
            engine.go_live()
        elif not cur["dry_run"] and want:
            S.save({"dry_run": True})
    if "site_base_url" in patch:
        u = str(patch["site_base_url"]).rstrip("/")
        if not re.match(r"^https://[\w.-]+(/[\w./-]*)?$", u):
            raise HTTPException(400, "site_base_url must be an https URL")
        patch["site_base_url"] = u
    if "channels" in patch and not isinstance(patch["channels"], dict):
        raise HTTPException(400, "channels must be an object")
    for ch in (patch.get("channels") or {}).values():
        for key in ("slots", "spotlight_slots"):
            for s in ch.get(key, []) or []:
                if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(s)):
                    raise HTTPException(400, f"Bad time '{s}', use HH:MM")
    S.save(patch)
    store.kv_set("last_plan", "")
    return {"settings": S.load()}


@app.post("/api/secrets")
async def post_secrets(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected an object")
    S.set_secrets({k: v for k, v in body.items() if isinstance(v, str)})
    return {"secrets": S.secrets_status()}


@app.post("/api/aliexpress/search")
async def aliexpress_search(request: Request):
    """Search the AliExpress Affiliate API; results are vetted and stored like a feed import."""
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected an object")
    keywords = str(body.get("keywords") or "").strip()[:100]
    category_ids = str(body.get("category_ids") or "").strip()
    ship_to = str(body.get("ship_to") or "").strip().upper()
    if category_ids and not re.match(r"^\d+(,\d+)*$", category_ids):
        raise HTTPException(400, "category_ids must be comma separated numbers")
    if ship_to and not re.match(r"^[A-Z]{2}$", ship_to):
        raise HTTPException(400, "ship_to must be a 2-letter country code")
    if not keywords and not category_ids:
        raise HTTPException(400, "Enter keywords or category ids")
    prices = {}
    for key in ("min_price", "max_price"):
        val = body.get(key)
        if val in (None, ""):
            continue
        try:
            prices[key] = float(val)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{key} must be a number")
        if prices[key] < 0 or prices[key] > 100000:
            raise HTTPException(400, f"{key} is out of range")
    try:
        return await run_in_threadpool(
            lambda: aliexpress_api.discover(
                keywords, hot=bool(body.get("hot")), category_ids=category_ids, ship_to=ship_to,
                sort=str(body.get("sort") or "LAST_VOLUME_DESC"), pages=int(body.get("pages") or 1), **prices))
    except (aliexpress_api.ApiError, ValueError) as exc:
        raise HTTPException(400, str(exc))


# ── trends ──
@app.get("/api/trends")
def get_trends():
    cfg = S.load()
    day = local_now(cfg["timezone"]).strftime("%Y-%m-%d")
    return {"day": day, "top": trends.top_trends(day, 40), "suggestions": trends.suggestions(day, cfg),
            "signals": _count("SELECT COUNT(*) FROM trends WHERE day=?", (day,)),
            "last_research": store.kv_get("last_trend_research")}


@app.post("/api/trends/research")
async def trends_research():
    result = await run_in_threadpool(trends.research)
    store.kv_set("last_trend_research", iso(utcnow()))
    return result


@app.post("/api/trends/draft")
async def trends_draft(request: Request):
    body = await request.json()
    term = str(body.get("term") if isinstance(body, dict) else "").strip()[:100]
    if not term:
        raise HTTPException(400, "term is required")
    cfg = S.load()
    day = local_now(cfg["timezone"]).strftime("%Y-%m-%d")
    source = str(body.get("source") or "google_suggest")
    pick = trends.draft_pick(term, source if source in trends.SOURCE_TEXT else "google_suggest", day, cfg)
    if not pick:
        raise HTTPException(400, "Not enough matching items, or this trend already has a recent pick")
    return {"ok": True, "id": pick["id"], "slug": pick["slug"]}


@app.post("/api/pause/{state}")
def pause(state: str):
    S.save({"paused": state == "on"})
    store.log("warn" if state == "on" else "info", f"Autopilot {'paused' if state == 'on' else 'resumed'}")
    return {"paused": state == "on"}


@app.post("/api/tick")
def run_now():
    return engine.tick()


@app.get("/api/logs")
def logs(limit: int = 200):
    return store.rows("SELECT ts, level, msg FROM events ORDER BY id DESC LIMIT ?", (min(limit, 500),))


# ── static ──
S.PREVIEW.mkdir(parents=True, exist_ok=True)
app.mount("/preview", StaticFiles(directory=str(S.PREVIEW), html=True), name="preview")
if UI_DIR.exists():
    app.mount("/", StaticFiles(directory=str(UI_DIR), html=True), name="ui")
