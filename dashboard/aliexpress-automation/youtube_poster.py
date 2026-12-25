import os
import time
import logging
from pathlib import Path
from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

YT_PROFILE_DIR = Path("data/yt_profile")

def post_to_youtube(product: dict, caption: str) -> dict:
    """Uploads a video to YouTube Shorts."""
    video_path = product.get("image_path") # Engine swaps this to the .mp4 path
    if not video_path or not Path(video_path).exists():
        return {"success": False, "error": f"Video file not found: {video_path}"}

    abs_video_path = str(Path(video_path).resolve())
    
    # YouTube Title format as requested by user
    # Max length is 100, our format is around 40-50 chars.
    title = f"🔗 Direct link : link in bio 🔥 code {product.get('id', '')}"
    
    logger.info(f"Starting YouTube Shorts upload for product {product.get('id')}")

    try:
        from config import get_setting
        is_headless = get_setting("headless_mode", False)
        with sync_playwright() as p:
            browser = p.chromium.launch_persistent_context(
                user_data_dir=str(YT_PROFILE_DIR.resolve()),
                headless=is_headless,
                channel="chrome",
                ignore_default_args=["--enable-automation"],
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--start-maximized"
                ],
                viewport=None,
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            )
            
            try:
                from playwright_stealth import stealth_sync
                browser.on("page", lambda page: stealth_sync(page))
            except ImportError:
                logger.warning("playwright-stealth not installed, skipping stealth mode.")
                
            page = browser.new_page()
            
            # 1. Go to YouTube Studio
            logger.info("Navigating to YouTube Studio...")
            page.goto("https://studio.youtube.com/", timeout=60000)
            time.sleep(5)
            
            if "accounts.google.com" in page.url:
                browser.close()
                return {"success": False, "error": "Not logged in to YouTube. Need to run login script."}
                
            # 2. Click Create -> Upload Video
            try:
                page.locator("#upload-icon").first.click(timeout=5000)
            except:
                page.locator("#create-icon").first.click()
                time.sleep(2)
                page.locator("text=Upload videos").first.click()
            time.sleep(3)
            
            # 3. Upload file
            logger.info("Uploading video file...")
            page.locator("input[type='file']").first.set_input_files(abs_video_path)
            time.sleep(8) 
            
            # 4. Fill Title
            logger.info("Filling Title...")
            title_box = page.locator("#title-textarea #textbox").first
            title_box.click()
            title_box.fill("")
            title_box.type(title[:100])
            time.sleep(2)
            
            # 5. Fill Description
            logger.info("Filling Description...")
            
            # Remove any lines containing links from the caption as requested
            caption_no_links = "\n".join([line for line in caption.split('\n') if "http" not in line])
            
            # Add requested hashtags to the description
            yt_hashtags = "\n\n#aliexpressproducts #Aliexpress #short #shoppingonline"
            
            # Prepend the requested line to the very top
            final_description = "🔗 Direct link : link in bio\n" + caption_no_links.strip() + yt_hashtags
            
            desc_box = page.locator("#description-textarea #textbox").first
            desc_box.click()
            desc_box.fill("")
            desc_box.type(final_description)
            time.sleep(2)
            
            # 6. Click 'No, it's not made for kids'
            page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").click()
            time.sleep(2)
            
            # 7. Click Next 3 times
            for i in range(3):
                page.locator("#next-button").click()
                time.sleep(2)
                
            # 8. Select Public
            page.locator("tp-yt-paper-radio-button[name='PUBLIC']").click()
            time.sleep(2)
            
            # 9. Publish
            logger.info("Publishing YouTube Short...")
            page.locator("#done-button").click()
            time.sleep(30) # Wait for upload
            
            browser.close()
            return {"success": True}
            
    except Exception as e:
        logger.error(f"YouTube upload error: {e}")
        return {"success": False, "error": str(e)}
