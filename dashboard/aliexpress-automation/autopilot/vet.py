"""Item vetting: decide whether an item is good enough to feature, only list in the catalog, or reject.

The feed has NO ratings or reviews. The honest quality signals we do have are:
orders (real sales count), price sanity, commission, hot/coupon flags and the title itself.
Everything here is rule based and deterministic, so each decision can be explained in the dashboard.
"""

import math
import re

# ── Hard rejects: never listed anywhere ────────────────────────────────────────
REJECT_RULES = [
    ("weapon", r"\b(pistol|rifle|airsoft|ammo|ammunition|bullets?|taser|stun gun|gel blaster|crossbow|slingshot|"
               r"brass knuckles?|butterfly knife|dagger|switchblade|tactical knife|hunting knife|katana|nunchaku)\b"),
    ("adult", r"\b(sex|erotic|vibrator|dildo|condoms?|lingerie|fetish|nipple)\b"),
    ("tobacco_drugs", r"\b(vape|e-?cig(arette)?s?|cigarettes?|tobacco|nicotine|cannabis|weed|hookah|shisha)\b"),
    ("counterfeit", r"\b(replica|1:1 copy|copy of|clone|knock-?off|mirror quality)\b"),
    ("mystery_box", r"\b(mystery box|random (surprise|goods|item|product)|assorted goods|surprise box)\b"),
]

# ── Not featured in picks/social, but allowed in the searchable catalog ────────
FEATURE_BLOCK_RULES = [
    ("health_claim", r"blood pressure|blood sugar|blood fat|uric acid|\becg\b|diagnos(is|e|ed|ing)\b|\bcures?\b|therapy|"
                     r"weight loss|slimming|detox|diabetes|cancer|anti-?aging|hair growth|whitening|breast pump"),
    ("gamble_like", r"\b(blind box|lucky bag|lottery)\b"),
    ("covert_recording", r"\b(spy|hidden camera|covert|voice activated recorder|voice-activated recorder)\b"),
    ("suggestive", r"\b(sexy|bodycon|backless)\b"),
    ("animal_shock", r"\b(shock collar|electric dog training|anti[- ]?bark(ing)?)\b"),
]

BRAND_RX = re.compile(r"\b(dewalt|makita|milwaukee|bosch|dyson|apple|airpods|samsung|xiaomi|sony|nike|adidas|"
                      r"rolex|dji|ugreen|baseus|anker|hifiman|shimano|worx|ecoflow)\b", re.I)
AUTH_CLAIM_RX = re.compile(r"\b(original|genuine|authentic|100% ?original|official)\b", re.I)
POWER_TOOL_BRAND_RX = re.compile(r"\b(dewalt|makita|milwaukee)\b", re.I)

_REJECT = [(n, re.compile(p, re.I)) for n, p in REJECT_RULES]
_BLOCK = [(n, re.compile(p, re.I)) for n, p in FEATURE_BLOCK_RULES]


def _log_scale(orders: int) -> float:
    if orders <= 100:
        return 0.0
    return max(0.0, min(1.0, (math.log10(orders) - 2.0) / (math.log10(50000) - 2.0)))


def discount_from_prices(price, orig):
    if price and orig and orig > price > 0:
        return round((1 - price / orig) * 100, 1)
    return None


