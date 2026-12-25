"""
automation_engine.py — Stealth browser automation for Facebook & Instagram posting,
plus the main orchestration cycle that ties everything together.

CSS selectors are stored in SELECTORS dicts at the top for easy maintenance.
"""

import asyncio
import logging
import os
import random
import sys
import time
from pathlib import Path
from typing import Optional

from playwright.sync_api import sync_playwright

from config import (
    FB_STORAGE_STATE,
    IG_STORAGE_STATE,
    FB_PROFILE_DIR,
    IG_PROFILE_DIR,
    get_setting,
    load_settings,
)
from db_manager import get_unposted_products, log_post
from aliexpress_fetcher import fetch_trending_products
from telegram_poster import post_to_telegram
from github_uploader import update_github_pages
from video_fetcher import get_product_video
from video_formatter import format_for_shorts
from youtube_poster import post_to_youtube
from utils import translate_text, format_price, contains_hebrew, format_caption

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════════════════
# Configurable CSS Selectors — UPDATE THESE if Meta changes their HTML structure
# ═══════════════════════════════════════════════════════════════════════════════

FB_SELECTORS = {
    # Highly specific XPath for the main 'Create Post' button at the top of the feed.
    # We explicitly exclude any buttons that are inside a post (article) to avoid the "post-as-comment" bug.
    "create_post_trigger": (
        "xpath=(//div[@data-pagelet='Composer']//div[@role='button'] | "
        "//div[@data-pagelet='GroupInlineComposer']//div[@role='button'] | "
        "//div[@role='main']//div[@role='button'][not(ancestor::div[@role='article'])])["
        "contains(., 'on your mind') or contains(., 'Write something') or contains(., 'מה עובר') or "
        "contains(., 'כתוב משהו') or contains(., 'Share a thought') or @aria-label='Create a post']"
    ),
    # The photo/video button inside the post creation dialog
    "photo_video_btn": (
        'xpath=//div[@role="dialog"]//div[@aria-label="Photo/video" or @aria-label="תמונה/סרטון" or '
        'contains(., "Photo/video") or contains(., "תמונה/סרטון") or @aria-label="Add photos/videos"]'
    ),
    
    # File input for image upload
    "file_input": 'xpath=//input[@type="file" and (contains(@accept, "image") or contains(@accept, "video"))]',
    
    # The text area inside the post creation dialog
    "post_text_area": (
        'xpath=//div[@role="dialog"]//div[@contenteditable="true"]['
        'not(ancestor::div[@aria-label="Background Colors"]) and '
        '(@role="textbox" or @data-lexical-editor="true" or contains(@aria-label, "mind") or contains(@aria-label, "Write"))]'
    ),
    
    # The Post / Submit / Next button
    "submit_btn": (
        'xpath=//div[@role="dialog"]//div[@role="button" or @type="submit"]['
        'not(@aria-label="Close") and not(contains(., "audience")) and not(contains(., "קהל")) and '
        'not(contains(., "Privacy")) and not(contains(., "פרטיות")) and not(contains(., "settings")) and ('
        '@aria-label="Post" or @aria-label="Share" or @aria-label="פרסם" or @aria-label="Next" or @aria-label="המשך" or @aria-label="Done" or @aria-label="בוצע" or '
        'contains(., "Post") or contains(., "Next") or contains(., "Done") or contains(., "פרסם") or contains(., "המשך") or contains(., "בוצע"))]'
    ),
    
    # Close button (in case of popup overlays)
    "close_popup": 'div[aria-label="Close"], div[aria-label="סגור"], [aria-label="Not now"]',
}

IG_SELECTORS = {
    # The Create / New Post button in the sidebar (Updated with user's XPath)
    "create_btn": "xpath=//*[name()='svg' and @aria-label='New post']/ancestor::*[self::a or @role='button']",
    
    # Sub-menu "Post" button (Updated with user's XPath)
    "post_submenu_btn": "xpath=//a[.//div/div/div/div/div/div/span/span][1]",
    
    # Select from computer button on the create dialog (Updated with user's XPath)
    "select_file_btn": "xpath=//button[contains(text(),'Select from computer')]",
    
    # File input for image upload
    "file_input": 'input[type="file"][accept*="image"]',
    
    # Next button (Updated with user's XPath)
    "next_btn": "xpath=//div[text()='Next' and @role='button']",
    
    # Caption text area (Updated with user's XPath)
    "caption_area": "xpath=//div[@aria-label='Write a caption...' and @contenteditable='true']",
    
    # Share button (Updated with user's XPath)
    "share_btn": "xpath=//div[text()='Share' and @role='button']",
    
    # Close button for popups
    "close_popup": '[aria-label="Close"], [aria-label="Discard"], [aria-label="סגור"]',
}

# ═══════════════════════════════════════════════════════════════════════════════
# Human-like helpers
# ═══════════════════════════════════════════════════════════════════════════════

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def _get_chrome_path() -> Optional[str]:
    """Try to find the actual Chrome executable on Windows."""
    paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for p in paths:
        if Path(p).exists():
            return p
    return None


def _human_delay(min_s: float = 0.5, max_s: float = 1.5):
    """Sleep for a short duration. Scaled down globally for faster execution."""
    time.sleep(random.uniform(min_s / 2.5, max_s / 2.5))


