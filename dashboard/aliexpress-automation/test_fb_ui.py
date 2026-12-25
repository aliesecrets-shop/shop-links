import time
from playwright.sync_api import sync_playwright

def test_fb():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(storage_state="data/fb_storage_state.json")
        except Exception as e:
            print("Could not load FB session:", e)
            browser.close()
            return
            
        page = context.new_page()
        print("Navigating to FB page...")
        page.goto("https://www.facebook.com/aliShopsecrets", wait_until="domcontentloaded")
        time.sleep(5)
        page.screenshot(path="fb_page.png")
        
        print("Navigating to FB group...")
        page.goto("https://www.facebook.com/groups/1087606616295802", wait_until="domcontentloaded")
        time.sleep(5)
        page.screenshot(path="fb_group.png")
        
        try:
            ig_context = browser.new_context(storage_state="data/ig_storage_state.json")
            ig_page = ig_context.new_page()
            print("Navigating to Instagram...")
            ig_page.goto("https://www.instagram.com/", wait_until="domcontentloaded")
            time.sleep(5)
            ig_page.screenshot(path="ig_home.png")
        except Exception as e:
            print("Could not load IG session:", e)
        
        browser.close()
        print("Done capturing screenshots.")

if __name__ == "__main__":
    test_fb()
