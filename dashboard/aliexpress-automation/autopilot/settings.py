"""Autopilot settings and secrets.

Settings live in data/autopilot_settings.json (no secrets).
Secrets live in Windows Credential Manager (Telegram token), data/autopilot_secrets.json,
or in environment variables AP_<KEY>.
Secrets are write-only through the dashboard: they are never returned by any API.
On Windows, Telegram chat ID falls back to legacy data/settings.json; the bot token is migrated to Credential Manager.
On other platforms, both Telegram values can fall back to the legacy file.
"""

import copy
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent          # .../aliexpress-automation
DATA = Path(os.environ.get("AUTOPILOT_DATA") or (BASE / "data"))
REPO = Path(os.environ.get("AUTOPILOT_REPO") or BASE.parent.parent)   # repo root (served by GitHub Pages)
SETTINGS_FILE = DATA / "autopilot_settings.json"
SECRETS_FILE = DATA / "autopilot_secrets.json"
LEGACY_SETTINGS = DATA / "settings.json"
INBOX = DATA / "inbox"
PREVIEW = DATA / "preview_site"
IMG_CACHE = DATA / "img_cache"
IS_WINDOWS = os.name == "nt"
WINDOWS_CREDENTIAL_SERVICE = "Ali Secrets Autopilot"

DEFAULTS = {
    "site_base_url": "https://aliesecrets-shop.github.io/shop-links",
    "brand": "Ali Secrets",
    "instagram_url": "https://www.instagram.com/ali.e.secrets/",
    "telegram_url": "",
    "facebook_url": "https://www.facebook.com/aliShopsecrets",
    "facebook_group_url": "https://www.facebook.com/groups/shoppsecrets",
    "timezone": "Asia/Jerusalem",
    "dry_run": True,            # safe default: nothing is pushed or sent until you turn this off
    "paused": False,
    "auto_approve": True,
    "git_remote": "origin",
    "git_branch": "main",
    "plan_horizon_days": 3,
    "publish_hour": 9,          # local hour a pick goes live on its date
    "pick_size": 4,
    "min_pick_size": 3,
    "min_orders_feature": 1000,
    "min_orders_catalog": 100,
    "min_price": 4.0,
    "max_price_feature": 150.0,
    "cooldown_days": 30,
    "max_feed_age_days": 14,
    "fb_graph_version": "v27.0",
    "trend_geos": ["US"],               # Google Trends regions to read (2-letter codes)
    "trend_seeds": ["phone holder", "car accessories", "kitchen gadgets", "home organizer", "led lights",
                    "pet supplies", "beauty tools", "fitness equipment", "camping gear", "desk accessories",
                    "smart home", "power bank", "earbuds", "cleaning gadgets"],
    "trend_research_daily": False,      # opt-in: research trends and draft picks once a day
    "weekly_api_discovery": True,       # import AliExpress hot products into the vetted pool every Sunday
    "channels": {
        "telegram":      {"enabled": True,  "lang": "he", "slots": ["12:30"], "spotlight_slots": ["20:30"]},
        "facebook_page": {"enabled": False, "lang": "en", "slots": ["19:00"], "spotlight_slots": []},
        "instagram":     {"enabled": False, "lang": "en", "slots": ["18:30"], "spotlight_slots": []},
        "bluesky":       {"enabled": False, "lang": "en", "slots": ["15:00"], "spotlight_slots": ["21:00"]},
        "mastodon":      {"enabled": False, "lang": "en", "slots": ["15:30"], "spotlight_slots": ["21:30"]},
        "facebook_group": {"enabled": True, "lang": "he", "slots": ["20:00"], "spotlight_slots": [], "manual": True,
                           "browser": True},   # no API: posted through a visible Chrome with the saved login; browser=False -> manual paste
    },
}

SECRET_KEYS = [
    "telegram_bot_token", "telegram_chat_id",
    "facebook_page_id", "facebook_page_token",
    "instagram_user_id", "instagram_token",
    "bluesky_handle", "bluesky_app_password",
    "mastodon_base_url", "mastodon_token",
    "aliexpress_app_key", "aliexpress_app_secret", "aliexpress_tracking_id",
]

# Stored in Windows Credential Manager (on Windows) instead of a local file.
CREDENTIAL_MANAGER_KEYS = {
    "telegram_bot_token", "facebook_page_token", "instagram_token", "bluesky_app_password", "mastodon_token",
    "aliexpress_app_key", "aliexpress_app_secret", "aliexpress_tracking_id",
}


def _read(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _windows_keyring():
    """Return keyring only when its active backend is Windows Credential Manager."""
    if not IS_WINDOWS:
        return None
    try:
        import keyring
        from keyring.backends.Windows import WinVaultKeyring
    except ImportError as exc:
        raise RuntimeError("Install requirements.txt to enable Windows Credential Manager") from exc
    if not isinstance(keyring.get_keyring(), WinVaultKeyring):
        raise RuntimeError("Windows Credential Manager backend is unavailable")
    return keyring


def _forget_plaintext(key: str) -> None:
    for path in (SECRETS_FILE, LEGACY_SETTINGS):
        values = _read(path)
        if key in values:
            values.pop(key, None)
            _write(path, values)


def _merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    return _merge(DEFAULTS, _read(SETTINGS_FILE))


def save(patch: dict) -> dict:
    """Merge `patch` into the stored settings (only known top-level keys are accepted)."""
    clean = {k: v for k, v in patch.items() if k in DEFAULTS}
    current = _read(SETTINGS_FILE)
    merged = _merge(current, clean)
    _write(SETTINGS_FILE, merged)
    return load()


def secret(key: str) -> str:
    env = os.environ.get("AP_" + key.upper())
    if env:
        return env.strip()
    if key in CREDENTIAL_MANAGER_KEYS and IS_WINDOWS:
        keyring = _windows_keyring()
        stored = keyring.get_password(WINDOWS_CREDENTIAL_SERVICE, key)
        if stored:
            return stored.strip()
        # Migrate existing local values once, then remove the plaintext copies.
        val = _read(SECRETS_FILE).get(key)
        if not val:
            val = _read(LEGACY_SETTINGS).get(key)
        if val:
            val = str(val).strip()
            keyring.set_password(WINDOWS_CREDENTIAL_SERVICE, key, val)
            _forget_plaintext(key)
            return val
        return ""
    val = _read(SECRETS_FILE).get(key)
    if val:
        return str(val).strip()
    if key in ("telegram_bot_token", "telegram_chat_id"):
        legacy = _read(LEGACY_SETTINGS)
        legacy_key = "telegram_bot_token" if key == "telegram_bot_token" else "telegram_channel_id"
        return str(legacy.get(legacy_key) or "").strip()
    return ""


def set_secrets(values: dict) -> None:
    """Store non-empty values only (empty string = leave unchanged)."""
    current = _read(SECRETS_FILE)
    for k, v in values.items():
        if k in SECRET_KEYS and isinstance(v, str) and v.strip():
            if k in CREDENTIAL_MANAGER_KEYS and IS_WINDOWS:
                _windows_keyring().set_password(WINDOWS_CREDENTIAL_SERVICE, k, v.strip())
                current.pop(k, None)
                _forget_plaintext(k)
            else:
                current[k] = v.strip()
    _write(SECRETS_FILE, current)


def secrets_status() -> dict:
    """Which secrets are configured. Never returns the values."""
    return {k: bool(secret(k)) for k in SECRET_KEYS}
