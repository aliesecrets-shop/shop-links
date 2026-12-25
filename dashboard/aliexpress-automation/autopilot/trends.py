"""Trend researcher: collects what people search for, ties it to products we really have, drafts picks for approval.

Sources (all free, no keys, each one optional - a failing source never stops the others):
  google_trends   Google Trends daily-trending RSS, per region
  google_suggest  Google autocomplete for "best <seed>" / "<seed> for" (what shoppers type)
  mastodon        mastodon.social trending hashtags

Honesty rules: a trend is only used when at least `min_pick_size` eligible items genuinely match its words, the copy says
where the signal came from (never "viral" or "everyone is buying"), and drafts always wait for your approval.
"""

import json
import math
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import timedelta

import requests

from . import copywriter as W
from . import picker
from . import settings as S
from . import store
from .util import iso, local_now, slugify, utcnow

UA = {"User-Agent": "Mozilla/5.0 (compatible; AliSecretsAutopilot/1.0)"}
TIMEOUT = 10
TREND_COOLDOWN_DAYS = 14
STOP = {"the", "for", "and", "with", "best", "top", "new", "how", "what", "near", "cheap", "buy", "online",
        "price", "review", "reviews", "vs", "from", "your", "you", "are", "can", "2024", "2025", "2026"}
SOURCE_WEIGHT = {"google_suggest": 1.0, "google_trends": 0.9, "mastodon": 0.5}
SOURCE_TEXT = {
    "google_trends": ("trending on Google right now", "ברשימת הטרנדים של גוגל"),
    "google_suggest": ("a popular search on Google", "מהחיפושים הפופולריים בגוגל"),
    "mastodon": ("trending on Mastodon", "ברשימת הנושאים החמים במסטודון"),
}


