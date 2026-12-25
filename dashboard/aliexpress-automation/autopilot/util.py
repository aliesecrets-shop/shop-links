"""Small shared helpers: time, slugs, number formatting."""

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_ISO = "%Y-%m-%dT%H:%M:%SZ"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime(_ISO)


def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, _ISO).replace(tzinfo=timezone.utc)


def local_now(tzname: str) -> datetime:
    return utcnow().astimezone(ZoneInfo(tzname))


def local_to_utc_iso(day: str, hhmm: str, tzname: str) -> str:
    """'2026-12-26' + '12:30' in tzname -> UTC ISO string."""
    h, m = (int(x) for x in hhmm.split(":"))
    y, mo, d = (int(x) for x in day.split("-"))
    return iso(datetime(y, mo, d, h, m, tzinfo=ZoneInfo(tzname)))


def slugify(text: str, maxlen: int = 48) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s[:maxlen].strip("-") or "item"


def orders_text(n: int, lang: str = "en") -> str:
    """'21K+ orders' / 'over 21 thousand orders'. Floors so we never overstate."""
    if lang == "he":
        if n >= 1000:
            return f"מעל {n // 1000} אלף הזמנות"
        return f"מעל {(n // 100) * 100} הזמנות"
    if n >= 1000:
        return f"{n // 1000}K+ orders"
    return f"{(n // 100) * 100}+ orders"


def money(v: float) -> str:
    return f"${v:,.2f}" if v < 1000 else f"${v:,.0f}"


MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
MONTHS_HE = ["בינואר", "בפברואר", "במרץ", "באפריל", "במאי", "ביוני", "ביולי",
             "באוגוסט", "בספטמבר", "באוקטובר", "בנובמבר", "בדצמבר"]


def date_long(day: str, lang: str = "en") -> str:
    y, m, d = (int(x) for x in day[:10].split("-"))
    if lang == "he":
        return f"{d} {MONTHS_HE[m - 1]} {y}"
    return f"{MONTHS_EN[m - 1]} {d}, {y}"