def _human_type(page, selector: str, text: str):
    """Type text fast."""
    for char in text:
        page.type(selector, char, delay=random.randint(5, 20))


def _download_temp_image(url: str) -> Optional[str]:
    """Download image to a unique temp file."""
    if not url: return None
    from utils import download_image
    return download_image(url)


def _cleanup_temp_image(path: str):
    """Delete a temporary image file."""
    if path and os.path.exists(path):
        try:
            os.remove(path)
            logger.info(f"Cleaned up temp image: {path}")
        except Exception as e:
            logger.warning(f"Failed to delete temp image {path}: {e}")


def _dismiss_fb_popups(page):
    """Dismiss any Facebook popups (e.g. 'Add phone number', 'Turn on notifications') by clicking 'Not now'."""
    dismiss_labels = ["Not now", "Not Now", "לא עכשיו", "Skip", "דלג", "Close", "סגור"]
    for label in dismiss_labels:
        try:
            btn = page.locator(f'div[role="button"]:has-text("{label}"), button:has-text("{label}"), a:has-text("{label}"), [aria-label="{label}"]').first
            if btn.is_visible(timeout=2000):
                logger.info(f"Dismissing popup by clicking '{label}'")
                btn.click()
                time.sleep(1)
                return True
        except:
            continue
    return False

def _find_fb_submit_button(page):
    """Find the best submission button using visual signature (Blue/Primary) and strict skip terms."""
    js_selector = """
    () => {
        // Find visible dialogs or fallback to body
        const dialogs = Array.from(document.querySelectorAll('div[role="dialog"]'));
        const visibleDialogs = dialogs.filter(d => d.offsetParent !== null);
        const containers = visibleDialogs.length > 0 ? visibleDialogs : [document.body];
        let btns = [];
        containers.forEach(c => {
            btns = btns.concat(Array.from(c.querySelectorAll('div[role="button"], button')));
        });
        
        const finalLabels = ["post", "publish", "פרסם", "done", "בוצע", "share", "שתף"];
        const nextLabels = ["next", "הבא", "המשך"];
        
        let bestBtn = null;
        let highestScore = -10000;
        
        btns.forEach(b => {
             if (!b.offsetParent) return;
             const text = (b.innerText || "").trim().toLowerCase();
             const label = (b.getAttribute('aria-label') || "").trim().toLowerCase();
             
             // 1. ABSOLUTE SKIP: Popups
             if (b.getAttribute('aria-haspopup') === 'true') return;
             
             // 2. STRICT: Only match buttons whose FULL text is exactly one of our labels
             //    This prevents 'More post options', 'Remove post attachment' etc from matching
             let score = 0;
             
             if (finalLabels.includes(text) || finalLabels.includes(label)) score += 5000;
             else if (nextLabels.includes(text) || nextLabels.includes(label)) score += 500;
             
             // Require exact match - no substring matching
             if (score === 0) return;
             
             // 3. VISUAL SIGNATURE (Primary buttons are usually blue)
             const style = window.getComputedStyle(b);
             const bg = style.backgroundColor;
             const isBlue = bg.includes('rgb(0,') || bg.includes('rgb(24,') || bg.includes('rgb(45,');
             const isWhiteText = style.color === 'rgb(255, 255, 255)' || style.color === 'rgba(255, 255, 255, 1)';
             
             if (isBlue) score += 1000;
             if (isWhiteText) score += 500;
             
             // 4. POSITION (Bottom-most)
             const rect = b.getBoundingClientRect();
             score += (rect.top / 2);
             
             if (score > highestScore) {
                 highestScore = score;
                 bestBtn = b;
             }
        });
        return bestBtn;
    }
    """
    try:
        handle = page.evaluate_handle(js_selector)
        el = handle.as_element()
        if el: return el
    except Exception as e:
        logger.error("JS blue-button finder failed: %s", e)
    return None


def _copy_image_to_clipboard(image_path: str):
    """Copy an image file to the Windows clipboard using PowerShell."""
    abs_path = str(Path(image_path).resolve())
    
    # Method 1: Set-Clipboard -Path (Most robust on modern Windows/PS 5.1+)
    # This avoids loading WinForms assemblies which strictly require -Sta mode
    cmd = ["powershell", "-WindowStyle", "Hidden", "-Command", f"Set-Clipboard -Path '{abs_path}'"]
    
    import subprocess
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=10)
        logger.info("Image copied to clipboard successfully (Set-Clipboard).")
        return True
    except Exception as e:
        logger.error("Failed to copy image to clipboard: %s", e)
        return False


def _copy_text_to_clipboard(text: str):
    """Copy text to the Windows clipboard using PowerShell (Set-Clipboard)."""
    try:
        import base64
        encoded_text = base64.b64encode(text.encode('utf-16-le')).decode('utf-8')
        ps_cmd = f"$text = [System.Text.Encoding]::Unicode.GetString([System.Convert]::FromBase64String('{encoded_text}')); Set-Clipboard -Value $text"
        
        import subprocess
        subprocess.run(["powershell", "-Command", ps_cmd], check=True, capture_output=True, timeout=5)
        return True
    except Exception as e:
        logger.error("Text copy failed: %s", e)
        return False


