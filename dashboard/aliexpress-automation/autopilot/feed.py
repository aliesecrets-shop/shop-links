"""Import an AliExpress affiliate feed (.xls / .xlsx / .csv) into the autopilot database.

Drop the file into data/inbox/ (the scheduler picks it up) or upload it from the dashboard.
Import is idempotent: items are keyed by the AliExpress item id taken from the product URL.
"""

import csv
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import settings as S
from . import store, taxonomy, vet
from .util import iso, utcnow

_ITEM_ID = re.compile(r"/item/(\d+)")
_MONEY = re.compile(r"([A-Z]{3})?\s*([\d,]+(?:\.\d+)?)")


def _money(v):
    if v is None or v == "":
        return None, None
    m = _MONEY.search(str(v).replace("\xa0", " "))
    if not m:
        return None, None
    try:
        return m.group(1) or "USD", float(m.group(2).replace(",", ""))
    except ValueError:
        return None, None


def _num(v, default=0.0):
    try:
        return float(str(v).replace("%", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def _end_to_utc(text: str, tz: str):
    """Feed end times carry a zone label like 'PST'. Treat it as US Pacific; callers add a safety margin."""
    if not text:
        return None
    try:
        dt = datetime.strptime(str(text).strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    zone = ZoneInfo("America/Los_Angeles") if (tz or "").upper() in ("PST", "PDT", "") else ZoneInfo("UTC")
    return iso(dt.replace(tzinfo=zone))


def _read_rows(path: Path) -> list:
    ext = path.suffix.lower()
    if ext == ".xls":
        import xlrd
        sh = xlrd.open_workbook(str(path)).sheet_by_index(0)
        head = [str(h).strip() for h in sh.row_values(0)]
        return [dict(zip(head, sh.row_values(r))) for r in range(1, sh.nrows)]
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        ws = openpyxl.load_workbook(str(path), read_only=True, data_only=True).active
        it = ws.iter_rows(values_only=True)
        head = [str(h or "").strip() for h in next(it)]
        return [dict(zip(head, r)) for r in it]
    if ext == ".csv":
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            return [{(k or "").strip(): v for k, v in r.items()} for r in csv.DictReader(f)]
    raise ValueError(f"Unsupported feed type: {ext}")


def import_feed(path: str) -> dict:
    p = Path(path)
    cfg = S.load()
    cfg["catalog_only"] = taxonomy.CATALOG_ONLY_CATEGORIES
    rows = _read_rows(p)
    now = iso(utcnow())
    day = now[:10]
    stats = {"rows": len(rows), "new": 0, "updated": 0, "rejected": 0, "featured": 0, "catalog": 0,
             "skipped": 0, "reasons": {}}

    with store.conn() as c:
        feed_id = c.execute(
            "INSERT INTO feeds(filename, imported_at, rows) VALUES (?,?,?)", (p.name, now, len(rows))).lastrowid
        for r in rows:
            url = str(r.get("Product Url") or "")
            m = _ITEM_ID.search(url)
            tracking = str(r.get("Tracking url") or "").strip()
            if not m:
                stats["skipped"] += 1
                continue
            item_id = m.group(1)
            cur_p, price = _money(r.get("SalePrice"))
            cur_o, orig = _money(r.get("OriginalPrice"))
            title = re.sub(r"\s+", " ", str(r.get("Product Name") or "")).strip()
            category = str(r.get("Category Name") or "").strip()
            cat_slug = taxonomy.category_info(category)[0]
            orders = int(_num(r.get("Orders")))
            comm = _num(r.get("Direct linking commission rate (%)"))
            _, est = _money(r.get("Estimated direct linking commission"))
            cc, cv = _money(r.get("Code Value"))
            _, cmin = _money(r.get("Code Minimum Spend"))
            tz = str(r.get("Time Zone") or "")
            item = {
                "id": item_id, "category": category, "cat_slug": cat_slug, "niche": taxonomy.niche_of(title),
                "title": title, "short_name": vet.short_name(title),
                "image_url": str(r.get("Product Image Url") or "").strip(),
                "product_url": url.split("?")[0], "tracking_url": tracking,
                "currency": cur_p or "USD", "price": price, "orig_price": orig,
                "discount_pct": vet.discount_from_prices(price, orig),
                "commission_pct": comm, "est_commission": est,
                "orders": orders, "is_hot": 1 if str(r.get("Is hot")).strip().upper() == "Y" else 0,
                "coupon_code": str(r.get("Code Name") or "").strip() or None,
                "coupon_value": cv, "coupon_min": cmin,
                "coupon_end": _end_to_utc(r.get("Code End Time"), tz),
                "offer_end": _end_to_utc(r.get("End time"), tz),
                "catalog_only": taxonomy.CATALOG_ONLY_CATEGORIES,
            }
            _store_item(c, item, cfg, feed_id, now, day, stats)
        c.execute("UPDATE feeds SET new_items=?, updated=?, rejected=?, summary=? WHERE id=?",
                  (stats["new"], stats["updated"], stats["rejected"], json.dumps(stats), feed_id))
    store.log("info", f"Feed {p.name}: {stats['rows']} rows, {stats['new']} new, {stats['updated']} updated, "
                      f"{stats['featured']} featurable, {stats['rejected']} rejected")
    return stats


_ITEM_COLS = ("category", "cat_slug", "niche", "title", "short_name", "image_url", "product_url",
              "tracking_url", "currency", "price", "orig_price", "discount_pct", "commission_pct",
              "est_commission", "orders", "is_hot", "coupon_code", "coupon_value", "coupon_min",
              "coupon_end", "offer_end", "rating")


def _store_item(c, item: dict, cfg: dict, feed_id: int, now: str, day: str, stats: dict) -> dict:
    """Vet one item and upsert it (plus today's price point). Updates the counters in `stats`."""
    item = {"rating": None, **item}
    item_id = item["id"]
    ev = vet.evaluate(item, cfg)
    existing = c.execute("SELECT id FROM items WHERE id=?", (item_id,)).fetchone()
    vals = [item.get(k) for k in _ITEM_COLS] + [now, feed_id, ev["tier"], ev["score"], ev["reject_reason"],
                                                json.dumps(ev["flags"])]
    if existing:
        sets = ", ".join(f"{k}=?" for k in _ITEM_COLS) + ", last_seen=?, feed_id=?, tier=?, score=?, reject_reason=?, flags=?"
        c.execute(f"UPDATE items SET {sets} WHERE id=?", vals + [item_id])
        stats["updated"] += 1
    else:
        names = ", ".join(_ITEM_COLS) + ", last_seen, feed_id, tier, score, reject_reason, flags, id, first_seen"
        marks = ", ".join("?" * (len(_ITEM_COLS) + 8))
        c.execute(f"INSERT INTO items({names}) VALUES ({marks})", vals + [item_id, now])
        stats["new"] += 1
    if item.get("price"):
        c.execute("INSERT OR REPLACE INTO price_history(item_id, day, price, orders) VALUES (?,?,?,?)",
                  (item_id, day, item["price"], item.get("orders") or 0))
    if ev["tier"] == "reject":
        stats["rejected"] += 1
        stats["reasons"][ev["reject_reason"]] = stats["reasons"].get(ev["reject_reason"], 0) + 1
    elif ev["tier"] == "feature":
        stats["featured"] += 1
    else:
        stats["catalog"] += 1
    return ev


def import_items(items: list, label: str) -> dict:
    """Vet and store items that did not come from a file (for example the AliExpress API)."""
    cfg = S.load()
    cfg["catalog_only"] = taxonomy.CATALOG_ONLY_CATEGORIES
    now = iso(utcnow())
    day = now[:10]
    stats = {"rows": len(items), "new": 0, "updated": 0, "rejected": 0, "featured": 0, "catalog": 0,
             "skipped": 0, "reasons": {}}
    with store.conn() as c:
        feed_id = c.execute(
            "INSERT INTO feeds(filename, imported_at, rows) VALUES (?,?,?)", (label[:80], now, len(items))).lastrowid
        for item in items:
            _store_item(c, {**item, "catalog_only": taxonomy.CATALOG_ONLY_CATEGORIES}, cfg, feed_id, now, day, stats)
        c.execute("UPDATE feeds SET new_items=?, updated=?, rejected=?, summary=? WHERE id=?",
                  (stats["new"], stats["updated"], stats["rejected"], json.dumps(stats), feed_id))
    store.log("info", f"{label}: {stats['rows']} items, {stats['new']} new, {stats['updated']} updated, "
                      f"{stats['featured']} featurable, {stats['rejected']} rejected")
    return stats


def revet_all() -> dict:
    """Re-run vetting on stored items (after changing rules/thresholds). Manual flags are preserved."""
    import json
    cfg = S.load()
    cfg["catalog_only"] = taxonomy.CATALOG_ONLY_CATEGORIES
    n = 0
    with store.conn() as c:
        for r in c.execute("SELECT * FROM items").fetchall():
            item = dict(r)
            item["catalog_only"] = taxonomy.CATALOG_ONLY_CATEGORIES
            ev = vet.evaluate(item, cfg)
            c.execute("UPDATE items SET tier=?, score=?, reject_reason=?, flags=?, short_name=?, niche=? WHERE id=?",
                      (ev["tier"], ev["score"], ev["reject_reason"], json.dumps(ev["flags"]),
                       vet.short_name(item["title"]), taxonomy.niche_of(item["title"]), item["id"]))
            n += 1
    return {"revetted": n}


def scan_inbox() -> list:
    """Import every new file in data/inbox/ and move it to data/inbox/done/."""
    S.INBOX.mkdir(parents=True, exist_ok=True)
    done = S.INBOX / "done"
    done.mkdir(exist_ok=True)
    out = []
    for f in sorted(S.INBOX.iterdir()):
        if f.is_file() and f.suffix.lower() in (".xls", ".xlsx", ".csv"):
            try:
                out.append({"file": f.name, **import_feed(str(f))})
                shutil.move(str(f), str(done / f"{iso(utcnow())[:10]}_{f.name}"))
            except Exception as e:                      # keep the file in place so the problem is visible
                store.log("error", f"Feed import failed for {f.name}: {e}")
                out.append({"file": f.name, "error": str(e)})
    return out
