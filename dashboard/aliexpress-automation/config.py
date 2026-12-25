"""
config.py — Central configuration for the AliExpress Affiliate Automation App.
All paths are relative to the project root for portability.
"""

import json
import os
from pathlib import Path

# ─── Project Root ───────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent

# ─── Directory Paths ────────────────────────────────────────────────────────────
DATA_DIR = BASE_DIR / "data"
TEMP_IMAGES_DIR = BASE_DIR / "temp_images"
STATIC_DIR = BASE_DIR / "static"

# ─── File Paths ─────────────────────────────────────────────────────────────────
DB_PATH = DATA_DIR / "app.db"
SETTINGS_FILE = DATA_DIR / "settings.json"
FB_STORAGE_STATE = DATA_DIR / "fb_storage_state.json"
IG_STORAGE_STATE = DATA_DIR / "ig_storage_state.json"

# Persistent Browser Profile Directories (New approach)
FB_PROFILE_DIR = DATA_DIR / "fb_profile"
IG_PROFILE_DIR = DATA_DIR / "ig_profile"

# ─── Ensure directories exist ───────────────────────────────────────────────────
DATA_DIR.mkdir(exist_ok=True)
TEMP_IMAGES_DIR.mkdir(exist_ok=True)

# ─── Default Settings ───────────────────────────────────────────────────────────
DEFAULT_SETTINGS = {
    "telegram_bot_token": "",
    "telegram_channel_id": "",
    "affiliate_tag": "yourAffTag-20",
    "schedule_interval_minutes": 60,
    "posting_platforms": ["telegram", "facebook", "instagram"],
    "headless_mode": True,
    "typing_speed_min_ms": 10,
    "typing_speed_max_ms": 30,
    "action_delay_min_s": 0.5,
    "action_delay_max_s": 1.5,
    "products_per_cycle": 3,
    "enable_scraping": True,
    "active_start_hour": 8,
    "active_end_hour": 23,
    "active_days": ["sun", "mon", "tue", "wed", "thu", "fri", "sat"],
    "caption_template_en": "{emoji} {title}\n\n💰 Original Price: {original_price}\n🔥 Sale Price: {price}\n📉 Discount: {discount}\n\n🔗 Buy on AliExpress: {link}",
    "caption_template": "{emoji} {title}\n\n💰 מחיר מקורי: {original_price}\n🔥 מחיר סופי: {price}\n📉 הנחה: {discount}\n\n🔗 לרכישה באליאקספרס: {link}",
    "github_repo": "aliesecrets-shop/shop-links",
    "github_token": "",
}


def load_settings() -> dict:
    """Load settings from JSON file, creating defaults if missing."""
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            # Merge with defaults so new keys are always present
            merged = {**DEFAULT_SETTINGS, **saved}
            return merged
        except (json.JSONDecodeError, IOError):
            pass
    # First run — write defaults
    save_settings(DEFAULT_SETTINGS)
    return dict(DEFAULT_SETTINGS)


def save_settings(settings: dict) -> None:
    """Persist settings to the JSON file."""
    DATA_DIR.mkdir(exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)


def get_setting(key: str):
    """Retrieve a single setting value."""
    return load_settings().get(key, DEFAULT_SETTINGS.get(key))


def update_setting(key: str, value) -> dict:
    """Update a single setting and return the full settings dict."""
    settings = load_settings()
    settings[key] = value
    save_settings(settings)
    return settings