def _find_visible_element(page, selector: str, timeout: int = 3000):
    """Finds the first visible element matching the selector."""
    locator = page.locator(selector)
    try:
        # Wait for at least one to exist
        locator.first.wait_for(state="attached", timeout=timeout)
        count = locator.count()
        for i in range(count):
            el = locator.nth(i)
            if el.is_visible():
                return el
    except Exception:
        pass
    return None


def _human_click(page, selector: str, timeout: int = 10000):
    """Click an element with slight mouse movement randomization."""
    el = page.locator(selector).first
    el.wait_for(state="visible", timeout=timeout)
    box = el.bounding_box()
    if box:
        # Add slight randomness to click position
        x = box["x"] + box["width"] * random.uniform(0.3, 0.7)
        y = box["y"] + box["height"] * random.uniform(0.3, 0.7)
        page.mouse.move(x, y, steps=random.randint(5, 15))
        _human_delay(0.2, 0.5)
        page.mouse.click(x, y)
    else:
        el.click()
    _human_delay(1.0, 2.5)


def _format_post_caption(product, lang: str = "he", platform: str = "telegram"):
    """Build a social-media-ready caption with catchy phrases and hashtags."""
    settings = load_settings()
    
    # Priority 1: Language-specific template
    custom_template = settings.get("caption_template_en" if lang == "en" else "caption_template")
    
    if not custom_template:
        custom_template = settings.get("caption_template") or settings.get("caption_template_en")
    
    if not custom_template:
        custom_template = "{emoji} {title}\n💰 {price}\n🔗 {link}"

    # Prepare product data — use original title as-is to avoid robotic translations
    original_title = product.get("title", "Check this out!")
    title = original_title
    
    # Translate title to match the target language
    if lang == "he" and not contains_hebrew(original_title):
        # Title is in English but we need Hebrew (Telegram / Facebook Group)
        title = translate_text(original_title, source="en", target="he")
    elif lang == "en" and contains_hebrew(original_title):
        # Title is in Hebrew but we need English (Facebook Page / Instagram)
        title = translate_text(original_title, source="he", target="en")

    # Native catchy phrases per language
    import random
    
    if lang == "he":
        catchy_phrases = [
            "פינוק שווה! ✨",
            "מוצר חובה! 🔥",
            "איכות מעולה מ-AliExpress 👌",
            "אל תפספסו את הדיל הזה! 📢",
            "מתנה מושלמת לכם או למישהו שאתם אוהבים 🎁",
            "שדרגו את החיים! 🚀",
            "תתפסו לפני שנגמר! ⏰",
            "מחיר מטורף! 💰",
            "הזמנתי ואני ממליצ/ה בחום! 🌟",
            "שווה כל שקל! 💎",
        ]
    else:
        catchy_phrases = [
            "Treat yourself to something special! ✨",
            "This is a must-have find! 🔥",
            "Quality you can trust on AliExpress 👌",
            "Don't miss out on this amazing deal! 📢",
            "The perfect gift for yourself or others 🎁",
            "Upgrade your lifestyle with this! 🚀",
            "Grab it before it's gone! ⏰",
        ]
    catchy = random.choice(catchy_phrases)
    
    # Platform & language specific hashtags
    hashtags = ""
    if "facebook" in platform.lower():
        if lang == "he":
            hashtags = "\n\n#עלי_אקספרס #דילים #קניות #מציאות #שווהלקנות #AliExpress"
        else:
            hashtags = "\n\n#AliExpress #Deals #Shopping #OnlineShopping #SmartBuy"
    elif "instagram" in platform.lower():
        hashtags = "\n\n#aliexpress #deals #shopping #finds #musthave #trending #gadgets"

    is_hebrew = lang == "he"
    
    # Platform-specific link handling:
    # - Instagram: "Link in Bio!" (no clickable links in captions)
    # - Facebook Page (English): affiliate link only (storefront link omitted)
    # - Facebook Group (Hebrew) & Telegram: both affiliate link and storefront link
    if "instagram" in platform.lower():
        link_str = "Link in Bio!"
    else:
        link_str = product.get("affiliate_link", "")

    final_params = {
        "title": title,
        "price": format_price(product.get("price"), is_hebrew),
        "original_price": format_price(product.get("original_price"), is_hebrew),
        "discount": product.get("discount", ""),
        "link": link_str,
        "emoji": product.get("emoji", "🚀"),
        "code": product.get("id", "")
    }
    
    try:
        caption = custom_template.format(**final_params)
    except Exception as e:
        logger.warning(f"Template format failed: {e}. Using fallback.")
        caption = f"{final_params['emoji']} {final_params['title']}\n\nPrice: {final_params['price']}\nLink: {final_params['link']}"
    
    # In English (Facebook Page), keep the affiliate link but omit the storefront link
    if platform.lower() == "facebook_page":
        clean_lines = [line for line in caption.split("\n") if "github.io" not in line and "shop-links" not in line]
        caption = "\n".join(clean_lines).strip()

    # Combine everything
    final_caption = f"{caption}\n\n{catchy}{hashtags}"
    return final_caption.strip()


def _apply_stealth(context):
    """Add stealth scripts to avoid bot detection."""
    try:
        from playwright_stealth import stealth_sync
        # Apply stealth to each new page
        context.on("page", lambda page: stealth_sync(page))
    except ImportError:
        logger.warning("playwright-stealth not installed, skipping stealth mode.")


