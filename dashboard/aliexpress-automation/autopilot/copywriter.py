"""Copywriter + quality gate.

All wording is rule generated from real feed fields. It never claims personal use, testing, ratings or reviews,
and only shows urgency when a coupon has a real end date. Templates follow the marketing review in POSTING_PLAN.md.
"""

import hashlib
import json
import re
from datetime import timedelta
from urllib.parse import urlparse

from . import taxonomy
from .util import date_long, iso, money, orders_text, parse_iso, utcnow

RLM, LRM = "\u200f", "\u200e"

DISCLOSURE = {
    "en": "Affiliate links: I may earn a commission if you buy, at no extra cost to you.",
    "he": "קישורי שותפים: ייתכן שאקבל עמלה על רכישה, ללא עלות נוספת עבורך.",
}

DISCLOSURE_SHORT = {
    "en": "Affiliate link",
    "he": "קישור שותפים",
}

LIMITS = {"telegram": 4096, "telegram_photo": 1024, "facebook_page": 5000, "instagram": 2200,
          "bluesky": 300, "mastodon": 480, "facebook_group": 5000}
MAX_HASHTAGS = {"telegram": 1, "facebook_page": 2, "instagram": 5, "bluesky": 2, "mastodon": 2, "facebook_group": 0}

NICHE_TAGS = {"car": "CarAccessories", "cycling": "Cycling", "fishing": "Fishing", "coffee": "CoffeeGear",
              "watches": "Watches", "audio": "Audio", "gaming": "Gaming", "pc": "DeskSetup", "charging": "Gadgets",
              "tools": "DIYTools", "camping": "Camping", "kids-toys": "Toys", "beauty": "Beauty",
              "fashion": "Fashion", "bags": "Travel", "cleaning": "HomeCleaning", "smart-home": "SmartHome",
              "home": "HomeUpgrade"}

# Phrases that are never allowed in any generated post.
BANNED = re.compile(
    r"\bI (bought|ordered|tested|tried|use|used|love|swear)\b|\bwe (bought|ordered|tested|tried)\b|"
    r"\b(guaranteed?|best ever|highest quality|only \d+ left|selling fast|hurry|last chance|don'?t miss|"
    r"grab it before|ends tonight)\b|"
    r"הזמנתי|קניתי|בדקתי|ממליצ(ה|ים)? בחום|מובטח|הכי טוב ב|נשארו רק|מהרו|אל תפספסו|"
    r"תתפסו לפני|הזדמנות אחרונה",
    re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2B06\u2705]")
URL = re.compile(r"https?://[^\s]+")


def _h(s: str) -> int:
    return int(hashlib.sha1(s.encode()).hexdigest()[:8], 16)


def ltr(s: str, lang: str) -> str:
    return f"{LRM}{s}{LRM}" if lang == "he" else s


def rtl_line(line: str, lang: str) -> str:
    """Hebrew posts: make sure a line that starts with a Latin letter or digit still renders right-to-left."""
    if lang != "he" or not line.strip() or line.startswith("http"):
        return line
    first = line.lstrip()[0]
    if "\u0590" <= first <= "\u05ff" or first in (RLM,) or EMOJI.match(first):
        return line
    return RLM + line


def valid_coupon(item: dict, now=None) -> bool:
    """A coupon is only shown when it has a real end date more than 24h away (feed time zones are approximate)."""
    if not item.get("coupon_code") or not item.get("coupon_end"):
        return False
    now = now or utcnow()
    try:
        return parse_iso(item["coupon_end"]) > now + timedelta(hours=24)
    except ValueError:
        return False


def real_discount(item: dict):
    """Discount shown to readers: only when the original price is plausible."""
    flags = item.get("flags") or []
    if isinstance(flags, str):
        try:
            flags = json.loads(flags)
        except ValueError:
            flags = []
    d = item.get("discount_pct")
    if d is None or "inflated_anchor" in flags or d < 5 or d > 85:
        return None
    return int(round(d))


def coupon_line(item: dict, lang: str, now=None) -> str:
    if not valid_coupon(item, now):
        return ""
    end = date_long(item["coupon_end"][:10], lang)
    val = item.get("coupon_value")
    mn = item.get("coupon_min")
    if lang == "he":
        core = f"קופון {item['coupon_code']}"
        if val and mn:
            core += f": {ltr(money(val), lang)} הנחה בקנייה מעל {ltr(money(mn), lang)}"
        return f"🎟 {core} · בתוקף עד {end}"
    core = f"Coupon {item['coupon_code']}"
    if val and mn:
        core += f": {money(val)} off orders over {money(mn)}"
    return f"🎟 {core} · valid until {end}"


