"""AliExpress Affiliate API client: search products and feed them into the normal vetting pipeline.

Credentials come from settings.secret(): aliexpress_app_key, aliexpress_app_secret, aliexpress_tracking_id.
Nothing here writes to the website or to social channels; results only land in the items table, where
the usual vetting, picking and dry-run gates apply.
"""

import hashlib
import hmac
import re
import time

import requests

from . import feed, store, taxonomy, vet
from . import settings as S

GATEWAY = "https://api-sg.aliexpress.com/sync"
TIMEOUT = 25
SORTS = ("LAST_VOLUME_DESC", "LAST_VOLUME_ASC", "SALE_PRICE_ASC", "SALE_PRICE_DESC")
METHOD_SEARCH = "aliexpress.affiliate.product.query"
METHOD_HOT = "aliexpress.affiliate.hotproduct.query"


class ApiError(Exception):
    """Raised with a message that is safe to show in the dashboard (never contains secrets)."""


def sign(params: dict, secret: str) -> str:
    """HMAC-SHA256 over the key+value pairs sorted by key, upper-case hex (sign_method=sha256)."""
    base = "".join(f"{k}{params[k]}" for k in sorted(params))
    return hmac.new(secret.encode("utf-8"), base.encode("utf-8"), hashlib.sha256).hexdigest().upper()


def credentials() -> dict:
    return {k: S.secret(f"aliexpress_{k}") for k in ("app_key", "app_secret", "tracking_id")}


def call(method: str, params: dict, creds: dict = None, session=None) -> dict:
    creds = creds or credentials()
    missing = [k for k in ("app_key", "app_secret", "tracking_id") if not creds.get(k)]
    if missing:
        raise ApiError("AliExpress credentials missing: " + ", ".join(missing))
    body = {k: str(v) for k, v in params.items() if v not in (None, "")}
    body.update({"app_key": creds["app_key"], "method": method, "sign_method": "sha256",
                 "timestamp": str(int(time.time() * 1000)), "tracking_id": creds["tracking_id"]})
    body["sign"] = sign({k: v for k, v in body.items() if k != "sign"}, creds["app_secret"])
    try:
        resp = (session or requests).post(GATEWAY, data=body, timeout=TIMEOUT)
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise ApiError(f"AliExpress API request failed ({type(exc).__name__})") from None
    return _unwrap(method, data)


def _unwrap(method: str, data: dict) -> dict:
    err = data.get("error_response")
    if err:
        raise ApiError(f"AliExpress API error {err.get('code', '?')}: {str(err.get('msg') or err.get('sub_msg') or '')[:200]}")
    body = data.get(method.replace(".", "_") + "_response") or {}
    result = body.get("resp_result") or {}
    code = str(result.get("resp_code", "200"))
    if code != "200":
        raise ApiError(f"AliExpress API error {code}: {str(result.get('resp_msg') or '')[:200]}")
    return result.get("result") or {}


def _num(v, default=None):
    try:
        return float(re.sub(r"[^\d.\-]", "", str(v)))
    except (TypeError, ValueError):
        return default


def to_item(p: dict, hot: bool = False):
    """Map one API product to the item dict used by feed.import_items. Returns None if unusable."""
    pid = str(p.get("product_id") or "").strip()
    title = re.sub(r"\s+", " ", str(p.get("product_title") or "")).strip()
    if not pid.isdigit() or not title:
        return None
    price = _num(p.get("target_sale_price"))
    orig = _num(p.get("target_original_price"))
    commission = _num(p.get("commission_rate"), 0.0)
    if hot:
        commission = _num(p.get("hot_product_commission_rate"), commission)
    category = str(p.get("first_level_category_name") or "").strip()
    return {
        "id": pid, "category": category, "cat_slug": taxonomy.category_info(category)[0],
        "niche": taxonomy.niche_of(title), "title": title, "short_name": vet.short_name(title),
        "image_url": str(p.get("product_main_image_url") or "").strip(),
        "product_url": f"https://www.aliexpress.com/item/{pid}.html",
        "tracking_url": str(p.get("promotion_link") or "").strip(),
        "currency": str(p.get("target_sale_price_currency") or "USD").upper(),
        "price": price, "orig_price": orig, "discount_pct": vet.discount_from_prices(price, orig),
        "commission_pct": commission, "est_commission": round(price * commission / 100.0, 2) if price else None,
        "orders": int(_num(p.get("lastest_volume"), 0) or 0), "is_hot": 1 if hot else 0,
        "coupon_code": None, "coupon_value": None, "coupon_min": None, "coupon_end": None, "offer_end": None,
        "rating": _num(p.get("evaluate_rate")),
    }


def _products(result: dict) -> list:
    prods = result.get("products") or []
    if isinstance(prods, dict):
        prods = prods.get("product") or []
    return [p for p in prods if isinstance(p, dict)]


def search(keywords: str = "", *, hot: bool = False, category_ids: str = "", min_price=None, max_price=None,
           sort: str = "LAST_VOLUME_DESC", page: int = 1, page_size: int = 50, ship_to: str = "",
           creds: dict = None, session=None) -> list:
    """One page of results as item dicts, filtered locally to the requested price range."""
    if sort not in SORTS:
        raise ApiError("Unknown sort order")
    params = {
        "keywords": keywords, "category_ids": category_ids, "sort": sort,
        "page_no": max(1, int(page)), "page_size": max(1, min(50, int(page_size))),
        "target_currency": "USD", "target_language": "EN", "ship_to_country": ship_to,
        "min_sale_price": int(round(min_price * 100)) if min_price else None,      # API unit: cents
        "max_sale_price": int(round(max_price * 100)) if max_price else None,
    }
    result = call(METHOD_HOT if hot else METHOD_SEARCH, params, creds, session)
    items = [i for i in (to_item(p, hot) for p in _products(result)) if i]
    return [i for i in items if i["price"] is not None
            and (not min_price or i["price"] >= min_price) and (not max_price or i["price"] <= max_price)]


def discover(keywords: str = "", *, pages: int = 1, **kw) -> dict:
    """Search, vet and store. Returns the import stats plus the best stored results."""
    pages = max(1, min(5, int(pages)))
    found = {}
    for page in range(1, pages + 1):
        batch = search(keywords, page=page, **kw)
        for i in batch:
            found.setdefault(i["id"], i)
        if len(batch) < 10:
            break
    items = list(found.values())
    label = f"api: {'hot ' if kw.get('hot') else ''}{keywords or kw.get('category_ids') or 'all'}"
    stats = feed.import_items(items, label)
    ids = list(found)
    top = []
    if ids:
        marks = ",".join("?" * len(ids))
        top = store.rows(
            f"SELECT id, short_name, price, orders, rating, commission_pct, tier, score, reject_reason "
            f"FROM items WHERE id IN ({marks}) ORDER BY score DESC LIMIT 10", ids)
    return {"stats": stats, "top": top}