# ═══════════════════════════════════════════════════════════════════════════════
# Facebook Posting
# ═══════════════════════════════════════════════════════════════════════════════

def _execute_fb_post(page, target_url: str, caption: str, image_path: str):
    """Core logic to post to Facebook using the Universal Paste method."""
    logger.info("Navigating to Facebook target: %s", target_url)
    page.goto(target_url, wait_until="load")
    page.bring_to_front() # Ensure window is active for paste
    
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    
    # Aggressive scroll and wait
    page.evaluate("window.scrollTo(0, 0)")
    _human_delay(8, 12)
    
    page.screenshot(path="fb_step_1_navigated.png")

    logger.info("Opening create post dialog...")
    try:
        trigger = _find_visible_element(page, FB_SELECTORS["create_post_trigger"])
        if trigger:
            trigger.scroll_into_view_if_needed()
            _human_delay(2, 3)
            trigger.evaluate("el => el.click()") # JS click is more reliable
        else:
            logger.warning("Visible trigger not found, trying keyboard 'c' shortcut...")
            page.keyboard.press("c")
    except Exception as e:
        logger.error("Failed to open dialog: %s. Trying 'c' shortcut...", e)
        page.keyboard.press("c")
    
    _human_delay(8, 12) # Wait for dialog
    page.screenshot(path="fb_step_3_dialog_opened.png")

    logger.info("Universal Paste Flow: Image then Caption...")
    
    # 1. Focus the composer area aggressively
    try:
        text_box = _find_visible_element(page, FB_SELECTORS["post_text_area"])
        if text_box:
            text_box.scroll_into_view_if_needed()
            text_box.click(delay=500)
            text_box.evaluate("el => { el.focus(); el.click(); }")
        else:
            page.mouse.click(500, 400) 
            time.sleep(1)
            page.keyboard.press("Tab")
    except Exception as e:
        logger.warning("Focus attempt failed: %s", e)
        page.keyboard.press("Tab")

    time.sleep(1)
    
    # 2. Paste Image
    if _copy_image_to_clipboard(image_path):
        text_box = _find_visible_element(page, FB_SELECTORS["post_text_area"])
        if text_box:
            text_box.evaluate("el => el.focus()")
            time.sleep(1)
            logger.info("Pasting Image (Ctrl+V)...")
            page.keyboard.down("Control")
            page.keyboard.press("v")
            page.keyboard.up("Control")
            time.sleep(2) # Sped up from 5

    # 3. Paste Caption (skip re-focus — text area stays focused, and re-finding it is slow during image upload)
    if _copy_text_to_clipboard(caption):
        logger.info("Pasting Caption (Ctrl+V)...")
        page.keyboard.down("Control")
        page.keyboard.press("v")
        page.keyboard.up("Control")
        time.sleep(1) # Sped up from 3
    else:
        logger.error("Failed to copy caption.")

    page.screenshot(path="fb_step_4_final_state.png")

    logger.info("Ultimate Post Finisher (Visual Signature + Persistence)...")
    
    # 1. Clear any accidental popups first
    try:
        if page.locator('div[role="dialog"] div[aria-label="Close"]').first.is_visible(timeout=1000):
            page.locator('div[role="dialog"] div[aria-label="Close"]').first.click()
            _human_delay(2, 3)
    except: pass

    # TARGET_BUTTONS expansion
    TARGET_BUTTONS = ["post", "publish", "פרסם", "share", "שתף", "done", "בוצע", "next", "הבא", "המשך"]

    for attempt in range(25): # Increased attempts for multi-step
        try:
            page.bring_to_front()
            
            # 1.5 Clear "Add to your post" or sub-menus with a Back button
            try:
                # Check for "Add to your post" dialog to be safe
                add_to_post = page.locator('text="Add to your post", text="הוסף לפוסט"').first
                back_btn = page.locator('div[role="dialog"] [aria-label="Back"], div[role="dialog"] [aria-label="חזור"], div[role="dialog"] [aria-label="Back to previous"], [aria-label="חזור לפוסט"]').first
                
                if add_to_post.is_visible(timeout=500) or back_btn.is_visible(timeout=500):
                    logger.info("Found sub-menu (Add to your post) Back button, clicking to return to main dialog.")
                    back_btn.click()
                    _human_delay(2, 3)
            except: pass
            btn = _find_fb_submit_button(page)
            
            # 1. Error Detection (Pre-click)
            error_indicators = page.locator('text="Something went wrong", text="Could not post", text="משהו השתבש", text="לא ניתן לפרסם", text="Community Standards"').first
            if error_indicators.is_visible(timeout=500):
                msg = error_indicators.inner_text()
                logger.error("Facebook Error Detected: %s", msg)
                page.screenshot(path=f"logs/fb_error_{int(time.time())}.png")
                return False

            if btn:
                label = (btn.get_attribute("aria-label") or btn.inner_text() or "Button").strip()
                logger.info("Finisher Attempt %d: Found '%s'", attempt + 1, label)
                
                # Take pre-click screenshot
                page.screenshot(path=f"logs/fb_pre_click_{attempt}_{int(time.time())}.png")

                # Use JS click to bypass overlays
                page.evaluate("el => el.click()", btn)
                
                # Logic for "Next" vs "Post" / "Publish"
                is_next = any(x in label.lower() for x in ["next", "הבא", "המשך"])
                is_final = any(x in label.lower() for x in ["post", "publish", "פרסם", "share", "שתף", "done", "בוצע"])
                
                if is_final:
                    logger.info("Final 'Post' button clicked. Waiting for Facebook to process...")
                    time.sleep(10) # Wait for Facebook to actually publish
                    
                    # Dismiss any popups (e.g. "Add phone number") 
                    _dismiss_fb_popups(page)
                    
                    # 2. Success Indicator Detection (Toasts / Popups)
                    success_indicators = page.locator('text="Post Published", text="Your post is now on Facebook", text="הפוסט פורסם", text="הפוסט שלך פורסם"').first
                    if success_indicators.is_visible(timeout=10000):
                        logger.info("✓ Success indicator found: %s", success_indicators.inner_text())
                        page.screenshot(path=f"logs/fb_success_toast_{int(time.time())}.png")
                        _dismiss_fb_popups(page)
                        return True

                    # 3. Dialog Closure Detection
                    try:
                        page.locator('div[role="dialog"]').first.wait_for(state="hidden", timeout=5000)
                        dialog_visible = False
                    except:
                        dialog_visible = page.locator('div[role="dialog"]:visible').count() > 0

                    if not dialog_visible:
                        logger.info("✓ Dialog closed after final click. Assuming success.")
                        page.screenshot(path=f"logs/fb_success_closed_{int(time.time())}.png")
                        _dismiss_fb_popups(page)
                        return True 
                elif is_next:
                    logger.info("Clicked 'Next'. Transitioning to final screen...")
                    _human_delay(5, 8)
                else:
                    _human_delay(5, 10) 
            else:
                # No button found, did the dialog just close?
                try:
                    page.locator('div[role="dialog"]').first.wait_for(state="hidden", timeout=8000)
                    dialog_visible = False
                except:
                    dialog_visible = page.locator('div[role="dialog"]:visible').count() > 0

                if not dialog_visible:
                    logger.info("✓ Dialog is gone and no button found (Possible Success or accidental closure).")
                    page.screenshot(path=f"logs/fb_success_gone_{int(time.time())}.png")
                    # If it's a Page, we usually expect a "Post" button on a second screen.
                    # If it's a Group, the dialog might just disappear.
                    return True
                
                # Check for "Posting..." spinner
                if page.locator('text="Posting"').first.is_visible(timeout=1000) or \
                   page.locator('text="מפרסם"').first.is_visible(timeout=1000):
                    logger.info("Facebook is still 'Posting...'. Waiting...")
                    _human_delay(15, 20)
                    continue

                logger.info("Dialog still visible but no button found. Waiting...")
                _human_delay(5, 8)
        except Exception as e:
            logger.warning("Persistence attempt failed: %s", e)
            _human_delay(3, 5)
            
    return False
            
    # Success buffer: wait a few more seconds to be 100% sure
    logger.info("Execution finished. Buffering before session close...")
    _human_delay(10, 15)
            
    # 2. FINAL check: Close everything
    try:
        for _ in range(3):
            if page.locator('div[role="dialog"]').first.is_visible(timeout=1000):
                page.keyboard.press("Escape")
                _human_delay(1, 2)
    except: pass
    
    # Final 'Hail Mary' shortcut
    try:
        if page.locator('div[role="dialog"]').first.is_visible(timeout=2000):
            logger.warning("Dialog still visible after clicks, trying Ctrl+Enter shortcut.")
            page.keyboard.down("Control")
            page.keyboard.press("Enter")
            page.keyboard.up("Control")
            _human_delay(10, 15)
    except: pass


