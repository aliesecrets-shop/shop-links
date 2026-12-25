"""The autopilot loop: inbox -> plan -> publish -> send. One tick per minute, safe to run at any time."""

import json
import threading
from datetime import timedelta

from . import aliexpress_api, channels, feed, picker, publisher, store, trends
from . import copywriter as W
from . import settings as S
from .util import iso, local_now, parse_iso, utcnow

_tick_lock = threading.Lock()
MAX_ATTEMPTS = 3
EXPIRE_AFTER = timedelta(hours=6)


def _items_for(post: dict) -> list:
    pick = store.one("SELECT * FROM picks WHERE id=?", (post["pick_id"],))
    if not pick:
        return []
    ids = [post["item_id"]] if post["kind"] == "spotlight" and post["item_id"] else json.loads(pick["item_ids"])
    return picker.load_items(ids)


def send_due(now=None) -> int:
    cfg = S.load()
    if cfg["paused"]:
        return 0
    now = now or utcnow()
    sent = 0
    due = store.rows("SELECT * FROM posts WHERE status='queued' AND scheduled_at<=? ORDER BY scheduled_at", (iso(now),))
    done_channels = set()
    for post in due:
        ch = post["channel"]
        chcfg = cfg["channels"].get(ch, {})
        if not chcfg.get("enabled"):
            continue
        if ch in done_channels:                              # at most one post per channel per tick
            continue
        if now - parse_iso(post["scheduled_at"]) > EXPIRE_AFTER:
            store.run("UPDATE posts SET status='expired' WHERE id=?", (post["id"],))
            continue
        items = _items_for(post)
        fails = W.gate(post["text"], ch, post["kind"], items, cfg, post["lang"], now) if items else ["items missing"]
        if fails:
            store.run("UPDATE posts SET status='blocked', gate=? WHERE id=?", (json.dumps(fails), post["id"]))
            store.log("warn", f"Post {post['id']} blocked at send time: {fails[:2]}")
            continue
        if cfg["dry_run"]:
            store.run("UPDATE posts SET status='dry', sent_at=? WHERE id=?", (iso(now), post["id"]))
            store.log("info", f"[dry-run] would send {ch}/{post['kind']} post {post['id']}")
            continue
        pick = store.one("SELECT * FROM picks WHERE id=?", (post["pick_id"],))
        if not publisher.site_live(pick["url_en"] or ""):
            continue                                         # the page is not online yet; try again next tick
        sender = channels.SENDERS.get(ch)
        if not sender:
            continue
        done_channels.add(ch)
        try:
            ext = sender(post, cfg)
            store.run("UPDATE posts SET status='sent', ext_id=?, sent_at=?, attempts=attempts+1, error=NULL WHERE id=?",
                      (ext, iso(now), post["id"]))
            store.log("info", f"Sent {ch}/{post['kind']} post {post['id']}")
            sent += 1
        except channels.SendError as e:
            err = channels.scrub(e)
            if e.rate_limited and ch in ("facebook_page", "instagram"):
                store.run("UPDATE posts SET status='manual', error=?, attempts=attempts+1 WHERE id=?", (err, post["id"]))
                store.log("warn", f"{ch} post {post['id']} rate limited; moved to manual posting")
            elif e.uncertain:
                store.run("UPDATE posts SET status='uncertain', error=?, attempts=attempts+1 WHERE id=?", (err, post["id"]))
            elif ch == "facebook_group" and (e.config or post["attempts"] + 1 >= MAX_ATTEMPTS):
                store.run("UPDATE posts SET status='manual', error=?, attempts=attempts+1 WHERE id=?", (err, post["id"]))
                store.log("warn", f"facebook_group post {post['id']} could not be automated; left for manual posting")
            elif e.config:
                store.run("UPDATE posts SET status='failed', error=?, attempts=attempts+1 WHERE id=?", (err, post["id"]))
            else:
                att = post["attempts"] + 1
                wait = e.retry_after or 15 * 60 * att
                if att >= MAX_ATTEMPTS:
                    store.run("UPDATE posts SET status='failed', error=?, attempts=? WHERE id=?", (err, att, post["id"]))
                else:
                    store.run("UPDATE posts SET error=?, attempts=?, scheduled_at=? WHERE id=?",
                              (err, att, iso(now + timedelta(seconds=wait)), post["id"]))
            store.log("error", f"{ch} post {post['id']}: {err}")
        except Exception as e:                               # a bug must never crash the loop
            store.run("UPDATE posts SET status='failed', error=? WHERE id=?", (channels.scrub(e), post["id"]))
            store.log("error", f"{ch} post {post['id']} crashed: {channels.scrub(e)}")
    return sent


