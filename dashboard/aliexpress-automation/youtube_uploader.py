import os
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

YT_PROFILE_DIR = Path("data/yt_profile")

def login_to_youtube():
    """Opens a visible browser so you can log into your YouTube account."""
    YT_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(YT_PROFILE_DIR.resolve()),
            headless=False,
            channel="chrome", # Uses your actual Google Chrome
            ignore_default_args=["--enable-automation"], # Hides the automation flag from Google
            args=[
                "--disable-blink-features=AutomationControlled", # Bypasses the "Not Secure" block
                "--start-maximized"
            ]
        )
        page = browser.new_page()
        page.goto("https://studio.youtube.com/")
        print("Please log into your Google/YouTube account.")
        print("Waiting until you are fully logged in...")
        
        # Automatically detect when login is successful and close gracefully
        for i in range(120): # Wait up to 10 minutes
            time.sleep(5)
            if "studio.youtube.com/channel" in page.url or page.locator("#upload-icon").is_visible():
                print("Successfully detected login! Saving session and closing...")
                time.sleep(5) # Let cookies settle
                break
        try:
            browser.close()
        except:
            pass

def test_upload_video(video_path: str, title: str, description: str):
    """Uploads a video to YouTube Studio invisibly."""
    if not Path(video_path).exists():
        print(f"Video file not found: {video_path}")
        return

    abs_video_path = str(Path(video_path).resolve())
    print(f"Starting upload for: {abs_video_path}")

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(YT_PROFILE_DIR.resolve()),
            headless=False,
            channel="chrome",
            ignore_default_args=["--enable-automation"],
            args=[
                "--disable-blink-features=AutomationControlled",
                "--start-maximized"
            ]
        )
        page = browser.new_page()
        
        try:
            # 1. Go to YouTube Studio
            print("Navigating to YouTube Studio...")
            page.goto("https://studio.youtube.com/", timeout=60000)
            time.sleep(5)
            
            # Check if we got redirected to login
            if "accounts.google.com" in page.url:
                print("Error: Not logged in! Please run login_to_youtube() first.")
                return
                
            # 2. Click Create -> Upload Video
            print("Clicking Upload...")
            try:
                # Try the direct upload arrow icon
                page.locator("#upload-icon").first.click(timeout=5000)
            except:
                # Fallback to clicking Create then Upload Videos
                print("Direct arrow not found, trying Create menu...")
                page.locator("#create-icon").first.click()
                time.sleep(2)
                page.locator("text=Upload videos").first.click()
            time.sleep(3)
            
            # 3. Upload file
            print("Uploading file...")
            page.locator("input[type='file']").first.set_input_files(abs_video_path)
            time.sleep(8) # Wait longer for the video to upload and the modal to appear
            
            # 4. Fill Title
            print("Filling Title...")
            title_box = page.locator("#title-textarea #textbox").first
            title_box.click()
            title_box.fill("") # Clear existing
            title_box.type(title[:100]) # YT limits title to 100 chars
            time.sleep(2)
            
            # 5. Fill Description
            print("Filling Description...")
            desc_box = page.locator("#description-textarea #textbox").first
            desc_box.click()
            desc_box.fill("")
            desc_box.type(description)
            time.sleep(2)
            
            # 6. Click 'No, it's not made for kids' (Required by YT)
            print("Selecting 'Not made for kids'...")
            page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").click()
            time.sleep(2)
            
            # 7. Click Next 3 times to get to Visibility screen
            print("Clicking Next through menus...")
            for i in range(3):
                page.locator("#next-button").click()
                time.sleep(2)
                
            # 8. Select Public
            print("Selecting Public visibility...")
            page.locator("tp-yt-paper-radio-button[name='PUBLIC']").click()
            time.sleep(2)
            
            # 9. Publish
            print("Publishing! (Waiting 30 seconds for upload to finish processing...)")
            page.locator("#done-button").click()
            
            time.sleep(30)
            print("Upload complete!")
            
        except Exception as e:
            print(f"An error occurred: {e}")
        finally:
            browser.close()

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        login_to_youtube()
    else:
        print("Run 'python youtube_uploader.py login' first if you haven't logged in.")
        test_upload_video("temp_images/test_video_shorts.mp4", "Awesome Gadget! #shorts", "Check out this amazing find! Link in bio.")