# ── Titles, intros, item captions (used by the pick pages) ─────────────────────
def label_for(scope_niche, scope_cat, lang):
    if scope_niche:
        return taxonomy.niche_label(scope_niche, lang)
    if scope_cat:
        info = next((v for v in taxonomy.CATEGORIES.values() if v[0] == scope_cat), None)
        if info:
            return info[2] if lang == "he" else info[1]
    return "AliExpress"


def theme_titles(theme: str, label_en: str, label_he: str, n: int, cap=None, code=None):
    if theme == "top_orders":
        return (f"{label_en}: the most-ordered picks", f"{label_he}: הפריטים עם הכי הרבה הזמנות")
    if theme == "under_cap":
        return (f"{label_en} under ${cap}", f"{label_he} עד {cap} דולר")
    if theme == "coupon":
        return ("Coupons that are still valid", "קופונים שעדיין בתוקף")
    if theme == "weekly":
        return ("This week's most-ordered finds", "הפריטים עם הכי הרבה הזמנות השבוע")
    if theme == "drop":
        return (f"Price drops: {label_en}", f"ירידות מחיר: {label_he}")
    return (f"{label_en}: {n} picks", f"{label_he}: {n} בחירות")


def intro(lang: str, items: list, label: str, day: str, slug: str, now=None) -> str:
    n = len(items)
    prices = [i["price"] for i in items]
    lo, hi = min(prices), max(prices)
    top = max(items, key=lambda i: i["orders"])
    top_o = orders_text(top["orders"], lang)
    date = date_long(day, lang)
    if label in ("AliExpress", "אליאקספרס"):
        label = "קטגוריות שונות" if lang == "he" else "different categories"
    cp = next((i for i in items if valid_coupon(i, now)), None)
    best = max((i for i in items if real_discount(i)), key=lambda i: real_discount(i), default=None)
    v = _h(slug) % 2
    if lang == "he":
        a = [f"{n} פריטים ב{label}, במחירים שבין {ltr(money(lo), lang)} ל-{ltr(money(hi), lang)}, לפי רשימות אליאקספרס ב-{date}.",
             f"ריכזנו {n} פריטים ב{label} שמחירם בין {ltr(money(lo), lang)} ל-{ltr(money(hi), lang)}, על פי הרשימות באליאקספרס ב-{date}."][v]
        b = f"לפריט הפופולרי ביותר ברשימה יש {top_o}."
        c = "בחרנו לפי כמות הזמנות, מחיר והנחה, ולא לפי ניסיון אישי, ולכן כדאי לקרוא את עמוד המוצר לפני הרכישה."
        d = "מחירים וקופונים משתנים ללא הודעה מראש, ולכן יש לוודא את המחיר הסופי באליאקספרס."
        e = ""
        if cp:
            e = coupon_line(cp, "he", now).replace("🎟 ", "") + "."
        elif best:
            e = f"ההנחה הגדולה ברשימה: {real_discount(best)}% על {best['short_name']}."
        return " ".join(x for x in (a, b, c, d, e) if x)
    a = [f"{n} picks in {label}, priced from {money(lo)} to {money(hi)}, based on AliExpress listings checked on {date}.",
         f"Here are {n} {label} picks between {money(lo)} and {money(hi)}, taken from AliExpress listings on {date}."][v]
    b = f"The most popular one has {top_o}."
    c = "We chose them by order volume, price and discount, not by personal testing, so read each listing before you buy."
    d = "Prices and coupons change without notice; confirm the final price on AliExpress."
    e = ""
    if cp:
        e = coupon_line(cp, "en", now).replace("🎟 ", "") + "."
    elif best:
        e = f"The biggest listed discount is {real_discount(best)}% on {best['short_name']}."
    return " ".join(x for x in (a, b, c, d, e) if x)


def item_reasons(item: dict, items: list, lang: str) -> list:
    out = []
    if item["id"] == max(items, key=lambda i: i["orders"])["id"]:
        out.append("הכי הרבה הזמנות ברשימה" if lang == "he" else "Most orders in this list")
    if item["id"] == min(items, key=lambda i: i["price"])["id"] and len(items) > 1:
        out.append("המחיר הנמוך ברשימה" if lang == "he" else "Lowest price in this list")
    d = real_discount(item)
    if d and d >= 15:
        out.append(f"הנחה של {d}%" if lang == "he" else f"{d}% below the listed original price")
    if item.get("is_hot"):
        out.append("מסומן כפריט חם באליאקספרס" if lang == "he" else "Flagged as a hot product on AliExpress")
    return out