def evaluate(item: dict, cfg: dict) -> dict:
    """Return {tier, score, reject_reason, flags}. `item` needs title, price, orig_price, orders, ..."""
    title = (item.get("title") or "").strip()
    flags: list = []
    price = item.get("price")
    orig = item.get("orig_price")
    orders = int(item.get("orders") or 0)

    def reject(reason):
        return {"tier": "reject", "score": 0.0, "reject_reason": reason, "flags": flags}

    link = (item.get("tracking_url") or "").strip()
    if not link.startswith("https://") or "aliexpress.com" not in link.split("/")[2]:
        return reject("no official tracking link")
    if (item.get("currency") or "USD") != "USD":
        return reject("non-USD currency")
    if not price or price <= 0:
        return reject("missing price")
    if len(title) < 15:
        return reject("title too short")
    if orders < cfg["min_orders_catalog"]:
        return reject(f"fewer than {cfg['min_orders_catalog']} orders")

    for name, rx in _REJECT:
        if rx.search(title):
            return reject(name)
    if POWER_TOOL_BRAND_RX.search(title) and re.search(r"battery", title, re.I) and price < 25:
        return reject("implausible brand-battery price")

    feature_ok = True
    for name, rx in _BLOCK:
        if rx.search(title):
            flags.append(name)
            feature_ok = False
    if BRAND_RX.search(title) and AUTH_CLAIM_RX.search(title):
        flags.append("brand_claim")
        feature_ok = False
    if item.get("category") in item.get("catalog_only", ()):
        flags.append("catalog_only_category")
        feature_ok = False

    rating = item.get("rating")                  # positive-feedback %, only present for API items
    if rating is not None and rating < 85:
        flags.append("low_rating")
        feature_ok = False

    disc = discount_from_prices(price, orig)
    if disc is not None and disc > 85:
        flags.append("inflated_anchor")          # do not show the 'original price' for this item
    letters = [c for c in title if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        flags.append("all_caps_title")
    if not orig or (disc is not None and disc < 5):
        flags.append("no_real_discount")

    # ── Score 0..100 ──
    score = 40.0 * _log_scale(orders)                                   # social proof (orders)
    if disc is not None and "inflated_anchor" not in flags:
        score += 15.0 * (1.0 if 20 <= disc <= 70 else 0.5 if 10 <= disc < 20 else 0.3 if disc > 70 else 0.0)
    est = item.get("est_commission") or (price * (item.get("commission_pct") or 0) / 100.0)
    score += 15.0 * min(1.0, est / 2.0)                                 # money earned per sale
    score += 8.0 if item.get("is_hot") else 0.0
    score += 7.0 if item.get("coupon_code") else 0.0
    score += 10.0 if 5 <= price <= 60 else 5.0 if (2 <= price < 5 or 60 < price <= 150) else 0.0
    score += 5.0 if 20 <= len(title) <= 160 and "all_caps_title" not in flags else 0.0
    if rating is not None:
        score += 10.0 * max(0.0, min(1.0, (rating - 85.0) / 10.0))     # 85% -> 0 points, 95%+ -> 10
    score = round(min(100.0, score), 1)

    if feature_ok and orders >= cfg["min_orders_feature"] and cfg["min_price"] <= price <= cfg["max_price_feature"]:
        tier = "feature"
    else:
        tier = "catalog"
    return {"tier": tier, "score": score, "reject_reason": None, "flags": flags}


# ── Short, readable product names (rule based; never translated or invented) ──
_PROMO_BRACKETS = re.compile(r"[【\[\(（][^】\]\)）]{0,40}[】\]\)）]")
_NOISE = re.compile(r"\b(20[12]\d|new|hot|sale|original|genuine|official|global version|free shipping|"
                    r"upgraded|updated|best|top ?1?|ccc|100%)\b", re.I)
_CUT = re.compile(r"\s(?:with|for|w/|compatible with|suitable for|fit for)\s|[,;|/]|\s-\s|\s–\s", re.I)
_TRAIL = re.compile(r"\b(and|or|with|for|the|a|an|of|in|to|by|&)\s*$", re.I)


def short_name(title: str, max_chars: int = 56, max_words: int = 7) -> str:
    t = _PROMO_BRACKETS.sub(" ", title or "")
    t = re.sub(r"\s+", " ", t).strip()
    parts = _CUT.split(t)
    head = parts[0].strip() if parts else t
    cleaned = re.sub(r"\s+", " ", _NOISE.sub(" ", head)).strip()
    if len(cleaned) < 12:                         # cut was too aggressive: fall back to the full cleaned title
        cleaned = re.sub(r"\s+", " ", _NOISE.sub(" ", t)).strip()
    seen, words = set(), []
    for w in cleaned.split(" "):
        k = re.sub(r"\W", "", w.lower())
        if k and k in seen:
            continue
        seen.add(k)
        words.append(w)
    words = words[:max_words]
    out = " ".join(words)
    while len(out) > max_chars and len(words) > 2:
        words.pop()
        out = " ".join(words)
    out = _TRAIL.sub("", out).strip(" -–:.")
    letters = [c for c in out if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        out = out.title()
    return out or (title or "")[:max_chars]


def title_tokens(title: str) -> set:
    """Lowercase alphanumeric tokens (len>2) for near-duplicate detection."""
    return {w for w in re.findall(r"[a-z0-9]+", (title or "").lower()) if len(w) > 2}


def similar(a: set, b: set, threshold: float = 0.55) -> bool:
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= threshold
