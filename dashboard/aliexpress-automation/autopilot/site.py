"""Static site generator. Renders pick pages (EN + HE), category pages, archives, a searchable catalog page,
RSS and sitemap from the autopilot database. Pure function of the database: safe to re-run at any time.

It only ever writes to these paths under the output root: picks/ he/ c/ all/ img/ feed.xml sitemap.xml robots.txt,
plus the marked block in index.html. It never touches anything else (the dashboard code lives in the same repo).
"""

import json
import re
import shutil
import statistics
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import DictLoader, Environment, select_autoescape

from . import copywriter as W
from . import picker, store, taxonomy
from . import settings as S
from .util import date_long, iso, money, orders_text, parse_iso, utcnow

OWNED = ["picks", "he", "c", "all", "feed.xml", "sitemap.xml", "robots.txt"]   # + img/ (cache, never wiped)
MARK_START, MARK_END = "<!-- AUTOPILOT:LATEST:START -->", "<!-- AUTOPILOT:LATEST:END -->"
REL = "sponsored nofollow noopener"

CSS = """
:root{--ink:#1d2927;--muted:#64716e;--paper:#f6f3ed;--surface:#fffefa;--line:#dedbd3;--accent:#bd3d2c;--accent-dark:#8f2b20}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Arial,sans-serif}
a{color:var(--accent-dark)}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #e6a18f;outline-offset:2px}
.wrap{width:min(1100px,100% - 32px);margin-inline:auto}
header.top{background:var(--surface);border-bottom:1px solid var(--line)}
header.top .wrap{display:flex;flex-wrap:wrap;align-items:center;gap:12px 24px;padding:12px 0}
.brand{display:flex;align-items:center;gap:10px;color:var(--ink);text-decoration:none;font:600 1.25rem Georgia,serif}
.brand img{width:44px;height:44px;object-fit:contain}
nav.main{display:flex;flex-wrap:wrap;gap:6px 18px;margin-inline-start:auto;font-size:.95rem}
nav.main a{color:var(--ink);text-decoration:none;padding:4px 0}nav.main a:hover{text-decoration:underline}
.crumbs{font-size:.85rem;color:var(--muted);margin:18px 0 0}.crumbs a{color:var(--muted)}
h1{font:500 clamp(1.7rem,4vw,2.4rem)/1.2 Georgia,serif;letter-spacing:-.02em;margin:10px 0 8px}
h2{font-size:1.1rem;margin:0 0 6px;line-height:1.35}
.disclosure{margin:0 0 14px;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--surface);font-size:.9rem}
.meta{color:var(--muted);font-size:.88rem;margin:0 0 10px}.intro{max-width:760px}
ol.items{list-style:none;margin:22px 0;padding:0;display:grid;gap:16px}
.item{display:grid;grid-template-columns:150px 1fr;gap:16px;padding:14px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.item img{width:150px;height:150px;object-fit:cover;border-radius:8px;background:#ece9e2}
.item p{margin:4px 0}.price{font-weight:750;font-size:1.15rem;color:var(--accent-dark)}
.reasons{margin:6px 0;padding-inline-start:18px;color:var(--muted);font-size:.9rem}
.buy{display:inline-block;margin-top:8px;background:var(--accent);color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:700}
.buy:hover{background:var(--accent-dark)}.code{color:var(--muted);font-size:.8rem;margin-inline-start:10px}
.sr{position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
section.block{margin:28px 0}.chips{display:flex;flex-wrap:wrap;gap:8px;padding:0;list-style:none}
.chips a{display:inline-block;padding:7px 13px;border:1px solid #b9c0bc;border-radius:999px;text-decoration:none;color:var(--ink)}
.share a{margin-inline-end:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px;padding:0;list-style:none}
.card{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:12px;background:var(--surface);overflow:hidden;color:inherit;text-decoration:none}
.card img{width:100%;aspect-ratio:1;object-fit:cover;background:#ece9e2}.card .b{padding:10px 12px;display:flex;flex-direction:column;gap:4px;flex:1}
.card .t{font-size:.9rem;line-height:1.35}.card .c{font-size:.78rem;color:var(--muted)}
footer.bottom{border-top:1px solid var(--line);margin-top:40px;padding:18px 0 30px;color:var(--muted);font-size:.85rem}
.search{display:grid;grid-template-columns:1fr 220px;gap:10px;margin:14px 0}
.search input,.search select{min-height:44px;border:1px solid #b9c0bc;border-radius:8px;padding:8px 12px;font:inherit;background:#fff}
@media(max-width:560px){.item{grid-template-columns:96px 1fr}.item img{width:96px;height:96px}.search{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
"""