def post_to_facebook(product: dict) -> dict:
    """Post product to Facebook Page (English/USD) & Group (Hebrew/NIS) in separate browser instances."""
    from session_manager import has_valid_session
    if not has_valid_session("facebook"):
        return {"success": False, "error": "Facebook session (profile) not found."}

    image_path = product.get("image_path")
    if not image_path or not Path(image_path).exists():
        return {"success": False, "error": f"Image not found: {image_path}"}

    eng_caption = _format_post_caption(product, lang="en", platform="facebook_page")
    heb_caption = _format_post_caption(product, lang="he", platform="facebook_group")
    
    # English caption contains the affiliate link.
    # Hebrew caption contains both the affiliate link and storefront link.
    
    profile_dir = FB_PROFILE_DIR.resolve()
    chrome_path = _get_chrome_path()

    # 1. Post to English Page (USD)
    logger.info("Starting English Page post session...")
    page_success = False
    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                executable_path=chrome_path,
                headless=get_setting("headless_mode"),
                args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
                viewport=None,
                user_agent=USER_AGENT,
            )
            _apply_stealth(context)
            page = context.new_page()
            page_success = _execute_fb_post(page, "https://www.facebook.com/aliShopsecrets", eng_caption, image_path)
            # Wait for and dismiss any post-publish popups (e.g. "Speak With People Directly")
            time.sleep(3)
            _dismiss_fb_popups(page)
            context.close()
    except Exception as e:
        logger.error("Failed to post to English Page: %s", e)

    _human_delay(10, 15)  # Longer delay between site switches

    # 2. Post to Hebrew Group (NIS)
    logger.info("Starting Hebrew Group post session...")
    group_success = False
    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                executable_path=chrome_path,
                headless=get_setting("headless_mode"),
                args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
                viewport=None,
                user_agent=USER_AGENT,
            )
            _apply_stealth(context)
            page = context.new_page()
            group_success = _execute_fb_post(page, "https://www.facebook.com/groups/shoppsecrets", heb_caption, image_path)
            # Wait for and dismiss any post-publish popups
            time.sleep(3)
            _dismiss_fb_popups(page)
            context.close()
    except Exception as e:
        logger.error("Failed to post to Hebrew Group: %s", e)

    logger.info("✓ Facebook multi-post attempt completed.")
    if not page_success and not group_success:
        return {"success": False, "error": "Failed to post to both Page and Group."}
    return {"success": True, "page": page_success, "group": group_success}


