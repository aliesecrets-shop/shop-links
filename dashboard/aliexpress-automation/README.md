# 🚀 AliExpress Affiliate Automation

A fully self-contained, Windows-native automation system that fetches trending AliExpress products and posts them to **Telegram**, **Facebook**, and **Instagram** — all managed through a beautiful local dashboard.

![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-blue?logo=windows)
![License](https://img.shields.io/badge/License-MIT-green)

---

## ✨ Features

| Feature | Description |
|---|---|
| 📦 **Product Scraping** | Automatically fetch trending products from AliExpress |
| 🤖 **Telegram Posting** | Post products with images via the Telegram Bot API |
| 🔵 **Facebook Posting** | Stealth browser automation with human-like behavior |
| 📸 **Instagram Posting** | Stealth browser automation with image upload |
| 🎛️ **Local Dashboard** | Premium dark-mode control panel at `localhost:8000` |
| ⏰ **Auto-Scheduler** | Set-and-forget automatic posting at your chosen interval |
| 🛡️ **Stealth Mode** | Human-like delays, mouse jitter, and anti-detection | 
| 🔐 **Session Manager** | One-time manual login, then automated forever |
| 📊 **Analytics** | Track all posts, success rates, and errors |

---

## 📋 What You Need To Provide

Before using this app, you'll need a few things. Don't worry — this section explains exactly what to get and where to find it.

### 1. 🤖 Telegram Bot Token

You need a Telegram Bot Token to post products to your Telegram channel.

**How to get it:**
1. Open Telegram and search for **@BotFather**
2. Send the command `/newbot`
3. Follow the prompts to choose a name and username for your bot
4. BotFather will reply with your **Bot Token** — it looks like:
   ```
   123456789:ABCdefGHIjklMNOpqrsTUVwxyz
   ```
5. Copy this token — you'll paste it into the dashboard settings.

### 2. 📢 Telegram Channel ID

This is the channel where your bot will post products.

**How to get it:**

**Option A — Public Channel:**
- If your channel has a username (e.g., `@mychannel`), just use `@mychannel` as the Channel ID.

**Option B — Private Channel:**
1. Add your bot to the channel as an **Administrator** (with permission to post messages)
2. Send any message in the channel
3. Open this URL in your browser (replace `YOUR_BOT_TOKEN`):
   ```
   https://api.telegram.org/botYOUR_BOT_TOKEN/getUpdates
   ```
4. Look for `"chat":{"id":-100XXXXXXXXXX}` — that number (including the `-100`) is your Channel ID.

> ⚠️ **Important:** Make sure your bot is added to the channel as an **Admin** with posting permissions!

### 3. 🏷️ AliExpress Affiliate Tag

The affiliate tag is appended to product links so you earn commissions on purchases.

**How to get it:**
1. Go to the [AliExpress Affiliate Program](https://portals.aliexpress.com/) and sign up
2. After approval, go to your dashboard and find your **Affiliate/Tracking ID**
3. It looks something like: `yourname-20` or a custom tag
4. Enter this tag in the dashboard settings

> 💡 **Note:** The scraper works even without an affiliate tag — it will just use default product URLs. But you won't earn commissions without one.

### 4. 🔐 Facebook / Instagram Login (One-Time)

Facebook and Instagram posting uses **browser automation** (not their API). This requires you to log in once through a real browser window.

**How to do the first-time login:**
1. Start the app (run `start.bat`)
2. Open `http://localhost:8000` in your browser
3. In the **Sessions** panel, click **"Login"** next to Facebook or Instagram
4. A **Chrome browser window** will open showing the login page
5. **Log in normally** with your credentials (you may need to handle 2FA)
6. After you're logged in and see your feed, **close the browser window**
7. The app saves your session — you won't need to log in again (unless the session expires)

> 🛡️ **Privacy:** Your credentials are NEVER stored by this app. Only browser cookies (session data) are saved locally in `.\data\` on YOUR computer.

---

## 🛠️ Installation

### Prerequisites
- **Windows 10 or 11**
- **Python 3.11+** installed and added to PATH
  - Download from [python.org](https://www.python.org/downloads/)
  - ✅ Check **"Add Python to PATH"** during installation!

### Setup (One-Time)

1. **Download or clone** this project folder to your computer
2. **Double-click `setup.bat`** — it will automatically:
   - Create a Python virtual environment
   - Install all required packages
   - Download the Chromium browser (for Playwright)
   - Initialize the database

That's it! Setup is fully automatic.

---

## 🚀 Usage

### Starting the App

1. **Double-click `start.bat`**
2. Open your browser to **http://localhost:8000**
3. You'll see the dashboard!

### Dashboard Guide

| Section | What It Does |
|---|---|
| **⚡ Run Now** | Manually trigger one automation cycle |
| **▶ Start Scheduler** | Start automatic posting at your set interval |
| **Stats Cards** | See total products, posts, success rate at a glance |
| **Post History** | Table showing every post with status and timestamps |
| **Settings** | Configure Telegram token, channel, interval, platforms |
| **Sessions** | Check FB/IG login status, re-authenticate if needed |
| **Live Log** | Real-time log viewer showing automation activity |

### How an Automation Cycle Works

1. **Fetch** — The app scrapes AliExpress for trending products, downloads images
2. **Post** — For each enabled platform:
   - **Telegram**: Sends photo + caption via Bot API (fast, reliable)
   - **Facebook**: Opens a stealth browser, creates a post with image
   - **Instagram**: Opens a stealth browser, uploads image with caption
3. **Log** — Every result (success/failure) is saved to the database

---

## 📁 Project Structure

```
aliexpress-automation/
├── setup.bat              ← Run this first (one-time setup)
├── start.bat              ← Run this to start the app
├── requirements.txt       ← Python dependencies
├── README.md              ← You are here
│
├── app_main.py            ← FastAPI server + scheduler
├── config.py              ← Settings management
├── db_manager.py          ← SQLite database models
├── aliexpress_fetcher.py  ← Product scraper + image downloader
├── automation_engine.py   ← FB/IG stealth posting + orchestrator
├── telegram_poster.py     ← Telegram Bot API posting
├── session_manager.py     ← Browser login + session saver
│
├── static/                ← Dashboard frontend
│   ├── index.html
│   ├── style.css
│   └── app.js
│
├── data/                  ← Auto-created: DB, settings, sessions
│   ├── app.db
│   ├── settings.json
│   ├── fb_storage_state.json
│   └── ig_storage_state.json
│
└── temp_images/           ← Auto-created: downloaded product images
```

---

## 🔧 Troubleshooting

### "Python is not recognized"
→ Reinstall Python and make sure to check **"Add Python to PATH"**.

### "playwright: command not found"
→ Run `setup.bat` again, or manually run:
```
.\venv\Scripts\activate
playwright install chromium
```

### Facebook/Instagram login window doesn't open
→ Make sure Chromium was installed correctly. Try:
```
.\venv\Scripts\activate
python session_manager.py facebook
```

### Telegram posts aren't going through
1. Check your Bot Token is correct (use the "Test Telegram" button)
2. Make sure the bot is added to your channel as an Admin
3. Check the Channel ID format (should be `@username` or `-100XXXXXXXXXX`)

### Facebook/IG posting fails
- Sessions expire. Click **"Login"** in the Sessions panel to re-authenticate.
- Meta may change their UI. Check the `automation_engine.py` file and update the `FB_SELECTORS` or `IG_SELECTORS` dictionaries at the top.

### "Module not found" errors
→ Make sure you're running from the virtual environment:
```
.\venv\Scripts\activate
pip install -r requirements.txt
```

---

## ⚙️ Advanced: Updating Selectors

If Facebook or Instagram changes their page layout, you may need to update CSS selectors. Open `automation_engine.py` and look for these dictionaries at the top of the file:

```python
FB_SELECTORS = {
    "create_post_trigger": '...',
    "post_text_area": '...',
    "photo_video_btn": '...',
    "file_input": '...',
    "submit_btn": '...',
}

IG_SELECTORS = {
    "create_btn": '...',
    "select_file_btn": '...',
    "file_input": '...',
    "next_btn": '...',
    "caption_area": '...',
    "share_btn": '...',
}
```

Update the CSS selector strings as needed. No other code changes required!

---

## 📜 License

MIT License — Free to use, modify, and share.
