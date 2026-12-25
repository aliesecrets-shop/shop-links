import time
from pathlib import Path
from playwright.sync_api import sync_playwright

YT_PROFILE_DIR = Path("data/yt_profile")

def snapshot_youtube():
    print("Launching playwright...")
    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(YT_PROFILE_DIR.resolve()),
            headless=True,
            args=["--start-maximized"]
        )
        page = browser.new_page()
        page.goto("https://studio.youtube.com/", timeout=60000)
        time.sleep(5)
        print("URL is:", page.url)
        page.screenshot(path="yt_debug.png", full_page=True)
        print("Screenshot saved to yt_debug.png")
        browser.close()

if __name__ == "__main__":
    snapshot_youtube()
