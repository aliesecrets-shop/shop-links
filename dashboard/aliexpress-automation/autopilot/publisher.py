"""Publishing: render + validate the site, push only the generated paths, then queue the social posts.

Order is always: site first, social second. In dry-run mode nothing leaves this PC: the site is rendered into
data/preview_site and posts are only simulated.
"""

import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import requests

from . import copywriter as W
from . import picker, site, store, validate_site
from . import settings as S
from .util import iso, local_now, local_to_utc_iso, parse_iso, utcnow

OWNED_DIRS = ["picks", "he", "c", "all", "img"]
OWNED_FILES = ["feed.xml", "sitemap.xml", "robots.txt", "index.html"]
GIT_TIMEOUT = 90


# ── git ──
def _git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=S.REPO, capture_output=True, text=True, timeout=GIT_TIMEOUT)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def _sync_to_repo(stage: Path) -> None:
    """Copy only the generated paths from the stage dir into the repo working tree."""
    for d in OWNED_DIRS:
        src, dst = stage / d, S.REPO / d
        if d != "img" and dst.exists():
            shutil.rmtree(dst)
        if src.exists():
            shutil.copytree(src, dst, dirs_exist_ok=True)
    for f in OWNED_FILES:
        if (stage / f).exists():
            shutil.copy(stage / f, S.REPO / f)


def _push(message: str, cfg: dict) -> str:
    """Commit only the generated paths and push to the Pages branch. Returns the commit id."""
    remote, branch = cfg["git_remote"], cfg["git_branch"]
    _git("fetch", remote, branch)
    anc = _git("merge-base", "--is-ancestor", f"{remote}/{branch}", "HEAD", check=False)
    if anc.returncode != 0:
        raise RuntimeError(f"local HEAD is not ahead of {remote}/{branch}; merge it manually once, then retry")
    paths = [p for p in OWNED_DIRS + OWNED_FILES if (S.REPO / p).exists()]
    _git("add", "-A", "--", *paths)
    st = _git("status", "--porcelain", "--", *paths)
    if st.stdout.strip():
        _git("commit", "-m", message, "--", *paths)
    _git("push", remote, f"HEAD:{branch}")
    return _git("rev-parse", "--short", "HEAD").stdout.strip()


def site_live(url: str) -> bool:
    try:
        r = requests.get(url.split("?")[0], timeout=(5, 15), headers={"User-Agent": "autopilot-check"})
        return r.status_code == 200
    except requests.RequestException:
        return False


# ── scheduling posts ──
def _hosted(base: str) -> dict:
    m = store.kv_get("hosted_images", {}) or {}
    return {k: v.replace("{base}", base) for k, v in m.items()}


def queue_posts(pick: dict, cfg: dict, now=None) -> int:
    now = now or utcnow()
    base = cfg["site_base_url"].rstrip("/")
    items = picker.load_items(json.loads(pick["item_ids"]))
    if not items:
        return 0
    ranked = sorted(items, key=lambda i: -i["score"])
    hosted = _hosted(base)
    pk = dict(pick)
    pk["og_url"] = f"{base}/picks/{pick['slug']}/og.jpg"
    made, spot_i = 0, 0
    for channel, ch in cfg["channels"].items():
        if not ch.get("enabled"):
            continue
        slots = [(s, "pick") for s in ch.get("slots", [])] + [(s, "spotlight") for s in ch.get("spotlight_slots", [])]
        for hhmm, kind in slots:
            at = local_to_utc_iso(pick["day"], hhmm, cfg["timezone"])
            at_dt = parse_iso(at)
            if at_dt < now - timedelta(hours=3):
                continue                                    # that slot already passed; don't post stale
            if at_dt < now:
                at = iso(now + timedelta(minutes=2))
            n_before = store.one("SELECT COUNT(*) AS n FROM posts WHERE channel=?", (channel,))["n"]
            variant = n_before
            if kind == "spotlight":
                it = ranked[spot_i % len(ranked)]
                spot_i += 1
                use = [dict(it, image_url=hosted.get(it["id"]) or it["image_url"])]
            else:
                use = items
            c = W.compose(channel, kind, pk, use, cfg, variant)
            fails = W.gate(c["text"], channel, kind, use, cfg, c["lang"])
            if channel == "instagram" and not c["image_url"]:
                fails.append("no image")
            manual = ch.get("manual") and not ch.get("browser")
            status = "blocked" if fails else ("manual" if manual else "queued")
            try:
                store.run(
                    "INSERT INTO posts(pick_id, channel, kind, lang, item_id, scheduled_at, status, text, image_url, link, "
                    "created_at, gate) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pick["id"], channel, kind, c["lang"], use[0]["id"] if kind == "spotlight" else None, at, status,
                     c["text"], c["image_url"], c["link"], iso(now), json.dumps(fails)))
                made += 1
            except Exception as e:                           # UNIQUE violation = already queued
                store.log("warn", f"post not queued ({channel}/{kind}): {e}")
    return made