T = {
"base.html": """<!doctype html>
<html lang="{{ lang }}"{% if lang == 'he' %} dir="rtl"{% endif %}>
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }}</title>
<meta name="description" content="{{ description }}">
{% if noindex %}<meta name="robots" content="noindex,follow">{% endif %}
<link rel="canonical" href="{{ canonical }}">
{% for hl, href in alternates %}<link rel="alternate" hreflang="{{ hl }}" href="{{ href }}">
{% endfor %}<link rel="alternate" type="application/rss+xml" title="{{ brand }}" href="{{ base }}/feed.xml">
<meta property="og:type" content="{{ og_type }}"><meta property="og:title" content="{{ title }}">
<meta property="og:description" content="{{ description }}"><meta property="og:url" content="{{ canonical }}">
<meta property="og:site_name" content="{{ brand }}"><meta property="og:locale" content="{{ 'he_IL' if lang == 'he' else 'en_US' }}">
{% if og_image %}<meta property="og:image" content="{{ og_image }}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{{ og_image }}">{% endif %}
<meta name="twitter:title" content="{{ title }}"><meta name="twitter:description" content="{{ description }}">
<meta name="referrer" content="no-referrer-when-downgrade"><meta name="theme-color" content="#f6f3ed">
<link rel="icon" href="{{ base }}/logo.png">
<style>{{ css|safe }}</style>
{% if jsonld %}<script type="application/ld+json">{{ jsonld|safe }}</script>{% endif %}
</head>
<body>
<header class="top"><div class="wrap">
<a class="brand" href="{{ base }}{{ '/he/picks/' if lang == 'he' else '/picks/' }}"><img src="{{ base }}/logo.png" alt="" width="44" height="44">{{ brand }}</a>
<nav class="main" aria-label="{{ ui.nav }}">
<a href="{{ base }}{{ '/he/picks/' if lang == 'he' else '/picks/' }}">{{ ui.picks }}</a>
<a href="{{ base }}{{ '/he/c/' if lang == 'he' else '/c/' }}">{{ ui.cats }}</a>
<a href="{{ base }}/all/">{{ ui.all }}</a>
{% for name, url in channels %}<a href="{{ url }}" rel="noopener">{{ name }}</a>{% endfor %}
<a href="{{ lang_switch }}" hreflang="{{ 'en' if lang == 'he' else 'he' }}">{{ 'English' if lang == 'he' else 'עברית' }}</a>
</nav></div></header>
<main class="wrap">{% block body %}{% endblock %}</main>
<footer class="bottom"><div class="wrap"><p>{{ disclosure }}</p><p>{{ ui.footer }}</p></div></footer>
</body></html>""",

"pick.html": """{% extends 'base.html' %}{% block body %}
<p class="crumbs"><a href="{{ base }}{{ '/he/picks/' if lang == 'he' else '/picks/' }}">{{ ui.picks }}</a> › {{ pick_title }}</p>
<h1>{{ pick_title }}</h1>
<p class="disclosure">{{ disclosure }}</p>
<p class="meta">{{ ui.updated }} <time datetime="{{ day }}">{{ date_text }}</time> · {{ ui.checked }} {{ date_text }}</p>
<p class="intro">{{ intro_text }}</p>
<ol class="items">
{% for it in items %}<li class="item" id="item-{{ it.id }}">
<img src="{{ it.img }}" alt="{{ it.alt }}" width="150" height="150"{% if loop.first %} fetchpriority="high"{% else %} loading="lazy"{% endif %}>
<div><h2><bdi>{{ it.short_name }}</bdi></h2>
<p class="price"><bdi dir="ltr">{{ it.price_text }}</bdi></p>
<p>{{ it.caption }}</p>
{% if it.reasons %}<ul class="reasons">{% for r in it.reasons %}<li>{{ r }}</li>{% endfor %}</ul>{% endif %}
<a class="buy" href="{{ it.tracking_url }}" rel="{{ rel }}" target="_blank">{{ ui.view }}<span class="sr"> {{ it.short_name }}</span></a>
<span class="code">{{ ui.code }} {{ it.id[-6:] }}</span></div></li>
{% endfor %}</ol>
<section class="block"><h2>{{ ui.how_title }}</h2><p>{{ ui.how_body }}</p></section>
<section class="block share"><h2>{{ ui.share }}</h2>
<a href="https://t.me/share/url?url={{ canonical|urlencode }}&text={{ pick_title|urlencode }}" rel="noopener" target="_blank">Telegram</a>
<a href="https://wa.me/?text={{ (pick_title ~ ' ' ~ canonical)|urlencode }}" rel="noopener" target="_blank">WhatsApp</a>
<a href="https://www.facebook.com/sharer/sharer.php?u={{ canonical|urlencode }}" rel="noopener" target="_blank">Facebook</a></section>
{% if related %}<section class="block"><h2>{{ ui.related }}</h2><ul class="chips">{% for r in related %}<li><a href="{{ r.url }}">{{ r.title }}</a></li>{% endfor %}</ul></section>{% endif %}
{% if cat_links %}<section class="block"><h2>{{ ui.cats }}</h2><ul class="chips">{% for c in cat_links %}<li><a href="{{ c.url }}">{{ c.label }}</a></li>{% endfor %}</ul></section>{% endif %}
{% endblock %}""",

"archive.html": """{% extends 'base.html' %}{% block body %}
<h1>{{ heading }}</h1><p class="disclosure">{{ disclosure }}</p><p class="intro">{{ intro_text }}</p>
<ul class="grid">{% for p in picks %}<li><a class="card" href="{{ p.url }}"><img src="{{ p.img }}" alt="" width="210" height="210" loading="lazy"><span class="b"><span class="t">{{ p.title }}</span><span class="c">{{ p.date_text }}</span></span></a></li>{% endfor %}</ul>
{% endblock %}""",

"category.html": """{% extends 'base.html' %}{% block body %}
<p class="crumbs"><a href="{{ base }}{{ '/he/c/' if lang == 'he' else '/c/' }}">{{ ui.cats }}</a> › {{ heading }}</p>
<h1>{{ heading }}</h1><p class="disclosure">{{ disclosure }}</p><p class="meta">{{ ui.checked }} {{ date_text }}</p>
<p class="intro">{{ intro_text }}</p>
<ul class="grid">{% for it in items %}<li><a class="card" href="{{ it.tracking_url }}" rel="{{ rel }}" target="_blank">
<img src="{{ it.image_url }}" alt="{{ it.alt }}" width="210" height="210"{% if loop.index > 4 %} loading="lazy"{% endif %}>
<span class="b"><span class="t"><bdi>{{ it.short_name }}</bdi></span><span class="price"><bdi dir="ltr">{{ it.price_text }}</bdi></span><span class="c">{{ it.orders_t }}</span></span></a></li>{% endfor %}</ul>
{% endblock %}""",

"catindex.html": """{% extends 'base.html' %}{% block body %}
<h1>{{ heading }}</h1><p class="intro">{{ intro_text }}</p>
<ul class="chips">{% for c in cats %}<li><a href="{{ c.url }}">{{ c.label }} ({{ c.n }})</a></li>{% endfor %}</ul>
{% endblock %}""",

"all.html": """{% extends 'base.html' %}{% block body %}
<h1>{{ heading }}</h1><p class="disclosure">{{ disclosure }}</p>
<div class="search"><input id="q" type="search" placeholder="{{ ui.search }}" aria-label="{{ ui.search }}" autocomplete="off">
<select id="cat" aria-label="{{ ui.cats }}"><option value="">{{ ui.all_cats }}</option>{% for c in cats %}<option value="{{ c.slug }}">{{ c.label }}</option>{% endfor %}</select></div>
<p class="meta" id="count" aria-live="polite">{{ items|length }}</p>
<ul class="grid" id="g">{% for it in items %}<li data-c="{{ it.cat_slug }}" data-t="{{ it.search }}"><a class="card" href="{{ it.tracking_url }}" rel="{{ rel }}" target="_blank">
<img src="{{ it.image_url }}" alt="{{ it.alt }}" width="210" height="210"{% if loop.index > 4 %} loading="lazy"{% endif %}>
<span class="b"><span class="t"><bdi>{{ it.short_name }}</bdi></span><span class="price"><bdi dir="ltr">{{ it.price_text }}</bdi></span><span class="c">{{ it.code }}</span></span></a></li>{% endfor %}</ul>
<script>(function(){var q=document.getElementById('q'),c=document.getElementById('cat'),g=document.getElementById('g').children,n=document.getElementById('count'),t;
function f(){var s=q.value.toLowerCase().trim(),k=c.value,v=0;for(var i=0;i<g.length;i++){var ok=(!k||g[i].dataset.c===k)&&(!s||g[i].dataset.t.indexOf(s)>-1);g[i].hidden=!ok;if(ok)v++}n.textContent=v}
function d(){clearTimeout(t);t=setTimeout(f,150)}q.addEventListener('input',d);c.addEventListener('change',f)})();</script>
{% endblock %}""",
}

