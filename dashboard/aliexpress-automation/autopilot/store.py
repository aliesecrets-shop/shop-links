"""SQLite storage for the autopilot (data/autopilot.db). Standard library only."""

import json
import sqlite3
import threading
from contextlib import contextmanager

from . import settings as S
from .util import iso, utcnow

DB_FILE = S.DATA / "autopilot.db"
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  category TEXT, cat_slug TEXT, niche TEXT,
  title TEXT NOT NULL, short_name TEXT,
  image_url TEXT, product_url TEXT, tracking_url TEXT,
  currency TEXT DEFAULT 'USD',
  price REAL, orig_price REAL, discount_pct REAL,
  commission_pct REAL, est_commission REAL,
  orders INTEGER DEFAULT 0, is_hot INTEGER DEFAULT 0,
  coupon_code TEXT, coupon_value REAL, coupon_min REAL, coupon_end TEXT,
  offer_end TEXT,
  first_seen TEXT, last_seen TEXT, feed_id INTEGER,
  tier TEXT DEFAULT 'catalog', score REAL DEFAULT 0,
  reject_reason TEXT, flags TEXT DEFAULT '[]',
  pinned INTEGER DEFAULT 0, excluded INTEGER DEFAULT 0,
  last_featured TEXT, rating REAL
);
CREATE INDEX IF NOT EXISTS ix_items_tier ON items(tier, score DESC);
CREATE INDEX IF NOT EXISTS ix_items_cat ON items(cat_slug);

CREATE TABLE IF NOT EXISTS price_history (
  item_id TEXT, day TEXT, price REAL, orders INTEGER,
  PRIMARY KEY (item_id, day)
);

CREATE TABLE IF NOT EXISTS feeds (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  filename TEXT, imported_at TEXT, rows INTEGER,
  new_items INTEGER, updated INTEGER, rejected INTEGER, summary TEXT
);

CREATE TABLE IF NOT EXISTS picks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT UNIQUE, kind TEXT, theme_key TEXT,
  day TEXT, cat_slug TEXT, niche TEXT,
  title_en TEXT, title_he TEXT, intro_en TEXT, intro_he TEXT,
  item_ids TEXT, status TEXT DEFAULT 'planned',
  created_at TEXT, published_at TEXT,
  url_en TEXT, url_he TEXT, note TEXT, gate TEXT
);
CREATE INDEX IF NOT EXISTS ix_picks_day ON picks(day);

CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pick_id INTEGER, channel TEXT, kind TEXT, lang TEXT, item_id TEXT,
  scheduled_at TEXT, status TEXT DEFAULT 'queued',
  attempts INTEGER DEFAULT 0,
  text TEXT, image_url TEXT, link TEXT,
  ext_id TEXT, error TEXT,
  created_at TEXT, sent_at TEXT, gate TEXT,
  UNIQUE (pick_id, channel, kind, scheduled_at)
);
CREATE INDEX IF NOT EXISTS ix_posts_due ON posts(status, scheduled_at);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT, level TEXT, msg TEXT
);

CREATE TABLE IF NOT EXISTS trends (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  term TEXT NOT NULL, source TEXT NOT NULL, geo TEXT DEFAULT '', day TEXT NOT NULL,
  score REAL DEFAULT 0, meta TEXT DEFAULT '{}', seen_at TEXT,
  UNIQUE (term, source, geo, day)
);
CREATE INDEX IF NOT EXISTS ix_trends_day ON trends(day, score DESC);

CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""


@contextmanager
def conn():
    with _lock:
        S.DATA.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(DB_FILE, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        try:
            yield c
            c.commit()
        finally:
            c.close()


def init() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
        columns = {row["name"] for row in c.execute("PRAGMA table_info(posts)")}
        if "item_id" not in columns:
            c.execute("ALTER TABLE posts ADD COLUMN item_id TEXT")
        item_columns = {row["name"] for row in c.execute("PRAGMA table_info(items)")}
        if "rating" not in item_columns:
            c.execute("ALTER TABLE items ADD COLUMN rating REAL")


def rows(sql: str, args=()) -> list:
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(sql: str, args=()):
    with conn() as c:
        r = c.execute(sql, args).fetchone()
        return dict(r) if r else None


def run(sql: str, args=()) -> int:
    with conn() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid


def log(level: str, msg: str) -> None:
    try:
        run("INSERT INTO events(ts, level, msg) VALUES (?,?,?)", (iso(utcnow()), level, str(msg)[:1000]))
    except sqlite3.Error:
        pass


def kv_get(key: str, default=None):
    r = one("SELECT value FROM kv WHERE key=?", (key,))
    if not r:
        return default
    try:
        return json.loads(r["value"])
    except ValueError:
        return default


def kv_set(key: str, value) -> None:
    run("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value)))
