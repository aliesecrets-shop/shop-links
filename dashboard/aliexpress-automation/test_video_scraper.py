from playwright.sync_api import sync_playwright
import re

def test_scrape_video(url):
    print(f"Launching Playwright to scrape: {url}")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        
        video_urls = set()
        
        # Intercept network requests to catch MP4 files
        def handle_request(route, request):
            if ".mp4" in request.url or ".m3u8" in request.url:
                video_urls.add(request.url)
            route.continue_()
            
        page.route("**/*", handle_request)
        
        print("Navigating to page...")
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(5000) # Give it 5s to render JS
        except Exception as e:
            print(f"Navigation error/timeout: {e}")
        
        print(f"Network intercepted {len(video_urls)} video URLs.")
        for v in video_urls:
            print(f"Network Video URL: {v}")
            
        videos = page.locator("video").all()
        print(f"Found {len(videos)} <video> tags in DOM.")
        for v in videos:
            src = v.get_attribute("src")
            if src:
                print(f"DOM Video SRC: {src}")
                
        # Fallback: regex search in page source for mp4
        html = page.content()
        matches = re.findall(r'(https?://[^"\'\s]+\.mp4[^"\'\s]*)', html)
        if matches:
            print(f"Found {len(matches)} .mp4 URLs in HTML source:")
            for m in set(matches):
                print(m)
                
        browser.close()

if __name__ == "__main__":
    test_scrape_video("https://s.click.aliexpress.com/e/_c4P6r61B")
