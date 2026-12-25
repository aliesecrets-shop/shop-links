"""Facebook Group posting through a visible Chrome window that reuses the saved Facebook login profile.

Facebook has no API for groups, so this drives the real group page: open the composer, type the text, press Post.
It runs only for posts the engine already vetted (site live, gate passed, live mode). Failure rules:
  - anything that fails before the Post button is pressed is a plain, retryable SendError
  - Post pressed but the dialog never closed -> SendError(uncertain=True): never retried, so it cannot double-post
  - login expired / profile missing -> SendError(config=True)
Set AUTOPILOT_GROUP_NO_SUBMIT=1 to type the text and stop before pressing Post (used for testing).
Screenshots of every run are kept in data/group_debug (local, not committed).
"""

import os
import re
import threading
import time
from pathlib import Path

from . import settings as S
from .channels import SendError, scrub

_lock = threading.Lock()
GROUP_RX = re.compile(r"^https://www\.facebook\.com/groups/[\w.-]+/?$")
CHROME_PATHS = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]

COMPOSER_TRIGGER = (
    "xpath=(//div[@data-pagelet='GroupInlineComposer']//div[@role='button'] | "
    "//div[@role='main']//div[@role='button'][not(ancestor::div[@role='article'])])["
    "contains(., 'Write something') or contains(., 'on your mind') or contains(., 'כתוב משהו') or "
    "contains(., 'מה עובר') or contains(., 'Share a thought')]")
DIALOG = 'div[role="dialog"]'
TEXTBOX = f'{DIALOG} div[role="textbox"][contenteditable="true"]'
POST_BUTTON = (f'{DIALOG} [role="button"][aria-label="Post"], {DIALOG} [role="button"][aria-label="פרסם"], '
               f'{DIALOG} [role="button"][aria-label="Publish"]')


def _chrome():
    return next((p for p in CHROME_PATHS if Path(p).exists()), None)


def _shot(page, name):
    try:
        d = S.DATA / "group_debug"
        d.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(d / f"{int(time.time())}-{name}.png"))
    except Exception:
        pass


def _visible(page, selector, timeout=15000):
    loc = page.locator(selector)
    try:
        loc.first.wait_for(state="visible", timeout=timeout)
    except Exception:
        return None
    for i in range(loc.count()):
        if loc.nth(i).is_visible():
            return loc.nth(i)
    return None


def _type(page, box, text):
    box.click()
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line:
            page.keyboard.insert_text(line)
        if i < len(lines) - 1:
            page.keyboard.press("Enter")


def send(post: dict, cfg: dict) -> str:
    group = (cfg.get("facebook_group_url") or "").strip()
    if not GROUP_RX.match(group):
        raise SendError("facebook_group_url must look like https://www.facebook.com/groups/<name>", config=True)
    profile = S.DATA / "fb_profile"
    if not profile.exists() or not any(profile.iterdir()):
        raise SendError("No saved Facebook login. Run: python session_manager.py facebook", config=True)
    try:
        from playwright.sync_api import Error as PWError
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SendError("Playwright is not installed (pip install playwright)", config=True)
    if not _lock.acquire(blocking=False):
        raise SendError("another browser post is running")
    pressed = False
    try:
        with sync_playwright() as p:
            try:
                ctx = p.chromium.launch_persistent_context(
                    user_data_dir=str(profile), executable_path=_chrome(), headless=False,
                    viewport={"width": 1280, "height": 900}, args=["--no-first-run"])
            except PWError as e:
                raise SendError("could not start the browser (is the Facebook profile open elsewhere?): " + scrub(e))
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto(group, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(6000)
                if "/login" in page.url or page.locator('input[name="pass"]').count():
                    _shot(page, "login")
                    raise SendError("Facebook login expired. Run: python session_manager.py facebook", config=True)
                trigger = _visible(page, COMPOSER_TRIGGER, 20000)
                if not trigger:
                    _shot(page, "no-composer")
                    raise SendError("group composer not found (not a member, or Facebook changed its layout)")
                trigger.click()
                box = _visible(page, TEXTBOX, 15000)
                if not box:
                    _shot(page, "no-textbox")
                    raise SendError("post text box did not open")
                _type(page, box, post["text"])
                page.wait_for_timeout(4000)                      # let the link preview load
                _shot(page, "typed")
                if os.environ.get("AUTOPILOT_GROUP_NO_SUBMIT") == "1":
                    raise SendError("test mode: stopped before pressing Post")
                btn = _visible(page, POST_BUTTON, 10000)
                if not btn:
                    _shot(page, "no-post-button")
                    raise SendError("Post button not found")
                pressed = True
                btn.click()
                try:
                    page.locator(DIALOG).first.wait_for(state="hidden", timeout=45000)
                except Exception:
                    _shot(page, "unconfirmed")
                    raise SendError("Post was pressed but not confirmed; check the group before retrying", uncertain=True)
                page.wait_for_timeout(3000)
                _shot(page, "done")
                return f"browser-{int(time.time())}"
            except PWError as e:
                _shot(page, "error")
                raise SendError(("Post was pressed but the browser failed: " if pressed else "browser error: ") + scrub(e),
                                uncertain=pressed)
            finally:
                ctx.close()
    finally:
        _lock.release()