# ═══════════════════════════════════════════════════════════════════════════════
# Instagram Posting
# ═══════════════════════════════════════════════════════════════════════════════

def post_to_instagram(product: dict, caption: str = None) -> dict:
    """Post a product to Instagram."""
    from session_manager import has_valid_session
    if not has_valid_session("instagram"):
        return {"success": False, "error": "Instagram session not found."}

    image_path = product.get("image_path")
    if not image_path or not Path(image_path).exists():
        return {"success": False, "error": f"Image not found: {image_path}"}

    if not caption:
        caption = _format_post_caption(product, lang="en", platform="instagram") # Default to Eng for IG per keystone
    abs_image_path = str(Path(image_path).resolve())

    try:
        with sync_playwright() as p:
            profile_dir = IG_PROFILE_DIR.resolve()
            chrome_path = _get_chrome_path()

            context = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                executable_path=chrome_path,
                headless=get_setting("headless_mode"),
                args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
                viewport=None,
                user_agent=USER_AGENT,
            )
            _apply_stealth(context)
            page = context.new_page()

            logger.info("Navigating to Instagram...")
            page.goto("https://www.instagram.com/", wait_until="load", timeout=60000)
            time.sleep(5)

            # Dismiss initial popups
            try:
                page.locator(IG_SELECTORS["close_popup"]).first.click(timeout=3000)
                time.sleep(2)
            except Exception:
                pass

            logger.info("Step 1: Clicking Create button...")
            page.screenshot(path="ig_step_1_before_create.png")
            create_btn = page.locator(IG_SELECTORS["create_btn"]).first
            create_btn.click(timeout=10000)
            time.sleep(3)
            
            # Step 2: Handle submenu
            logger.info("Step 2: Clicking Post submenu item...")
            try:
                post_btn = page.locator(IG_SELECTORS["post_submenu_btn"]).first
                if post_btn.is_visible(timeout=5000):
                    post_btn.click()
                    time.sleep(3)
            except Exception as e:
                logger.warning("Submenu 'Post' button not handled: %s. Might already be on upload screen.", e)

            page.screenshot(path="ig_step_2_upload_screen.png")

            # Step 3: Select from computer
            logger.info("Step 3: Uploading image via file chooser...")
            try:
                with page.expect_file_chooser(timeout=10000) as fc_info:
                    page.locator(IG_SELECTORS["select_file_btn"]).first.click()
                file_chooser = fc_info.value
                file_chooser.set_files(abs_image_path)
                logger.info("Image uploaded successfully.")
                time.sleep(5)
            except Exception as e:
                logger.warning("File chooser failed: %s. Trying direct paste fallback.", e)
                if _copy_image_to_clipboard(image_path):
                    page.keyboard.down("Control")
                    page.keyboard.press("v")
                    page.keyboard.up("Control")
                    time.sleep(8)

            page.screenshot(path="ig_step_3_image_selected.png")

            # Step 4: Click Next twice
            for i in range(2):
                logger.info(f"Step 4.{i+1}: Clicking Next...")
                try:
                    next_btn = page.locator(IG_SELECTORS["next_btn"]).first
                    next_btn.wait_for(state="visible", timeout=10000)
                    next_btn.click()
                    time.sleep(3)
                except Exception as e:
                    logger.warning(f"Next button failed at step {i+1}: {e}")
                    break

            page.screenshot(path="ig_step_4_caption_screen.png")

            # Step 5: Fill Caption
            logger.info("Step 5: Filling caption...")
            _copy_text_to_clipboard(caption)
            try:
                # Try multiple possible selectors for the caption field
                selectors = [
                    'div[aria-label="Write a caption..."]',
                    'div[aria-label="הוספת כיתוב..."]',
                    'textarea[aria-label="Write a caption..."]',
                    'div[role="textbox"]'
                ]
                found = False
                for sel in selectors:
                    loc = page.locator(sel).first
                    if loc.is_visible(timeout=2000):
                        loc.click()
                        found = True
                        break
                
                if not found:
                    logger.warning("Standard caption selectors failed. Trying generic click...")
                    page.mouse.click(800, 400) # Fallback click in the middle-right area
                
                page.keyboard.press("Control+V")
                time.sleep(3)
            except Exception as e:
                logger.error("Failed to fill caption: %s", e)

            page.screenshot(path="ig_step_5_ready_to_share.png")

            # Step 6: Share
            logger.info("Step 6: Clicking Share...")
            try:
                share_btn = page.locator(IG_SELECTORS["share_btn"]).first
                share_btn.click()
                logger.info("Post shared! Waiting for completion (videos take longer)...")
                # Increased from 12s to 45s to ensure videos finish uploading before browser closes
                time.sleep(45)
            except Exception as e:
                logger.error("Share button failed: %s", e)

            page.screenshot(path="ig_step_6_final.png")
            context.close()
            return {"success": True}

    except Exception as e:
        logger.error("Instagram posting process failed: %s", e)
        return {"success": False, "error": str(e)}