UI = {
    "en": {"nav": "Main", "picks": "Picks", "cats": "Categories", "all": "All items", "updated": "Updated",
           "checked": "Prices checked", "view": "View on AliExpress", "code": "Code", "share": "Share this pick",
           "related": "More picks", "all_cats": "All categories", "search": "Search by product name or code",
           "how_title": "How we choose",
           "how_body": "Items come from AliExpress's affiliate product feed. We rank them by number of orders, price and discount, "
                       "skip items we cannot verify, and never claim to have tested a product. Prices and coupons are read "
                       "from the feed on the date shown and can change, so confirm the final price on AliExpress.",
           "footer": "Prices are approximate and can change. Confirm the final price and details on AliExpress."},
    "he": {"nav": "ראשי", "picks": "בחירות", "cats": "קטגוריות", "all": "כל הפריטים", "updated": "עודכן",
           "checked": "המחירים נבדקו ב-", "view": "לצפייה באליאקספרס", "code": "קוד", "share": "שתפו את הבחירה",
           "related": "עוד בחירות", "all_cats": "כל הקטגוריות", "search": "חיפוש לפי שם מוצר או קוד",
           "how_title": "איך אנחנו בוחרים",
           "how_body": "הפריטים מגיעים מפיד המוצרים של תוכנית השותפים של אליאקספרס. אנחנו מדרגים לפי כמות הזמנות, מחיר והנחה, "
                       "מדלגים על פריטים שאי אפשר לאמת, ולא טוענים שבדקנו מוצר. המחירים והקופונים נלקחים מהפיד בתאריך המצוין "
                       "ועשויים להשתנות, ולכן כדאי לוודא את המחיר הסופי באליאקספרס.",
           "footer": "המחירים משוערים ועשויים להשתנות. יש לוודא את המחיר הסופי והפרטים באליאקספרס."},
}


