import time
from playwright.sync_api import sync_playwright

def test_improved_selectors():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state="data/fb_storage_state.json")
        page = context.new_page()
        
        urls = [
            "https://www.facebook.com/aliShopsecrets",
            "https://www.facebook.com/groups/1087606616295802"
        ]
        
        selectors = [
            '[aria-label="Create a post"]',
            '[aria-label*="on your mind"]',
            '[aria-label*="Write something"]',
            'div[role="button"]:has-text("Write something")',
            'div[role="button"]:has-text("Write something...")',
            'span:has-text("Write something...")',
            'div:text-is("Write something...")',
            '[aria-label="Create a public post"]',
            'span:has-text("on your mind")',
            'span:has-text("Write something")',
        ]
        
        for url in urls:
            print(f"\n--- Testing URL: {url} ---")
            page.goto(url, wait_until="domcontentloaded")
            time.sleep(5)
            
            # 1. Try to handle "Switch Now" if it exists
            switch_selectors = [
                'div[role="button"]:has-text("Switch Now"):visible',
                'div[role="button"]:has-text("החלף כעת"):visible',
                '[aria-label="Switch Now"]:visible',
                'span:has-text("Switch Now"):visible'
            ]
            for s in switch_selectors:
                el = page.locator(s).first
                if el.count() > 0:
                    print(f"Found switch prompt: {s}. Clicking...")
                    el.click()
                    time.sleep(10) # Wait for switch
                    break
            
            # 2. Try to find the trigger
            found = False
            for s in selectors:
                s_visible = f"{s}:visible"
                el = page.locator(s_visible).first
                if el.count() > 0:
                    print(f"Found visual trigger with selector: {s_visible}")
                    # Try to click it
                    try:
                        el.click()
                        print("Click successful!")
                        time.sleep(3)
                        page.screenshot(path=f"after_click_{url.split('/')[-1]}.png")
                        found = True
                        break
                    except Exception as e:
                        print(f"Click failed for {s_visible}: {e}")
            
            if not found:
                print("Could not find any visible trigger.")
                page.screenshot(path=f"fail_{url.split('/')[-1]}.png")
        
        browser.close()

if __name__ == "__main__":
    test_improved_selectors()
