"""Curation: decide which items go into which pick, on which day. Fully automatic, deterministic and explainable."""

import json
from datetime import datetime, timedelta

from . import copywriter as W
from . import settings as S
from . import store, taxonomy, vet
from .util import iso, local_now, slugify, utcnow

THEME_SPREAD_DAYS = 7


def _load(ids):
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    rows = store.rows(f"SELECT * FROM items WHERE id IN ({q})", tuple(ids))
    by = {r["id"]: r for r in rows}
    out = []
    for i in ids:
        r = by.get(i)
        if r:
            try:
                r["flags"] = json.loads(r["flags"] or "[]")
            except ValueError:
                r["flags"] = []
            out.append(r)
    return out


def load_items(ids):
    return _load(ids)


def _pool(cfg, now):
    """Items allowed to appear in a new pick right now."""
    fresh = iso(now - timedelta(days=cfg["max_feed_age_days"]))
    recent_day = (now - timedelta(days=cfg["cooldown_days"])).strftime("%Y-%m-%d")
    used = set()
    for p in store.rows("SELECT item_ids FROM picks WHERE status!='skipped' AND day>=?", (recent_day,)):
        used.update(json.loads(p["item_ids"] or "[]"))
    rows = store.rows(
        "SELECT * FROM items WHERE tier='feature' AND excluded=0 AND last_seen>=? AND image_url!='' "
        "ORDER BY score DESC", (fresh,))
    out = []
    for r in rows:
        if r["id"] in used:
            continue
        r["flags"] = json.loads(r["flags"] or "[]")
        out.append(r)
    return out


def _diverse(cands, n):
    """Pick n items, skipping near-duplicates and repeated sellers (same first word)."""
    chosen, toks, firsts = [], [], set()
    for it in cands:
        t = vet.title_tokens(it["title"])
        first = (it["short_name"].split(" ")[0] or "").lower()
        if any(vet.similar(t, x) for x in toks):
            continue
        if first and first in firsts and len(first) > 2:
            continue
        chosen.append(it)
        toks.append(t)
        firsts.add(first)
        if len(chosen) == n:
            break
    return chosen


def _recent_scopes(day, cfg):
    since = (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=THEME_SPREAD_DAYS)).strftime("%Y-%m-%d")
    out = {}
    for p in store.rows("SELECT day, niche, cat_slug, theme_key FROM picks WHERE status!='skipped' AND day>=? AND day<?",
                        (since, day)):
        scope = p["niche"] or p["cat_slug"]
        out[scope] = max(out.get(scope, ""), p["day"])
        out[p["theme_key"]] = max(out.get(p["theme_key"], ""), p["day"])
    return out


def _themes(pool, cfg, day, now):
    """Candidate (theme_key, theme, niche, cat, cap, items) tuples."""
    n = cfg["pick_size"]
    out = []
    by_scope = {}
    for it in pool:
        scope = ("niche", it["niche"]) if it["niche"] else ("cat", it["cat_slug"])
        by_scope.setdefault(scope, []).append(it)
    for (kind, key), items in by_scope.items():
        niche, cat = (key, None) if kind == "niche" else (None, key)
        if len(items) >= n + 2:
            top = sorted(items, key=lambda i: (-i["orders"], -i["score"]))
            out.append((f"top_orders:{key}", "top_orders", niche, cat, None, top))
            for cap in (10, 20, 50):
                cheap = [i for i in items if i["price"] <= cap]
                if len(cheap) >= n + 1:
                    out.append((f"under_cap:{key}:{cap}", "under_cap", niche, cat, cap,
                                sorted(cheap, key=lambda i: (-i["score"], -i["orders"]))))
    coup = [i for i in pool if W.valid_coupon(i, now)]
    if len(coup) >= cfg["min_pick_size"]:
        coup.sort(key=lambda i: i["coupon_end"])
        out.append(("coupon", "coupon", None, None, None, coup))
    wd = datetime.strptime(day, "%Y-%m-%d").weekday()
    if wd == 4:                                         # Friday digest: most-ordered across categories
        seen_cat, mix = set(), []
        for it in sorted(pool, key=lambda i: -i["orders"]):
            if it["cat_slug"] not in seen_cat:
                seen_cat.add(it["cat_slug"])
                mix.append(it)
        if len(mix) >= n:
            out.append(("weekly", "weekly", None, None, None, mix))
    return out


def _price_drops(pool):
    """Items whose price fell at least 10% versus their earlier recorded price (needs 2+ feeds)."""
    drops = []
    for it in pool[:600]:
        h = store.rows("SELECT price FROM price_history WHERE item_id=? ORDER BY day", (it["id"],))
        if len(h) >= 2 and h[0]["price"] > 0 and it["price"] <= h[0]["price"] * 0.9:
            drops.append(it)
    return drops