def _env():
    return Environment(loader=DictLoader(T), autoescape=select_autoescape(["html"]))


def _clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0].rstrip(",.;:· ") + "…"


# ── images ─────────────────────────────────────────────────────────────────────
def _fetch_thumb(item_id: str, url: str):
    """Download + shrink an item image into the cache. Returns cache path or None."""
    import requests
    from PIL import Image
    S.IMG_CACHE.mkdir(parents=True, exist_ok=True)
    dest = S.IMG_CACHE / f"{item_id}.jpg"
    if dest.exists():
        return dest
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        im = Image.open(BytesIO(r.content)).convert("RGB")
        im.thumbnail((480, 480))
        im.save(dest, "JPEG", quality=80, optimize=True)
        return dest
    except Exception as e:
        store.log("warn", f"image download failed for {item_id}: {e}")
        return None


def _og_image(slug: str, item_ids: list, out_root: Path) -> bool:
    from PIL import Image
    tiles = []
    for iid in item_ids[:4]:
        p = S.IMG_CACHE / f"{iid}.jpg"
        if p.exists():
            tiles.append(Image.open(p).convert("RGB"))
    if not tiles:
        return False
    canvas = Image.new("RGB", (1200, 630), (246, 243, 237))
    size, gap = 270, 24
    total = len(tiles) * size + (len(tiles) - 1) * gap
    x = (1200 - total) // 2
    for t in tiles:
        t = t.resize((size, size))
        canvas.paste(t, (x, (630 - size) // 2))
        x += size + gap
    logo = out_root / "logo.png"
    if logo.exists():
        try:
            lg = Image.open(logo).convert("RGBA")
            lg.thumbnail((90, 90))
            canvas.paste(lg, (40, 36), lg)
        except Exception:
            pass
    d = out_root / "picks" / slug
    d.mkdir(parents=True, exist_ok=True)
    canvas.save(d / "og.jpg", "JPEG", quality=82, optimize=True)
    return True


# ── data prep ──────────────────────────────────────────────────────────────────
def _prep(it: dict, lang: str, base: str, now, hosted: dict):
    cat_info = taxonomy.category_info(it["category"])
    cat_label = cat_info[2] if lang == "he" else cat_info[1]
    d = dict(it)
    d["price_text"] = money(it["price"])
    d["alt"] = f"{it['short_name']}, {cat_label}"
    d["caption"] = W.item_caption(it, lang, now)
    d["reasons"] = []
    d["img"] = hosted.get(it["id"]) or it["image_url"]
    d["orders_t"] = orders_text(it["orders"], lang)
    d["code"] = it["id"][-6:]
    d["search"] = (it["title"] + " " + it["id"][-6:] + " " + it["id"]).lower()
    return d


def _ctx(cfg, base, lang):
    ch = []
    for name, key in (("Telegram", "telegram_url"), ("Instagram", "instagram_url"), ("Facebook", "facebook_url")):
        if cfg.get(key):
            ch.append((name, cfg[key]))
    return {"base": base, "lang": lang, "brand": cfg["brand"], "ui": UI[lang], "css": CSS, "channels": ch,
            "disclosure": W.DISCLOSURE[lang], "rel": REL}


def _write(path: Path, html: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")


def render(out_root: Path, base: str, now=None, *, live: bool = False) -> dict:
    """Render the whole generated site into out_root. Returns counts and the list of URLs."""
    cfg = S.load()
    now = now or utcnow()
    env = _env()
    out_root = Path(out_root)
    for name in OWNED:                                   # wipe only generated paths
        p = out_root / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    (out_root / "img").mkdir(parents=True, exist_ok=True)
    if not (out_root / "logo.png").exists() and (S.REPO / "logo.png").exists():
        shutil.copy(S.REPO / "logo.png", out_root / "logo.png")

    picks = store.rows("SELECT * FROM picks WHERE status='published' ORDER BY day DESC, id DESC")
    urls = []                                            # (loc, lastmod, [(hreflang, href)])
    hosted_map = {}
    counts = {"picks": 0, "categories": 0}

    # item images for published picks (local thumbs; falls back to hotlink)
    for p in picks:
        for it in picker.load_items(json.loads(p["item_ids"])):
            if it["id"] in hosted_map:
                continue
            cached = _fetch_thumb(it["id"], it["image_url"]) if it["image_url"] else None
            if cached:
                shutil.copy(cached, out_root / "img" / f"{it['id']}.jpg")
                hosted_map[it["id"]] = f"{base}/img/{it['id']}.jpg"
    store.kv_set("hosted_images", {k: v.replace(base, "{base}") for k, v in hosted_map.items()})

    cat_counts = {}
    for it in store.rows("SELECT cat_slug, category FROM items WHERE tier IN ('feature','catalog') AND excluded=0"):
        cat_counts[it["cat_slug"]] = cat_counts.get(it["cat_slug"], 0) + 1

    # ── pick pages ──
    for idx, p in enumerate(picks):
        items = picker.load_items(json.loads(p["item_ids"]))
        if not items:
            continue
        has_og = _og_image(p["slug"], [i["id"] for i in items], out_root)
        og = f"{base}/picks/{p['slug']}/og.jpg" if has_og else None
        for lang in ("en", "he"):
            pre = "/he" if lang == "he" else ""
            url = f"{base}{pre}/picks/{p['slug']}/"
            alt_en, alt_he = f"{base}/picks/{p['slug']}/", f"{base}/he/picks/{p['slug']}/"
            title = p["title_he"] if lang == "he" else p["title_en"]
            preps = [_prep(i, lang, base, now, hosted_map) for i in items]
            for d in preps:
                d["reasons"] = W.item_reasons(d, items, lang)
            lo, hi = min(i["price"] for i in items), max(i["price"] for i in items)
            top = max(items, key=lambda i: i["orders"])
            date_text = date_long(p["day"], lang)
            if lang == "he":
                desc = f"{len(items)} פריטים במחירים מ-{money(lo)} עד {money(hi)}. לפריט המוביל {orders_text(top['orders'], 'he')}. המחירים נבדקו ב-{date_text}."
            else:
                desc = f"{len(items)} picks from {money(lo)} to {money(hi)}. Top item: {orders_text(top['orders'], 'en')}. Checked {date_text}."
            cl = next((W.coupon_line(i, lang, now) for i in items if W.valid_coupon(i, now)), "")
            if cl:
                desc = _clip(desc + " " + cl.replace("🎟 ", ""), 158)
            page_title = _clip(f"{title} | {cfg['brand']}", 62)
            related = [{"url": f"{base}{pre}/picks/{r['slug']}/", "title": r["title_he"] if lang == "he" else r["title_en"]}
                       for r in picks if r["slug"] != p["slug"]][:4]
            cat_links = []
            for slug, n in sorted(cat_counts.items(), key=lambda kv: -kv[1])[:8]:
                if n >= 24:
                    info = next((v for v in taxonomy.CATEGORIES.values() if v[0] == slug), None)
                    if info:
                        cat_links.append({"url": f"{base}{pre}/c/{slug}/", "label": info[2] if lang == "he" else info[1]})
            published = (p["published_at"] or iso(now))[:10]
            ld = {"@context": "https://schema.org", "@graph": [
                {"@type": "Article", "headline": title, "datePublished": published, "dateModified": published,
                 "inLanguage": lang, "mainEntityOfPage": url,
                 "image": [og] if og else [], "author": {"@type": "Organization", "name": cfg["brand"]},
                 "publisher": {"@type": "Organization", "name": cfg["brand"], "logo": {"@type": "ImageObject", "url": f"{base}/logo.png"}}},
                {"@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": UI[lang]["picks"], "item": f"{base}{pre}/picks/"},
                    {"@type": "ListItem", "position": 2, "name": title, "item": url}]},
                {"@type": "ItemList", "itemListElement": [
                    {"@type": "ListItem", "position": n, "name": d["short_name"], "url": f"{url}#item-{d['id']}"}
                    for n, d in enumerate(preps, 1)]}]}
            html = env.get_template("pick.html").render(
                **_ctx(cfg, base, lang), title=page_title, description=desc, canonical=url, noindex=False,
                alternates=[("en", alt_en), ("he", alt_he), ("x-default", alt_en)], og_type="article", og_image=og,
                jsonld=json.dumps(ld, ensure_ascii=False), lang_switch=alt_en if lang == "he" else alt_he,
                pick_title=title, day=p["day"], date_text=date_text,
                intro_text=p["intro_he"] if lang == "he" else p["intro_en"], items=preps, related=related,
                cat_links=cat_links, canonical_url=url)
            _write(out_root / (f"he/picks/{p['slug']}" if lang == "he" else f"picks/{p['slug']}") / "index.html", html)
            urls.append((url, published, [("en", alt_en), ("he", alt_he), ("x-default", alt_en)]))
        counts["picks"] += 1

    # ── archives + latest redirect ──
    for lang in ("en", "he"):
        pre = "/he" if lang == "he" else ""
        cards = []
        for p in picks[:60]:
            its = picker.load_items(json.loads(p["item_ids"]))
            cards.append({"url": f"{base}{pre}/picks/{p['slug']}/", "title": p["title_he"] if lang == "he" else p["title_en"],
                          "date_text": date_long(p["day"], lang),
                          "img": hosted_map.get(its[0]["id"]) or its[0]["image_url"] if its else ""})
        heading = "כל הבחירות" if lang == "he" else "All picks"
        intro_t = ("בחירות מסודרות של פריטים מאליאקספרס, מדורגות לפי כמות הזמנות, מחיר והנחה." if lang == "he" else
                   "Curated groups of AliExpress finds, ranked by number of orders, price and discount.")
        alt_en, alt_he = f"{base}/picks/", f"{base}/he/picks/"
        html = env.get_template("archive.html").render(
            **_ctx(cfg, base, lang), title=_clip(f"{heading} | {cfg['brand']}", 62), description=intro_t,
            canonical=alt_he if lang == "he" else alt_en, noindex=False,
            alternates=[("en", alt_en), ("he", alt_he), ("x-default", alt_en)], og_type="website", og_image=None,
            jsonld=None, lang_switch=alt_en if lang == "he" else alt_he, heading=heading, intro_text=intro_t, picks=cards)
        _write(out_root / ("he/picks" if lang == "he" else "picks") / "index.html", html)
        urls.append((alt_he if lang == "he" else alt_en, (picks[0]["day"] if picks else iso(now)[:10]),
                     [("en", alt_en), ("he", alt_he), ("x-default", alt_en)]))
    if picks:
        latest = f"{base}/picks/{picks[0]['slug']}/"
        _write(out_root / "picks" / "latest" / "index.html",
               f'<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><link rel="canonical" href="{latest}">'
               f'<meta http-equiv="refresh" content="0;url={latest}"><title>Latest pick</title><a href="{latest}">Latest pick</a>')

    # ── category pages + catalog ──
    all_rows = store.rows("SELECT * FROM items WHERE tier IN ('feature','catalog') AND excluded=0 AND image_url!='' "
                          "ORDER BY score DESC")
    for r in all_rows:
        r["flags"] = json.loads(r["flags"] or "[]")
    by_cat = {}
    for r in all_rows:
        by_cat.setdefault(r["cat_slug"], []).append(r)
    cat_index = {"en": [], "he": []}
    for slug, rows in by_cat.items():
        info = next((v for v in taxonomy.CATEGORIES.values() if v[0] == slug), None)
        if not info or len(rows) < 24:
            continue
        top_items = rows[:36]
        prices = sorted(i["price"] for i in rows)
        med = statistics.median(prices)
        tot_orders = sum(i["orders"] for i in rows)
        nco = sum(1 for i in rows if W.valid_coupon(i, now))
        feed_day = max((i["last_seen"] or "")[:10] for i in rows)
        for lang in ("en", "he"):
            pre = "/he" if lang == "he" else ""
            label = info[2] if lang == "he" else info[1]
            heading = f"{label} - {'פריטים מובילים' if lang == 'he' else 'top-ordered AliExpress finds'}"
            date_text = date_long(feed_day, lang)
            if lang == "he":
                intro_t = (f"{len(rows)} פריטים בקטגוריית {label} באליאקספרס, במחירים שבין {money(prices[0])} ל-{money(prices[-1])} "
                           f"(חציון {money(med)}). יחד יש להם יותר מ-{tot_orders // 1000} אלף הזמנות, ולפריט המוביל {orders_text(top_items[0]['orders'], 'he')}. "
                           f"{nco} מהם עם קופון בתוקף. הרשימה מבוססת על פיד המוצרים שיובא ב-{date_text} ומדורגת מחדש בכל עדכון לפי כמות הזמנות, מחיר והנחה. "
                           "אנחנו לא בודקים מוצרים בעצמנו, ולכן כדאי לקרוא את עמוד המוצר, זמני המשלוח ופרטי המוכר באליאקספרס לפני הרכישה.")
            else:
                intro_t = (f"{len(rows)} {label} listings on AliExpress, priced from {money(prices[0])} to {money(prices[-1])} "
                           f"(median {money(med)}). Together they have over {tot_orders // 1000}K orders, and the top item has {orders_text(top_items[0]['orders'], 'en')}. "
                           f"{nco} currently have a valid coupon. The list comes from the product feed imported on {date_text} and is re-ranked on every update "
                           "by order volume, price and discount. We do not test products ourselves, so read each listing, the shipping times and the seller "
                           "information on AliExpress before you buy.")
            preps = [_prep(i, lang, base, now, {}) for i in top_items]
            url = f"{base}{pre}/c/{slug}/"
            alt_en, alt_he = f"{base}/c/{slug}/", f"{base}/he/c/{slug}/"
            html = env.get_template("category.html").render(
                **_ctx(cfg, base, lang), title=_clip(f"{heading} | {cfg['brand']}", 62),
                description=_clip(intro_t, 158), canonical=url, noindex=False,
                alternates=[("en", alt_en), ("he", alt_he), ("x-default", alt_en)], og_type="website", og_image=None,
                jsonld=None, lang_switch=alt_en if lang == "he" else alt_he, heading=heading, intro_text=intro_t,
                items=preps, date_text=date_text)
            _write(out_root / (f"he/c/{slug}" if lang == "he" else f"c/{slug}") / "index.html", html)
            cat_index[lang].append({"url": url, "label": label, "n": len(rows)})
            if lang == "en":
                urls.append((url, feed_day, [("en", alt_en), ("he", alt_he), ("x-default", alt_en)]))
                urls.append((alt_he, feed_day, [("en", alt_en), ("he", alt_he), ("x-default", alt_en)]))
        counts["categories"] += 1
    for lang in ("en", "he"):
        pre = "/he" if lang == "he" else ""
        heading = "קטגוריות" if lang == "he" else "Categories"
        intro_t = ("כל הקטגוריות עם לפחות 24 פריטים מדורגים." if lang == "he" else "Every category with at least 24 ranked items.")
        url = f"{base}{pre}/c/"
        alt_en, alt_he = f"{base}/c/", f"{base}/he/c/"
        html = env.get_template("catindex.html").render(
            **_ctx(cfg, base, lang), title=_clip(f"{heading} | {cfg['brand']}", 62), description=intro_t, canonical=url,
            noindex=False, alternates=[("en", alt_en), ("he", alt_he), ("x-default", alt_en)], og_type="website",
            og_image=None, jsonld=None, lang_switch=alt_en if lang == "he" else alt_he, heading=heading,
            intro_text=intro_t, cats=sorted(cat_index[lang], key=lambda c: -c["n"]))
        _write(out_root / ("he/c" if lang == "he" else "c") / "index.html", html)

    cap = 1500
    cat_opts = [{"slug": s, "label": next((v[1] for v in taxonomy.CATEGORIES.values() if v[0] == s), s)}
                for s in by_cat]
    cat_opts.sort(key=lambda c: c["label"])
    catalog = []
    for r in all_rows[:cap]:
        d = _prep(r, "en", base, now, {})
        catalog.append(d)
    html = env.get_template("all.html").render(
        **_ctx(cfg, base, "en"), title=f"All items | {cfg['brand']}", description="Searchable list of vetted AliExpress items.",
        canonical=f"{base}/all/", noindex=True, alternates=[], og_type="website", og_image=None, jsonld=None,
        lang_switch=f"{base}/he/picks/", heading="All items", items=catalog, cats=cat_opts)
    _write(out_root / "all" / "index.html", html)

    # ── RSS, sitemap, robots ──
    def rss(lang):
        pre = "/he" if lang == "he" else ""
        out = ['<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>',
               f"<title>{_x(cfg['brand'])}</title><link>{base}{pre}/picks/</link>",
               f"<description>{_x('Curated AliExpress finds' if lang == 'en' else 'בחירות מאליאקספרס')}</description>",
               f"<language>{lang}</language>"]
        for p in picks[:30]:
            link = f"{base}{pre}/picks/{p['slug']}/"
            title = p["title_he"] if lang == "he" else p["title_en"]
            desc = (p["intro_he"] if lang == "he" else p["intro_en"]) + " " + W.DISCLOSURE[lang]
            pub = parse_iso(p["published_at"] or iso(now)).strftime("%a, %d %b %Y %H:%M:%S +0000")
            out.append(f"<item><title>{_x(title)}</title><link>{link}</link><guid isPermaLink=\"true\">{link}</guid>"
                       f"<pubDate>{pub}</pubDate><description>{_x(desc)}</description></item>")
        out.append("</channel></rss>")
        return "".join(out)
    _write(out_root / "feed.xml", rss("en"))
    _write(out_root / "he" / "feed.xml", rss("he"))

    sm = ['<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
          'xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    seen = set()
    for loc, lastmod, alts in urls:
        if loc in seen:
            continue
        seen.add(loc)
        sm.append(f"<url><loc>{_x(loc)}</loc><lastmod>{lastmod}</lastmod>")
        for hl, href in alts:
            sm.append(f'<xhtml:link rel="alternate" hreflang="{hl}" href="{_x(href)}"/>')
        sm.append("</url>")
    sm.append("</urlset>")
    _write(out_root / "sitemap.xml", "".join(sm))
    _write(out_root / "robots.txt", f"User-agent: *\nAllow: /\nDisallow: /all/\nSitemap: {base}/sitemap.xml\n")

    _inject_home(out_root, picks[:3], base, hosted_map)
    return {"picks": counts["picks"], "categories": counts["categories"], "urls": len(seen),
            "catalog_items": len(catalog), "root": str(out_root)}


def _x(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _inject_home(out_root: Path, latest: list, base: str, hosted: dict) -> None:
    """Fill the marked block in the existing shop page with the latest picks. No-op if the markers are absent."""
    idx = out_root / "index.html"
    src = S.REPO / "index.html"
    if src.exists() and out_root != S.REPO:
        shutil.copy(src, idx)
    if not idx.exists():
        return
    html = idx.read_text(encoding="utf-8")
    if MARK_START not in html or MARK_END not in html:
        return
    if latest:
        cards = "".join(
            f'<li><a href="{base}/picks/{_x(p["slug"])}/" style="display:block;padding:12px 14px;border:1px solid #dedbd3;'
            f'border-radius:10px;background:#fffefa;color:#1d2927;text-decoration:none"><strong>{_x(p["title_en"])}</strong>'
            f'<br><span style="color:#64716e;font-size:.85rem">{date_long(p["day"], "en")}</span></a></li>' for p in latest)
        block = (f'{MARK_START}<section aria-label="Latest picks" style="width:min(1320px,100% - 40px);margin:18px auto 0">'
                 f'<h2 style="font:500 1.2rem Georgia,serif;margin:0 0 10px">Latest picks</h2>'
                 f'<ul style="list-style:none;margin:0;padding:0;display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(240px,1fr))">{cards}</ul>'
                 f'<p style="margin:10px 0 0;font-size:.9rem"><a href="{base}/picks/">All picks</a> · <a href="{base}/he/picks/">עברית</a></p>'
                 f'</section>{MARK_END}')
    else:
        block = f"{MARK_START}{MARK_END}"
    new = re.sub(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), lambda m: block, html, flags=re.S)
    if new != html:
        idx.write_text(new, encoding="utf-8")
