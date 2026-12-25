"""Pre-publish checks on the generated site. A publish is blocked when any error is returned."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from . import copywriter as W

AFFILIATE_HOSTS = ("aliexpress.com",)


class _P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.meta, self.links, self.h1, self.imgs, self.ldjson = {}, [], 0, [], []
        self.canonical, self.alternates, self.items, self.anchors = None, [], 0, []
        self._ld = False
        self._a = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and a.get("name"):
            self.meta[a["name"]] = a.get("content", "")
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        elif tag == "link" and a.get("rel") == "alternate" and a.get("hreflang"):
            self.alternates.append((a["hreflang"], a.get("href")))
        elif tag == "h1":
            self.h1 += 1
        elif tag == "img":
            self.imgs.append(a)
        elif tag == "li" and "item" in (a.get("class") or "").split():
            self.items += 1
        elif tag == "a" and a.get("href"):
            self.anchors.append(a)
        elif tag == "script" and a.get("type") == "application/ld+json":
            self._ld = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script":
            self._ld = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._ld:
            self.ldjson.append(data)


def _url_to_path(root: Path, base: str, url: str):
    u = url.split("#")[0].split("?")[0]
    if not u.startswith(base):
        return None
    rel = u[len(base):].lstrip("/")
    p = root / rel
    return p / "index.html" if (not rel or url.endswith("/")) else p


def _exists(root: Path, base: str, url: str) -> bool:
    rel = url.split("#")[0].split("?")[0][len(base):].lstrip("/")
    p = root / rel
    return p.is_file() or (p / "index.html").is_file() or not rel


def validate(root: Path, base: str) -> list:
    root = Path(root)
    errors = []
    pages = [p for p in root.rglob("index.html") if p.parent != root and "img" not in p.parts]
    if not pages:
        return ["no generated pages found"]
    canon_seen = {}
    intros = {}
    for page in pages:
        rel = page.relative_to(root).as_posix()
        if rel.startswith("picks/latest/"):
            continue
        html = page.read_text(encoding="utf-8")
        p = _P()
        p.feed(html)
        is_all = rel.startswith("all/")
        if not p.title.strip() or len(p.title.strip()) > 65:
            errors.append(f"{rel}: title missing or longer than 65 characters ({len(p.title.strip())})")
        d = p.meta.get("description", "")
        if not (40 <= len(d) <= 165):
            errors.append(f"{rel}: meta description length {len(d)} (want 40-165)")
        if p.h1 != 1:
            errors.append(f"{rel}: expected exactly one h1, found {p.h1}")
        if not p.canonical or not p.canonical.startswith(base):
            errors.append(f"{rel}: missing or foreign canonical")
        else:
            if canon_seen.setdefault(p.canonical, rel) != rel:
                errors.append(f"{rel}: duplicate canonical (also {canon_seen[p.canonical]})")
            if not is_all and _url_to_path(root, base, p.canonical) != page:
                errors.append(f"{rel}: canonical does not point to itself ({p.canonical})")
        if is_all and "noindex" not in p.meta.get("robots", ""):
            errors.append(f"{rel}: catalog page must be noindex")
        aff = 0
        for a in p.anchors:
            host = urlparse(a["href"]).netloc
            if host.endswith(AFFILIATE_HOSTS) or host == "s.click.aliexpress.com":
                aff += 1
                rels = set((a.get("rel") or "").split())
                if not {"sponsored", "nofollow"} <= rels:
                    errors.append(f"{rel}: affiliate link without rel=sponsored nofollow: {a['href'][:60]}")
            elif a["href"].startswith(base) and not _exists(root, base, a["href"]):
                errors.append(f"{rel}: broken internal link {a['href']}")
        if aff:
            if W.DISCLOSURE["en"] not in html and W.DISCLOSURE["he"] not in html:
                errors.append(f"{rel}: affiliate links without the disclosure text")
        for im in p.imgs:
            if im.get("alt") is None:
                errors.append(f"{rel}: image without alt attribute")
            elif im.get("alt") == "" and "/logo.png" not in (im.get("src") or "") and not rel.startswith("picks/index") \
                    and not rel.startswith("he/picks/index"):
                errors.append(f"{rel}: content image with empty alt")
        for blob in p.ldjson:
            try:
                data = json.loads(blob)
            except ValueError:
                errors.append(f"{rel}: invalid JSON-LD")
                continue
            if "aggregateRating" in blob or '"Review"' in blob:
                errors.append(f"{rel}: JSON-LD must not contain ratings or reviews")
        if re.match(r"(he/)?picks/\d{4}-", rel):
            if not (3 <= p.items <= 5):
                errors.append(f"{rel}: pick has {p.items} items (want 3-5)")
            if not p.ldjson:
                errors.append(f"{rel}: missing JSON-LD")
            if not any(h == "he" for h, _ in p.alternates) or not any(h == "en" for h, _ in p.alternates):
                errors.append(f"{rel}: missing en/he hreflang pair")
            m = re.search(r'<p class="intro">(.*?)</p>', html, re.S)
            if m:
                intros[rel] = set(re.findall(r"\w+", m.group(1).lower()))
    keys = list(intros)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if a.startswith("he/") != b.startswith("he/"):
                continue
            inter = len(intros[a] & intros[b])
            union = len(intros[a] | intros[b]) or 1
            if inter / union > 0.9:
                errors.append(f"{a} and {b}: intros are nearly identical")
    sm = root / "sitemap.xml"
    if not sm.exists():
        errors.append("sitemap.xml missing")
    else:
        for loc in re.findall(r"<loc>(.*?)</loc>", sm.read_text(encoding="utf-8")):
            tgt = _url_to_path(root, base, loc.replace("&amp;", "&"))
            if tgt is None or not tgt.exists():
                errors.append(f"sitemap URL has no page: {loc}")
    return errors