def tick(now=None) -> dict:
    """One pass of the whole pipeline. Never raises."""
    if not _tick_lock.acquire(blocking=False):
        return {"skipped": "busy"}
    out = {}
    try:
        now = now or utcnow()
        store.init()
        store.kv_set("last_tick", iso(now))
        cfg = S.load()
        if cfg["paused"]:
            return {"paused": True}
        try:
            out["feeds"] = feed.scan_inbox()
        except Exception as e:
            store.log("error", f"inbox scan failed: {e}")
        if cfg.get("trend_research_daily"):
            today = local_now(cfg["timezone"]).strftime("%Y-%m-%d")
            if store.kv_get("last_trend_day", "") != today:
                store.kv_set("last_trend_day", today)       # set first: a failing source must not retry every minute
                try:
                    out["trends"] = trends.research(cfg, now=now)
                    store.kv_set("last_trend_research", iso(now))
                except Exception as e:
                    store.log("error", f"trend research failed: {e}")
        last_plan = store.kv_get("last_plan", "")
        if not last_plan or now - parse_iso(last_plan) > timedelta(minutes=30):
            try:
                made = picker.plan(now)
                out["planned"] = len(made)
                store.kv_set("last_plan", iso(now))
            except Exception as e:
                store.log("error", f"planning failed: {e}")
        try:
            out["published"] = publisher.publish_due(now)
        except Exception as e:
            store.log("error", f"publish failed: {e}")
        try:
            out["sent"] = send_due(now)
        except Exception as e:
            store.log("error", f"send failed: {e}")
        return out
    finally:
        _tick_lock.release()


def weekly_api_discovery(now=None) -> dict:
    """Import AliExpress hot products once per scheduled weekly run; vetting remains unchanged."""
    cfg = S.load()
    if not cfg.get("weekly_api_discovery"):
        return {"skipped": "disabled"}
    now = now or utcnow()
    result = aliexpress_api.discover("", hot=True, sort="LAST_VOLUME_DESC", pages=3)
    store.kv_set("last_weekly_api_discovery", iso(now))
    store.log("info", f"Weekly AliExpress best-seller import: {result['stats']['rows']} found, "
                       f"{result['stats']['new']} new, {result['stats']['featured']} featured")
    return result


def go_live() -> dict:
    """Leave dry-run: drop simulated posts and let dry-run picks be published for real (if still current)."""
    cfg = S.load()
    today = local_now(cfg["timezone"]).strftime("%Y-%m-%d")
    store.run("DELETE FROM posts WHERE status IN ('dry','queued','blocked','manual')")
    for p in store.rows("SELECT * FROM picks WHERE status='published' AND note='dry-run'"):
        if p["day"] >= today:
            store.run("UPDATE picks SET status='approved', published_at=NULL, note=NULL WHERE id=?", (p["id"],))
        else:
            store.run("UPDATE picks SET status='skipped', note='dry-run, stale' WHERE id=?", (p["id"],))
    S.save({"dry_run": False})
    store.log("info", "Dry-run switched off: autopilot is live")
    return {"dry_run": False}