# ── collection ────────────────────────────────────────────────────────────────
def _get(url, params=None, session=None):
    r = (session or requests).get(url, params=params, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    return r


def _traffic(text: str) -> float:
    m = re.match(r"\s*([\d,]+)\s*([KkMm]?)", text or "")
    if not m:
        return 0.0
    n = float(m.group(1).replace(",", "") or 0)
    return n * {"": 1, "k": 1e3, "m": 1e6}[m.group(2).lower()]


def google_trends(geos, session=None) -> list:
    out = []
    for geo in geos:
        if not re.fullmatch(r"[A-Z]{2}", str(geo)):
            continue
        text = _get("https://trends.google.com/trending/rss", {"geo": geo}, session).text
        if "<!DOCTYPE" in text or "<!ENTITY" in text:      # never parse documents that declare entities
            continue
        root = ET.fromstring(text)
        for item in root.iter("item"):
            term, traffic = (item.findtext("title") or "").strip(), 0.0
            for child in item:
                if child.tag.endswith("approx_traffic"):
                    traffic = _traffic(child.text)
            if term:
                # 1K searches -> 30, 10K -> 40, 100K -> 50 ... capped to 100
                out.append({"term": term, "source": "google_trends", "geo": geo,
                            "score": min(100.0, 10 * math.log10(max(traffic, 1)) + 10), "meta": {"traffic": traffic}})
    return out


def google_suggest(seeds, session=None, pause=0.2) -> list:
    out = []
    for seed in seeds:
        for q in (f"best {seed}", f"{seed} for"):
            try:
                data = _get("https://suggestqueries.google.com/complete/search",
                            {"client": "firefox", "q": q}, session).json()
            except (requests.RequestException, ValueError):
                continue
            for rank, term in enumerate(data[1][:8] if len(data) > 1 else []):
                out.append({"term": term.strip(), "source": "google_suggest", "geo": "",
                            "score": 70.0 - rank * 5, "meta": {"seed": seed, "query": q, "rank": rank + 1}})
            time.sleep(pause)
    return out


def mastodon(session=None) -> list:
    data = _get("https://mastodon.social/api/v1/trends/tags", session=session).json()
    out = []
    for t in data[:20]:
        uses = sum(int(h.get("uses", 0)) for h in t.get("history", [])[:2])
        out.append({"term": t.get("name", ""), "source": "mastodon", "geo": "",
                    "score": min(100.0, 10 * math.log10(max(uses, 1)) + 10), "meta": {"uses": uses}})
    return [o for o in out if o["term"]]


def collect(cfg=None, session=None, now=None) -> dict:
    """Fetch every source, store today's signals. Returns {'new': n, 'errors': {source: message}}."""
    cfg = cfg or S.load()
    now = now or utcnow()
    day = local_now(cfg["timezone"]).strftime("%Y-%m-%d")
    errors, signals = {}, []
    for name, fn in (("google_trends", lambda: google_trends(cfg["trend_geos"], session)),
                     ("google_suggest", lambda: google_suggest(cfg["trend_seeds"], session)),
                     ("mastodon", lambda: mastodon(session))):
        try:
            signals += fn()
        except (requests.RequestException, ValueError, ET.ParseError) as e:
            errors[name] = f"{type(e).__name__}: {str(e)[:120]}"
            store.log("warn", f"Trend source {name} failed: {errors[name]}")
    new = 0
    for s in signals:
        if not s["term"]:
            continue
        before = store.one("SELECT id FROM trends WHERE term=? AND source=? AND geo=? AND day=?",
                           (s["term"].lower(), s["source"], s["geo"], day))
        store.run("INSERT INTO trends(term, source, geo, day, score, meta, seen_at) VALUES (?,?,?,?,?,?,?) "
                  "ON CONFLICT(term, source, geo, day) DO UPDATE SET score=MAX(score, excluded.score), "
                  "meta=excluded.meta, seen_at=excluded.seen_at",
                  (s["term"].lower(), s["source"], s["geo"], day, s["score"], json.dumps(s["meta"]), iso(now)))
        new += 0 if before else 1
    store.log("info", f"Trend research: {len(signals)} signals, {new} new, {len(errors)} source errors")
    return {"day": day, "signals": len(signals), "new": new, "errors": errors}


# ── matching ──────────────────────────────────────────────────────────────────
def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def term_tokens(term: str) -> set:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", (term or "").lower()) if len(w) > 2 and w not in STOP}


def match_items(term: str, pool: list) -> list:
    """Pool items whose title genuinely contains the trend's words (all of them for 1-2 words, else at least 75%)."""
    tokens = term_tokens(term)
    if not tokens:
        return []
    need = len(tokens) if len(tokens) <= 2 else math.ceil(len(tokens) * 0.75)
    out = []
    for it in pool:
        have = {_stem(w) for w in re.findall(r"[a-z0-9]+", (it["title"] or "").lower())}
        if len(tokens & have) >= need:
            out.append(it)
    return out


def top_trends(day: str, limit: int = 60) -> list:
    """Today's signals merged per term (best weighted score wins), best first."""
    merged = {}
    for r in store.rows("SELECT * FROM trends WHERE day=?", (day,)):
        w = r["score"] * SOURCE_WEIGHT.get(r["source"], 0.5)
        cur = merged.get(r["term"])
        if not cur or w > cur["score"]:
            merged[r["term"]] = {"term": r["term"], "source": r["source"], "geo": r["geo"], "score": round(w, 1)}
    return sorted(merged.values(), key=lambda t: -t["score"])[:limit]


def suggestions(day: str, cfg=None, now=None, limit: int = 40) -> list:
    """Trends that can be tied to enough eligible items right now, with the matching items."""
    cfg = cfg or S.load()
    now = now or utcnow()
    pool = picker._pool(cfg, now)
    out = []
    for t in top_trends(day, 300):
        chosen = picker._diverse(match_items(t["term"], pool), cfg["pick_size"])
        if len(chosen) >= cfg["min_pick_size"]:
            out.append({**t, "items": [{"id": i["id"], "short_name": i["short_name"], "price": i["price"],
                                        "orders": i["orders"]} for i in chosen]})
        if len(out) >= limit:
            break
    return out


# ── drafting ──────────────────────────────────────────────────────────────────
def _recent_trend_slugs(day: str) -> set:
    since = (local_now(S.load()["timezone"]) - timedelta(days=TREND_COOLDOWN_DAYS)).strftime("%Y-%m-%d")
    return {p["theme_key"] for p in store.rows(
        "SELECT theme_key FROM picks WHERE kind='trend' AND status!='skipped' AND day>=?", (since,))}


def draft_pick(term: str, source: str, day: str, cfg=None, now=None):
    """Create a 'planned' (never auto-approved) trend pick for `term`. Returns the pick row or None."""
    cfg = cfg or S.load()
    now = now or utcnow()
    key = f"trend:{slugify(term, 40)}"
    if key in _recent_trend_slugs(day):
        return None
    chosen = picker._diverse(match_items(term, picker._pool(cfg, now)), cfg["pick_size"])
    if len(chosen) < cfg["min_pick_size"]:
        return None
    ids = [i["id"] for i in chosen]
    for p in store.rows("SELECT item_ids FROM picks WHERE kind='trend' AND status!='skipped' AND day>=?",
                        ((local_now(cfg["timezone"]) - timedelta(days=TREND_COOLDOWN_DAYS)).strftime("%Y-%m-%d"),)):
        if len(set(ids) & set(json.loads(p["item_ids"] or "[]"))) * 2 >= len(ids):
            return None                                  # same products as a recent trend pick: not a new post
    shown = term.strip()
    shown_en = shown[:1].upper() + shown[1:]
    src_en, src_he = SOURCE_TEXT.get(source, SOURCE_TEXT["google_suggest"])
    prefix = "Trending now" if source == "google_trends" else ("Popular search" if source == "google_suggest" else "Trending")
    prefix_he = "טרנד" if source != "google_suggest" else "חיפוש פופולרי"
    title_en = f"{prefix}: {shown_en}"
    title_he = f"{prefix_he}: {W.ltr(shown_en, 'he')}"
    slug_base = f"{day}-{slugify(term, 40)}"
    slug, k = slug_base, 2
    while store.one("SELECT 1 FROM picks WHERE slug=?", (slug,)):
        slug = f"{slug_base}-{k}"
        k += 1
    lead_en = (f"\"{shown_en}\" is {src_en} on {day}. Being searched often does not make a product good, "
               f"so treat the list below as a starting point and read each listing.")
    lead_he = (f"\"{W.ltr(shown_en, 'he')}\" {src_he} ב-{day}. חיפוש תכוף לא הופך מוצר לטוב, "
               f"ולכן כדאי להתייחס לרשימה כנקודת התחלה ולקרוא כל מודעה.")
    niches = Counter(i["niche"] for i in chosen if i.get("niche"))
    niche = niches.most_common(1)[0][0] if niches else None
    intro_en = lead_en + " " + W.intro("en", chosen, shown_en, day, slug, now)
    intro_he = lead_he + " " + W.intro("he", chosen, W.ltr(shown_en, "he"), day, slug, now)
    ids = [i["id"] for i in chosen]
    issues = picker.review_pick({"item_ids": json.dumps(ids), "intro_en": intro_en, "intro_he": intro_he}, cfg, now)
    pid = store.run(
        "INSERT INTO picks(slug, kind, theme_key, day, cat_slug, niche, title_en, title_he, intro_en, intro_he, "
        "item_ids, status, created_at, note, gate) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (slug, "trend", key, day, chosen[0]["cat_slug"], niche, title_en, title_he, intro_en, intro_he,
         json.dumps(ids), "planned", iso(now), f"trend source: {source}", json.dumps(issues)))
    store.log("info", f"Drafted trend pick {slug} from {source}")
    return store.one("SELECT * FROM picks WHERE id=?", (pid,))


def research(cfg=None, session=None, now=None, max_drafts: int = 2) -> dict:
    """Collect signals, then draft up to `max_drafts` picks for the best terms we can back with real items."""
    cfg = cfg or S.load()
    now = now or utcnow()
    result = collect(cfg, session, now)
    day = result["day"]
    drafted = []
    for t in suggestions(day, cfg, now, limit=max_drafts * 4):
        if len(drafted) >= max_drafts:
            break
        p = draft_pick(t["term"], t["source"], day, cfg, now)
        if p:
            drafted.append({"id": p["id"], "slug": p["slug"], "title": p["title_en"]})
    result["drafted"] = drafted
    return result