def build_pick(day: str, now=None, force_theme: str = None):
    """Create (and store) one pick for local date `day`. Returns the pick row or None if nothing suitable."""
    cfg = S.load()
    now = now or utcnow()
    pool = _pool(cfg, now)
    if len(pool) < cfg["min_pick_size"]:
        return None
    recent = _recent_scopes(day, cfg)
    cands = _themes(pool, cfg, day, now)
    drops = _price_drops(pool)
    if len(drops) >= cfg["min_pick_size"] + 1:
        cands.append(("drop", "drop", None, None, None, sorted(drops, key=lambda i: -i["score"])))
    if force_theme:
        cands = [c for c in cands if c[0].startswith(force_theme)]

    best, best_val = None, -1e9
    n = cfg["pick_size"]
    for key, theme, niche, cat, cap, items in cands:
        chosen = _diverse(items, n)
        if len(chosen) < cfg["min_pick_size"]:
            continue
        val = sum(i["score"] for i in chosen) / len(chosen)
        scope = niche or cat or theme
        last = recent.get(scope)
        if last:
            gap = (datetime.strptime(day, "%Y-%m-%d") - datetime.strptime(last, "%Y-%m-%d")).days
            val -= 100 if gap <= 2 else 25
        if theme in ("coupon", "weekly") and recent.get(key):
            val -= 100
        if theme in ("coupon", "weekly", "drop"):
            val += 6                                     # real deadlines / real events are the best hooks
        if val > best_val:
            best, best_val = (key, theme, niche, cat, cap, chosen), val
    if not best:
        return None
    key, theme, niche, cat, cap, chosen = best
    if theme == "under_cap":                            # tightest honest cap for the chosen items
        top_price = max(i["price"] for i in chosen)
        cap = next((c for c in (10, 20, 50) if top_price <= c), cap)

    label_en = W.label_for(niche, cat, "en")
    label_he = W.label_for(niche, cat, "he")
    title_en, title_he = W.theme_titles(theme, label_en, label_he, len(chosen), cap)
    slug_base = f"{day}-{slugify(title_en, 40)}"
    slug, k = slug_base, 2
    while store.one("SELECT 1 FROM picks WHERE slug=?", (slug,)):
        slug = f"{slug_base}-{k}"
        k += 1
    ids = [i["id"] for i in chosen]
    intro_en = W.intro("en", chosen, label_en if theme != "coupon" else "AliExpress", day, slug, now)
    intro_he = W.intro("he", chosen, label_he if theme != "coupon" else "אליאקספרס", day, slug, now)
    issues = review_pick({"item_ids": json.dumps(ids), "intro_en": intro_en, "intro_he": intro_he}, cfg, now)
    status = "approved" if (cfg["auto_approve"] and not issues) else "planned"
    pid = store.run(
        "INSERT INTO picks(slug, kind, theme_key, day, cat_slug, niche, title_en, title_he, intro_en, intro_he, "
        "item_ids, status, created_at, note, gate) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (slug, "daily", key, day, cat, niche, title_en, title_he, intro_en, intro_he, json.dumps(ids), status,
         iso(now), None, json.dumps(issues)))
    store.log("info", f"Planned pick {slug} ({status}) with {len(ids)} items")
    return store.one("SELECT * FROM picks WHERE id=?", (pid,))


def review_pick(pick: dict, cfg: dict, now=None) -> list:
    """Pre-publish checks on a pick. Empty list = OK."""
    now = now or utcnow()
    ids = json.loads(pick["item_ids"]) if isinstance(pick["item_ids"], str) else pick["item_ids"]
    items = _load(ids)
    issues = []
    if len(items) < cfg["min_pick_size"] or len(items) > 5:
        issues.append(f"pick has {len(items)} items (need {cfg['min_pick_size']}-5)")
    fresh = iso(now - timedelta(days=cfg["max_feed_age_days"] + 4))
    for it in items:
        if it["tier"] != "feature" or it["excluded"]:
            issues.append(f"item {it['id']} is no longer eligible")
        if (it["last_seen"] or "") < fresh:
            issues.append(f"item {it['id']} was not in a recent feed")
        if not it["image_url"]:
            issues.append(f"item {it['id']} has no image")
    for lang, key in (("en", "intro_en"), ("he", "intro_he")):
        words = len((pick.get(key) or "").split())
        if words < 45:
            issues.append(f"{lang} intro too short ({words} words)")
        if W.BANNED.search(pick.get(key) or ""):
            issues.append(f"{lang} intro has a banned phrase")
    return issues


def drop_item_from_upcoming(item_id: str) -> int:
    """An item was excluded: discard unpublished picks that contain it so they get rebuilt without it."""
    n = 0
    for p in store.rows("SELECT id, item_ids FROM picks WHERE status IN ('approved','planned')"):
        if item_id in json.loads(p["item_ids"] or "[]"):
            store.run("UPDATE picks SET status='skipped', note='item excluded' WHERE id=?", (p["id"],))
            n += 1
    if n:
        store.kv_set("last_plan", "")
    return n


def plan(now=None) -> list:
    """Make sure the next `plan_horizon_days` local days each have a pick."""
    cfg = S.load()
    now = now or utcnow()
    today = local_now(cfg["timezone"]).strftime("%Y-%m-%d")
    made = []
    for d in range(cfg["plan_horizon_days"]):
        day = (datetime.strptime(today, "%Y-%m-%d") + timedelta(days=d)).strftime("%Y-%m-%d")
        if store.one("SELECT 1 FROM picks WHERE day=? AND kind='daily' AND status!='skipped'", (day,)):
            continue
        p = build_pick(day, now)
        if p:
            made.append(p)
        else:
            store.log("warn", f"No suitable pick could be built for {day} (not enough fresh, eligible items)")
            break
    return made
