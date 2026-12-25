"""
session_manager.py — Opens a headed Chromium browser for manual Facebook/Instagram login.
Captures the profile folder directly.
"""

import logging
import os
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

from config import DATA_DIR, FB_STORAGE_STATE, IG_STORAGE_STATE, FB_PROFILE_DIR, IG_PROFILE_DIR

logger = logging.getLogger(__name__)

URL_MAP = {
    "facebook": "https://www.facebook.com/",
    "instagram": "https://www.instagram.com/",
}

PROFILE_DIR_MAP = {
    "facebook": FB_PROFILE_DIR,
    "instagram": IG_PROFILE_DIR,
}

def open_login_browser(platform: str) -> bool:
    """Launch a headed browser for manual login and save to persistent profile folder."""
    platform = platform.lower()
    url = URL_MAP.get(platform)
    profile_dir = PROFILE_DIR_MAP.get(platform)

    if not url or not profile_dir:
        logger.error("Unsupported platform: %s", platform)
        return False

    logger.info("Opening headed browser for %s login (Persistent Profile: %s).", platform, profile_dir)
    logger.info("Please log in manually inside the browser window.")
    logger.info("The session will be saved automatically into the profile folder.")
    logger.info("After logging in, simply close the browser window.")

    # Try to find system chrome
    chrome_path = None
    paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for p_test in paths:
        if Path(p_test).exists():
            chrome_path = p_test
            break

    try:
        # Create profile dir if it doesn't exist
        profile_dir.mkdir(parents=True, exist_ok=True)

        with sync_playwright() as p:
            # We use launch_persistent_context to manage the profile folder directly
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir.resolve()),
                executable_path=chrome_path,
                headless=False,
                args=[
                    "--start-maximized",
                    "--disable-blink-features=AutomationControlled",
                ],
                viewport=None, # Use the actual window size
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                no_viewport=True,
            )
            page = context.new_page()
            page.goto(url, wait_until="networkidle")

            # The browser stays open until the user closes it manually.
            while True:
                if page.is_closed():
                    break
                # Backup storage state (not strictly needed but good for migration)
                try:
                    state_file = Path(DATA_DIR) / f"{platform}_storage_state.json"
                    context.storage_state(path=str(state_file))
                except Exception:
                    pass
                time.sleep(2)
            
            context.close()
            return True

    except Exception as e:
        logger.error("Failed to launch login browser: %s", e)
        return False

def has_valid_session(platform: str) -> bool:
    """Check whether a stored profile directory exists and contains data."""
    platform = platform.lower()
    path = PROFILE_DIR_MAP.get(platform)
    if not path:
        return False
    # Check if the folder exists and has at least some content (Default folder)
    return Path(path).exists() and len(os.listdir(path)) > 0

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    plat = sys.argv[1] if len(sys.argv) > 1 else "facebook"
    print(f"\n🔐 Opening {plat.title()} login browser...\n")
    success = open_login_browser(plat)
    if success:
        print(f"\n✅ {plat.title()} session saved successfully!")
    else:
        print(f"\n❌ Failed to save {plat.title()} session.")