def item_caption(item: dict, lang: str, now=None) -> str:
    price = ltr(money(item["price"]), lang)
    d = real_discount(item)
    o = orders_text(item["orders"], lang)
    if lang == "he":
        s = f"מחיר ברשימה: {price}"
        if d:
            s += f" (במקום {ltr(money(item['orig_price']), lang)}, הנחה של {d}%)"
        s += f". {o}."
        cl = coupon_line(item, "he", now)
        if cl:
            s += " " + cl.replace("🎟 ", "") + "."
        return s
    s = f"Listed at {price}"
    if d:
        s += f", down from {money(item['orig_price'])} ({d}% off)"
    s += f", with {o}."
    cl = coupon_line(item, "en", now)
    if cl:
        s += " " + cl.replace("🎟 ", "") + "."
    return s


# ── Social posts ───────────────────────────────────────────────────────────────
def pick_url(pick: dict, lang: str, cfg: dict, source: str) -> str:
    base = cfg["site_base_url"].rstrip("/")
    path = f"/he/picks/{pick['slug']}/" if lang == "he" else f"/picks/{pick['slug']}/"
    return f"{base}{path}?utm_source={source}&utm_medium=social&utm_campaign={pick['slug']}"


def hashtags(channel: str, pick: dict, items: list) -> str:
    cap = MAX_HASHTAGS.get(channel, 0)
    if not cap:
        return ""
    tags = ["AliExpress"]
    niche = pick.get("niche") or (items[0].get("niche") if items else None)
    if niche in NICHE_TAGS:
        tags.append(NICHE_TAGS[niche])
    tags += ["OnlineShopping", "Finds", "Deals"]
    return " ".join("#" + t for t in tags[:cap])


def _hook_pick(lang, pick, items, variant):
    theme = pick["theme_key"].split(":")[0]
    n = len(items)
    le, lh = pick["title_en"], pick["title_he"]
    return lh if lang == "he" else le


def _hook_item(item, lang, variant):
    name, price = item["short_name"], ltr(money(item["price"]), lang)
    d = real_discount(item)
    opts = []
    if lang == "he":
        opts = [f"{name} ב-{price}", f"{orders_text(item['orders'], 'he')}: {name}"]
        if d and d >= 10:
            opts.append(f"הנחה של {d}% על {name}")
    else:
        opts = [f"{name} for {price}", f"{orders_text(item['orders'], 'en')}: {name}"]
        if d and d >= 10:
            opts.append(f"{d}% off right now: {name}")
    return opts[variant % len(opts)]


def _list_lines(items, lang):
    return "\n".join(
        rtl_line(f"{i}. {it['short_name']} – {ltr(money(it['price']), lang)} ({orders_text(it['orders'], lang)})", lang)
        for i, it in enumerate(items, 1))


def _first_coupon_line(items, lang, now):
    for it in items:
        cl = coupon_line(it, lang, now)
        if cl:
            return cl
    return ""