def is_within_active_schedule() -> tuple[bool, str]:
    """Check if current time is within configured active hours and active days (Israel Time)."""
    settings = load_settings()
    active_days = settings.get("active_days", ["sun", "mon", "tue", "wed", "thu", "fri", "sat"])
    start_hour = int(settings.get("active_start_hour", 8))
    end_hour = int(settings.get("active_end_hour", 23))

    from datetime import datetime
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Asia/Jerusalem"))
    except Exception:
        now = datetime.now()
        
    days_map = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    current_day = days_map[now.weekday()]
    
    current_minute_of_day = now.hour * 60 + now.minute
    start_minute_of_day = start_hour * 60
    end_minute_of_day = end_hour * 60

    if current_day not in active_days:
        return False, f"Today ({current_day.upper()}) is disabled in active days list."

    if start_minute_of_day < end_minute_of_day:
        if not (start_minute_of_day <= current_minute_of_day < end_minute_of_day):
            return False, f"Current Israel time ({now.strftime('%H:%M')}) is outside active window ({start_hour:02d}:00 - {end_hour:02d}:00)."
    else:
        # Midnight wrap (e.g. 22:00 to 06:00)
        if not (current_minute_of_day >= start_minute_of_day or current_minute_of_day < end_minute_of_day):
            return False, f"Current Israel time ({now.strftime('%H:%M')}) is outside active window ({start_hour:02d}:00 - {end_hour:02d}:00)."

    return True, "OK"


# ═══════════════════════════════════════════════════════════════════════════════
# Main Orchestrator
# ═══════════════════════════════════════════════════════════════════════════════