# ── the publish step ──
def _stage_root(cfg: dict) -> Path:
    return S.PREVIEW


def publish_pick(pick: dict, cfg: dict, now=None) -> dict:
    now = now or utcnow()
    live = not cfg["dry_run"]
    base = cfg["site_base_url"].rstrip("/")
    stage = _stage_root(cfg)
    stage.mkdir(parents=True, exist_ok=True)
    store.run("UPDATE picks SET status='published', published_at=?, note=? WHERE id=?",
              (iso(now), None if live else "dry-run", pick["id"]))
    try:
        stats = site.render(stage, base if live else "http://127.0.0.1:8000/preview", now)
        errors = validate_site.validate(stage, base if live else "http://127.0.0.1:8000/preview")
        if errors:
            raise RuntimeError("site validation failed: " + "; ".join(errors[:5]))
        commit = None
        if live:
            _sync_to_repo(stage)
            commit = _push(f"Publish pick {pick['slug']}", cfg)
    except Exception as e:
        store.run("UPDATE picks SET status='planned', published_at=NULL, note=? WHERE id=?", (str(e)[:500], pick["id"]))
        store.log("error", f"Publish failed for {pick['slug']}: {e}")
        return {"ok": False, "error": str(e)}
    pick = store.one("SELECT * FROM picks WHERE id=?", (pick["id"],))
    n = queue_posts(pick, cfg, now)
    url = f"{base}/picks/{pick['slug']}/"
    store.run("UPDATE picks SET url_en=?, url_he=? WHERE id=?", (url, f"{base}/he/picks/{pick['slug']}/", pick["id"]))
    store.log("info", f"Published {pick['slug']} ({'live' if live else 'dry-run'}), queued {n} posts")
    return {"ok": True, "live": live, "posts": n, "stats": stats}


def publish_due(now=None) -> list:
    """Publish the approved pick for today (after publish_hour). Older approved picks are skipped as stale."""
    cfg = S.load()
    if cfg["paused"]:
        return []
    now = now or utcnow()
    ln = local_now(cfg["timezone"])
    today = ln.strftime("%Y-%m-%d")
    due = store.rows("SELECT * FROM picks WHERE status='approved' AND day<=? ORDER BY day DESC", (today,))
    out = []
    for p in due:
        if p["day"] < today:
            store.run("UPDATE picks SET status='skipped', note='stale' WHERE id=?", (p["id"],))
            continue
        if ln.hour < cfg["publish_hour"]:
            continue
        issues = picker.review_pick(p, cfg, now)
        if issues:
            store.run("UPDATE picks SET status='planned', gate=? WHERE id=?", (json.dumps(issues), p["id"]))
            store.log("warn", f"Pick {p['slug']} failed review: {issues[:3]}")
            continue
        out.append(publish_pick(p, cfg, now))
    return out
