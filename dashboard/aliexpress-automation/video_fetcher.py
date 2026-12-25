import os
import re
import time
import requests
from pathlib import Path
from playwright.sync_api import sync_playwright
import logging

logger = logging.getLogger(__name__)

def get_product_video(url: str, output_path: str) -> bool:
    """Visits an AliExpress URL, extracts the video, and downloads it."""
    logger.info(f"Scraping video for {url}")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()
            
            video_url = None
            
            def handle_request(route, request):
                nonlocal video_url
                if not video_url and (".mp4" in request.url):
                    video_url = request.url
                route.continue_()
                
            page.route("**/*", handle_request)
            
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
                page.wait_for_timeout(3000)
            except Exception:
                pass
                
            if not video_url:
                # Fallback to DOM parsing
                videos = page.locator("video").all()
                for v in videos:
                    src = v.get_attribute("src")
                    if src and ".mp4" in src:
                        video_url = src
                        break
                        
            if not video_url:
                html = page.content()
                matches = re.findall(r'(https?://[^"\'\s]+\.mp4[^"\'\s]*)', html)
                if matches:
                    video_url = matches[0]
                    
            browser.close()
            
            if video_url:
                logger.info(f"Found video URL: {video_url}")
                # Clean up query params for download
                if "?from=" in video_url:
                    video_url = video_url.split("?")[0]
                    
                logger.info(f"Downloading video to {output_path}")
                resp = requests.get(video_url, stream=True, timeout=30)
                if resp.status_code == 200:
                    with open(output_path, 'wb') as f:
                        for chunk in resp.iter_content(1024 * 1024):
                            f.write(chunk)
                    logger.info("Video downloaded successfully.")
                    return True
                else:
                    logger.error(f"Failed to download video: {resp.status_code}")
            else:
                logger.warning("No video found on product page.")
                
    except Exception as e:
        logger.error(f"Error extracting video: {e}")
        
    return False

if __name__ == "__main__":
    # Test
    get_product_video("https://s.click.aliexpress.com/e/_c4P6r61B", "temp_images/test_video.mp4")