def run_automation_cycle(is_manual: bool = False) -> dict:
    """Main fetching and posting cycle. Synchronized across platforms."""
    settings = load_settings()
    
    if not is_manual:
        allowed, reason = is_within_active_schedule()
        if not allowed:
            logger.info("⏸ Cycle skipped: %s", reason)
            return {"status": "skipped", "reason": reason}

    enabled_platforms = settings.get("posting_platforms", ["telegram"])
    products_per_cycle = settings.get("products_per_cycle", 3)

    logger.info("Starting synchronized automation cycle...")
    results = {"fetched": 0, "posted": {}, "errors": {}}
    
    # 1. Scraping (Optional) - Disabled as per user request
    enable_scraping = False # FORCED FALSE: Only use links uploaded via CSV
    if enable_scraping:
        # We fetch more than products_per_cycle to ensure we have fresh content
        from aliexpress_fetcher import fetch_trending_products
        fetched = fetch_trending_products(count=max(products_per_cycle, 10))
        results["fetched"] = len(fetched)
    
    # 2. Get a batch of products to post
    # Priority: Products that have NOT been posted to ANY enabled platform yet
    from db_manager import get_db, Product, PostLog
    db = get_db()
    try:
        # Subquery for product IDs that have any success log
        # Use select() to avoid SAWarning
        from sqlalchemy import select
        posted_ids = select(PostLog.product_id).filter(PostLog.status == "success")
        
        # Products NEVER posted to any platform AND having an image_path
        products_to_post_objs = (
            db.query(Product)
            .filter(~Product.id.in_(posted_ids))
            .filter(Product.image_path != None)
            .order_by(Product.id.desc())
            .limit(products_per_cycle)
            .all()
        )
        
        # If none, just take the newest unposted ones for the selected platforms
        if not products_to_post_objs:
            logger.info("No 'never-posted' products with images. Taking newest unposted.")
            products_to_post_objs = []
            seen = set()
            for plat in enabled_platforms:
                posted_for_plat = select(PostLog.product_id).filter(PostLog.platform == plat, PostLog.status == "success")
                unposted = db.query(Product).filter(
                    ~Product.id.in_(posted_for_plat),
                    Product.image_path != None
                ).order_by(Product.id.desc()).limit(products_per_cycle).all()
                
                for p in unposted:
                    if p.id not in seen:
                        products_to_post_objs.append(p)
                        seen.add(p.id)
                if len(products_to_post_objs) >= products_per_cycle: break
            
            products_to_post_objs = products_to_post_objs[:products_per_cycle]

        # Convert to a stable list of dicts for the cycle
        products_to_post = []
        for p in products_to_post_objs:
            products_to_post.append({
                "id": p.id,
                "title": p.title,
                "price": p.price,
                "original_price": p.original_price,
                "discount": p.discount,
                "image_path": p.image_path,
                "image_url": p.image_url,
                "affiliate_link": p.affiliate_link,
            })
    finally:
        db.close()
    
    if not products_to_post:
        logger.info("No products with images found in database to post.")
        return results

    for product_obj in products_to_post:
        # product_obj is a dict, use dict access
        product_dict = {
            "id": product_obj["id"],
            "title": product_obj["title"],
            "price": product_obj["price"],
            "original_price": product_obj["original_price"],
            "discount": product_obj["discount"],
            "image_path": product_obj["image_path"],
            "image_url": product_obj["image_url"],
            "affiliate_link": product_obj["affiliate_link"],
        }
        
        logger.info("--- Processing Product: %s ---", product_dict["title"])
        
        for platform in enabled_platforms:
            if platform not in results["posted"]: results["posted"][platform] = 0
            if platform not in results["errors"]: results["errors"][platform] = 0
            
            try:
                # Apply Keystone Language Rules
                # Page/Instagram: English, Group/Telegram: Hebrew
                if platform == "telegram":
                    logger.info("Starting Telegram post session...")
                    caption = _format_post_caption(product_dict, lang="he", platform="telegram")
                    result = post_to_telegram(product_dict, caption=caption)
                    if result["success"]:
                        log_post(product_obj["id"], platform, status="success")
                        results["posted"][platform] += 1
                    else:
                        error = result.get("error", "Unknown error")
                        log_post(product_obj["id"], platform, status="failed", error_msg=error)
                        results["errors"][platform] += 1
                elif platform == "facebook":
                    # post_to_facebook handles English Page (USD) and Hebrew Group (NIS)
                    result = post_to_facebook(product_dict)
                    if result.get("page"):
                        log_post(product_obj["id"], "facebook_page", status="success")
                        results["posted"][platform] += 1
                    elif "page" in result:  # explicitly failed
                        log_post(product_obj["id"], "facebook_page", status="failed", error_msg=result.get("error"))

                    if result.get("group"):
                        log_post(product_obj["id"], "facebook_group", status="success")
                        results["posted"][platform] += 1
                    elif "group" in result:  # explicitly failed
                        log_post(product_obj["id"], "facebook_group", status="failed", error_msg=result.get("error"))

                    if not result["success"]:
                        results["errors"][platform] += 1
                elif platform == "instagram":
                    logger.info("Starting Instagram post session...")
                    caption = _format_post_caption(product_dict, lang="en", platform="instagram")
                    
                    vid_path = f"temp_images/video_{product_obj['id']}.mp4"
                    vid_path_shorts = f"temp_images/video_shorts_{product_obj['id']}.mp4"
                    
                    logger.info("Attempting to fetch video for Instagram Reel...")
                    # Fetch and format if we haven't already
                    video_ready = False
                    if os.path.exists(vid_path_shorts):
                        video_ready = True
                    elif get_product_video(product_dict["affiliate_link"], vid_path):
                        if format_for_shorts(vid_path, vid_path_shorts):
                            video_ready = True

                    if video_ready:
                        old_image_path = product_dict.get("image_path")
                        product_dict["image_path"] = vid_path_shorts
                        result = post_to_instagram(product_dict, caption=caption)
                        product_dict["image_path"] = old_image_path
                    else:
                        logger.info("No video found, falling back to standard image post.")
                        result = post_to_instagram(product_dict, caption=caption)
                        
                    if result["success"]:
                        log_post(product_obj["id"], platform, status="success")
                        results["posted"][platform] += 1
                    else:
                        error = result.get("error", "Unknown error")
                        log_post(product_obj["id"], platform, status="failed", error_msg=error)
                        results["errors"][platform] += 1
                        
                elif platform == "youtube":
                    logger.info("Starting YouTube post session...")
                    caption = _format_post_caption(product_dict, lang="en", platform="youtube")
                    
                    vid_path = f"temp_images/video_{product_obj['id']}.mp4"
                    vid_path_shorts = f"temp_images/video_shorts_{product_obj['id']}.mp4"
                    
                    video_ready = False
                    if os.path.exists(vid_path_shorts):
                        video_ready = True
                    elif get_product_video(product_dict["affiliate_link"], vid_path):
                        if format_for_shorts(vid_path, vid_path_shorts):
                            video_ready = True
                            
                    if video_ready:
                        old_image_path = product_dict.get("image_path")
                        product_dict["image_path"] = vid_path_shorts
                        result = post_to_youtube(product_dict, caption=caption)
                        product_dict["image_path"] = old_image_path
                    else:
                        logger.info("No video found. YouTube requires video, skipping.")
                        result = {"success": False, "error": "No video found for product"}
                        
                    if result["success"]:
                        log_post(product_obj["id"], platform, status="success")
                        results["posted"][platform] += 1
                    else:
                        error = result.get("error", "Unknown error")
                        log_post(product_obj["id"], platform, status="failed", error_msg=error)
                        results["errors"][platform] += 1
                else:
                    result = {"success": False, "error": f"Unknown platform: {platform}"}
                    error = result.get("error", "Unknown error")
                    log_post(product_obj["id"], platform, status="failed", error_msg=error)
                    results["errors"][platform] += 1

            except Exception as e:
                logger.error("Error posting to %s: %s", platform, e)
                log_post(product_obj["id"], platform, status="failed", error_msg=str(e))
                results["errors"][platform] += 1

            _human_delay(3, 8) # Delay between platforms for same product

        _human_delay(10, 20) # Delay between products

    try:
        update_github_pages()
    except Exception as e:
        logger.error("Failed to update GitHub Pages at end of cycle: %s", e)

    return results