def compose(channel: str, kind: str, pick: dict, items: list, cfg: dict, variant: int = 0, now=None) -> dict:
    """Build one post. `items` are the pick's items (spotlight uses the first item)."""
    lang = cfg["channels"][channel]["lang"]
    now = now or utcnow()
    date = date_long(iso(now)[:10], lang)
    link = pick_url(pick, lang, cfg, channel)
    disc = DISCLOSURE_SHORT[lang]
    tags = hashtags(channel, pick, items)
    image = None
    lines: list = []

    if kind == "spotlight":
        it = items[0]
        hook = _hook_item(it, lang, variant)
        price_line = f"💰 {ltr(money(it['price']), lang)}"
        d = real_discount(it)
        if lang == "he":
            if d:
                price_line += f" במקום {ltr(money(it['orig_price']), lang)} (הנחה של {d}%)"
            checked = f"המחיר נבדק ב-{date}"
            more = "עוד פריטים דומים ופירוט:"
        else:
            if d:
                price_line += f" instead of {money(it['orig_price'])} ({d}% off)"
            checked = f"Price checked {date}"
            more = "More like this:"
        cl = coupon_line(it, lang, now)
        item_url = it["tracking_url"]
        body = [hook, "", it["short_name"], price_line, f"{orders_text(it['orders'], lang)} · {checked}"]
        if cl:
            body.append(cl)
        if channel in ("telegram", "facebook_page"):
            body += ["", f"👉 {item_url}", f"{more}", link]
            body += ["", disc]
        elif channel == "instagram":
            body += ["", "Link in bio", "", disc]
        else:                                            # bluesky / mastodon: short form, one link
            body = [hook, f"{ltr(money(it['price']), lang)} · {orders_text(it['orders'], lang)}", item_url,
                    DISCLOSURE_SHORT[lang]]
        if tags:
            body += ["", tags]
        lines = body
        image = it["image_url"]
        main_link = item_url
    else:
        hook = _hook_pick(lang, pick, items, variant)
        items_list = _list_lines(items, lang)
        cl = _first_coupon_line(items, lang, now)
        if channel == "telegram":
            lines = [hook, "", items_list]
            if cl:
                lines += ["", cl]
            more = "כל הפריטים, מחירים וכפתורי רכישה:" if lang == "he" else "All items, prices and buy buttons:"
            lines += ["", more, link, "", disc]
        elif channel == "facebook_page":
            short = "\n".join(rtl_line(f"{it['short_name']} · {money(it['price'])}", lang) for it in items[:3])
            top = items[0]                               # tracking links are very long: show one, the page has the rest
            lines = [hook, "", short]
            if cl:
                lines.append(cl)
            lines += ["", f"Top find: {top['short_name']}", top["tracking_url"], "",
                      f"All items and buy buttons: {link}", f"Prices checked {date} and may change.", "", disc]
            if tags:
                lines += ["", tags]
        elif channel == "instagram":
            short = "\n".join(f"{it['short_name']} · {money(it['price'])}" for it in items[:4])
            lines = [hook, "", short, "", f"Prices as of {date}."]
            if cl:
                lines.append(cl)
            lines += [f'Link in bio → latest pick: "{pick["title_en"]}"', "", disc, "", tags]
        elif channel in ("bluesky", "mastodon"):
            top = max(items, key=lambda i: i["orders"])
            lines = [hook, f"{top['short_name']} · {money(top['price'])} ({orders_text(top['orders'], lang)})",
                     link, DISCLOSURE_SHORT[lang] + (f" {tags}" if tags else "")]
        elif channel == "facebook_group":
            top = max(items, key=lambda i: i["orders"])
            q = f"מישהו מחפש {taxonomy.niche_label(pick.get('niche'), 'he') if pick.get('niche') else 'דברים שימושיים'}?"
            lines = [q, "", rtl_line(f"{top['short_name']} – {ltr(money(top['price']), lang)} כרגע ({orders_text(top['orders'], lang)}).", lang),
                     "אם מישהו כבר הזמין דבר כזה, אשמח לשמוע איך זה יצא 🙂", f"הקישור לפירוט: {link}", "", disc]
        image = pick.get("og_url")
        main_link = link

    text = "\n".join(rtl_line(l, lang) for l in lines).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return {"text": text, "image_url": image, "link": main_link, "lang": lang, "hook": hook}


# ── Quality gate ───────────────────────────────────────────────────────────────
def gate(text: str, channel: str, kind: str, items: list, cfg: dict, lang: str, now=None) -> list:
    """Return a list of failures; an empty list means the post may be sent."""
    now = now or utcnow()
    fails = []
    short_ok = channel in ("bluesky", "mastodon")
    if DISCLOSURE[lang] not in text and DISCLOSURE_SHORT[lang] not in text:
        fails.append("missing disclosure")
    urls = URL.findall(text)
    link_in_caption = not (kind == "pick" and channel == "instagram")
    if link_in_caption and not urls and not (kind == "spotlight" and channel == "instagram"):
        fails.append("missing link")
    site_host = urlparse(cfg["site_base_url"]).netloc
    for u in urls:
        host = urlparse(u).netloc
        if host != site_host and not host.endswith("aliexpress.com"):
            fails.append(f"unexpected link host: {host}")
    limit = LIMITS.get(channel, 4096)
    if kind == "spotlight" and channel == "telegram":
        limit = LIMITS["telegram_photo"]
    measured = len(URL.sub("x" * 23, text)) if channel in ("bluesky", "mastodon") else len(text)
    if measured > limit:
        fails.append(f"too long ({measured}>{limit})")
    if BANNED.search(text):
        fails.append("banned phrase: " + BANNED.search(text).group(0))
    if len(EMOJI.findall(text)) > 3:
        fails.append("more than 3 emoji")
    if text.count("#") > MAX_HASHTAGS.get(channel, 0):
        fails.append("too many hashtags")
    for it in items:
        if len(it["short_name"]) > 60:
            fails.append("product name too long")
        letters = [c for c in it["short_name"] if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
            fails.append("product name is ALL CAPS")
        if it["coupon_code"] and it["coupon_code"] in text and not valid_coupon(it, now):
            fails.append("expired coupon in text")
        if it.get("tier") == "reject" or it.get("excluded"):
            fails.append("contains an excluded item")
        if kind == "spotlight":
            break
    if lang == "he":
        for line in text.split("\n"):
            s = line.strip()
            if not s or s.startswith("http"):
                continue
            c = s[0]
            if not ("\u0590" <= c <= "\u05ff" or c == RLM or EMOJI.match(c) or c == "#"):
                fails.append(f"RTL: line starts with Latin: {s[:20]}")
                break
    return fails
