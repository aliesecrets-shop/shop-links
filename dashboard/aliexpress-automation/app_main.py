"""
app_main.py — FastAPI server with APScheduler for the AliExpress Affiliate Automation dashboard.
Serves a local control panel at http://localhost:8000.
"""

import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from config import STATIC_DIR, load_settings, save_settings, get_setting
from db_manager import init_db, get_stats, get_post_history, get_db, Product
from session_manager import open_login_browser, has_valid_session
from automation_engine import run_automation_cycle
from telegram_poster import test_telegram_connection
from product_importer import import_products
from utils import translate_text, contains_hebrew

# Use the user's preferred default template
DEFAULT_CAPTION_TEMPLATE = "{emoji} {title} \n💰 מחיר מקורי: {original_price}\n💰 מחיר כרגע: {price}\n✔️ הנחה: {discount}\n🔗 לרכישה: {link}"

# ─── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# ─── In-memory log buffer ───────────────────────────────────────────────────────
log_buffer: list[dict] = []
MAX_LOG_BUFFER = 200


class DashboardLogHandler(logging.Handler):
    """Captures log records into an in-memory buffer for the dashboard."""

    def emit(self, record):
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "module": record.name,
            "message": self.format(record),
        }
        log_buffer.append(entry)
        if len(log_buffer) > MAX_LOG_BUFFER:
            log_buffer.pop(0)


dashboard_handler = DashboardLogHandler()
dashboard_handler.setFormatter(logging.Formatter("%(message)s"))
logging.getLogger().addHandler(dashboard_handler)

# ─── Scheduler ──────────────────────────────────────────────────────────────────
scheduler = BackgroundScheduler()
scheduler_running = False

SCHEDULER_JOB_ID = "automation_cycle"


def _start_scheduler():
    global scheduler_running
    interval = get_setting("schedule_interval_minutes") or 60
    if scheduler.get_job(SCHEDULER_JOB_ID):
        scheduler.remove_job(SCHEDULER_JOB_ID)
    scheduler.add_job(
        run_automation_cycle,
        trigger=IntervalTrigger(minutes=interval),
        id=SCHEDULER_JOB_ID,
        replace_existing=True,
    )
    if not scheduler.running:
        scheduler.start()
    scheduler_running = True
    logger.info("Scheduler started — running every %d minutes.", interval)


def _stop_scheduler():
    global scheduler_running
    if scheduler.get_job(SCHEDULER_JOB_ID):
        scheduler.remove_job(SCHEDULER_JOB_ID)
    scheduler_running = False
    logger.info("Scheduler stopped.")


# ─── App Lifespan ───────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing database...")
    init_db()
    logger.info("Database ready.")
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)
    logger.info("Server shutting down.")


# ─── FastAPI App ────────────────────────────────────────────────────────────────
app = FastAPI(
    title="AliExpress Affiliate Automation",
    version="1.0.0",
    lifespan=lifespan,
)

# Serve static files
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ─── Dashboard ──────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def dashboard():
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(content=index_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>Dashboard not found. Place index.html in ./static/</h1>")


# ─── API: Stats ─────────────────────────────────────────────────────────────────
@app.get("/api/stats")
async def api_stats():
    stats = get_stats()
    stats["scheduler_running"] = scheduler_running
    stats["fb_session"] = has_valid_session("facebook")
    stats["ig_session"] = has_valid_session("instagram")
    return stats


# ─── API: Post History / Logs ───────────────────────────────────────────────────
@app.get("/api/logs")
async def api_logs(limit: int = Query(50, ge=1, le=500)):
    """Returns post logs grouped by product for the dashboard table."""
    raw_logs = get_post_history(limit=limit * 4) # Fetch more to have enough after grouping
    
    grouped = {}
    for log in raw_logs:
        pid = log['aliexpress_id'] or log['product_id']
        if pid not in grouped:
            grouped[pid] = {
                "product_id": pid,
                "product_title": log['product_title'],
                "last_post": log['posted_at'],
                "platforms": {
                    "telegram": "➖",
                    "facebook_page": "➖",
                    "facebook_group": "➖",
                    "instagram": "➖",
                    "youtube": "➖"
                }
            }
        
        plat = log['platform']
        if plat in grouped[pid]["platforms"]:
            # Keep most recent status
            if grouped[pid]["platforms"][plat] == "➖":
                grouped[pid]["platforms"][plat] = log['status']
        
        if log['posted_at'] > grouped[pid]["last_post"]:
            grouped[pid]["last_post"] = log['posted_at']
            
    result = list(grouped.values())
    result.sort(key=lambda x: x['last_post'], reverse=True)
    return result[:limit]


# ─── API: Live Logs (in-memory) ────────────────────────────────────────────────
@app.get("/api/live-logs")
async def api_live_logs(limit: int = Query(50, ge=1, le=200)):
    return log_buffer[-limit:]


# ─── API: Settings ──────────────────────────────────────────────────────────────
class SettingsUpdate(BaseModel):
    telegram_bot_token: str = None
    telegram_channel_id: str = None
    affiliate_tag: str = None
    schedule_interval_minutes: int = None
    posting_platforms: list[str] = None
    headless_mode: bool = None
    products_per_cycle: int = None
    enable_scraping: bool = None
    caption_template: str = None
    active_start_hour: int = None
    active_end_hour: int = None
    active_days: list[str] = None


@app.get("/api/settings")
async def api_get_settings():
    s = load_settings()
    # Mask bot token for security
    if s.get("telegram_bot_token"):
        s["telegram_bot_token"] = "********"
    # Ensure default template is provided if not set
    s["caption_template"] = s.get("caption_template", DEFAULT_CAPTION_TEMPLATE)
    return s


@app.post("/api/settings")
async def api_update_settings(update: SettingsUpdate):
    current = load_settings()
    update_dict = update.model_dump(exclude_none=True)
    
    # Auto-generate English version of template safely without breaking line breaks
    if "caption_template" in update_dict:
        tmpl = update_dict["caption_template"]
        if tmpl:
            translations = {
                "מחיר מקורי": "Original Price",
                "מחיר סופי": "Sale Price",
                "מחיר": "Price",
                "הנחה": "Discount",
                "לרכישה באליאקספרס": "Buy on AliExpress",
                "לרכישה": "Buy Here",
                "קוד פריט": "Code",
                "קישור ישיר": "Direct Link",
                "לכל המבצעים שלנו": "View all deals on our site",
            }
            tmpl_en = tmpl
            for heb, eng in translations.items():
                tmpl_en = tmpl_en.replace(heb, eng)
            update_dict["caption_template_en"] = tmpl_en
    
    # Prevention: Do not overwrite with the mask
    if update_dict.get("telegram_bot_token") == "********":
        update_dict.pop("telegram_bot_token")
    
    current.update(update_dict)
    save_settings(current)
    logger.info("Settings updated: %s", list(update_dict.keys()))

    # If interval changed and scheduler is running, restart it
    if "schedule_interval_minutes" in update_dict and scheduler_running:
        _start_scheduler()

    return {"status": "ok", "settings": current}


# ─── API: Run Now ───────────────────────────────────────────────────────────────
@app.post("/api/run")
async def api_run_now(background_tasks: BackgroundTasks):
    logger.info("Manual automation cycle triggered.")
    background_tasks.add_task(run_automation_cycle, is_manual=True)
    return {"status": "ok", "message": "Automation cycle started in background."}


# ─── API: Toggle Scheduler ─────────────────────────────────────────────────────
@app.post("/api/toggle")
async def api_toggle_scheduler():
    global scheduler_running
    if scheduler_running:
        _stop_scheduler()
        return {"status": "ok", "scheduler_running": False}
    else:
        _start_scheduler()
        return {"status": "ok", "scheduler_running": True}


# ─── API: Re-authenticate ──────────────────────────────────────────────────────
@app.post("/api/reauth/{platform}")
async def api_reauth(platform: str, background_tasks: BackgroundTasks):
    platform = platform.lower()
    if platform not in ("facebook", "instagram"):
        return JSONResponse(
            status_code=400,
            content={"error": "Platform must be 'facebook' or 'instagram'."},
        )
    logger.info("Opening headed browser for %s login...", platform)
    background_tasks.add_task(open_login_browser, platform)
    return {
        "status": "ok",
        "message": f"A {platform.title()} login browser window is opening. Log in and close the window when done.",
    }


# ─── API: Test Telegram ────────────────────────────────────────────────────────
@app.post("/api/test-telegram")
async def api_test_telegram():
    # Load raw settings to see if it's currently masked
    raw_settings = load_settings() 
    token = raw_settings.get("telegram_bot_token")
    if token == "********" or not token:
        return {"success": False, "error": "Bot token is currently MASKED or missing. Please re-enter your full token in Settings and Save."}
        
    result = test_telegram_connection()
    return result


# ─── API: Products ──────────────────────────────────────────────────────────────
@app.get("/api/products")
async def api_products(limit: int = Query(50, ge=1, le=200)):
    db = get_db()
    try:
        products = db.query(Product).order_by(Product.created_at.desc()).limit(limit).all()
        return [
            {
                "id": p.id,
                "aliexpress_id": p.aliexpress_id,
                "title": p.title,
                "price": p.price,
                "original_price": p.original_price,
                "discount": p.discount,
                "image_path": p.image_path,
                "image_url": p.image_url,
                "affiliate_link": p.affiliate_link,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in products
        ]
    finally:
        db.close()

# ─── API: Test Post ─────────────────────────────────────────────────────────────
@app.post("/api/test-post")
async def api_test_post(background_tasks: BackgroundTasks):
    platforms = get_setting("posting_platforms") or []
    if not platforms:
        return {"status": "error", "error": "No platforms selected in settings."}
    
    background_tasks.add_task(execute_test_flow, platforms)
    return {"status": "ok", "message": "Test post started in background. Check Live Logs!"}

@app.post("/api/test-post/{platform}")
async def api_test_platform(platform: str, background_tasks: BackgroundTasks):
    if platform not in ["telegram", "facebook", "instagram"]:
        return {"status": "error", "error": "Invalid platform"}
    
    background_tasks.add_task(execute_test_flow, [platform])
    return {"status": "ok", "message": f"Test post to {platform} started."}

def execute_test_flow(platforms: list):
    import automation_engine
    import telegram_poster
    
    dummy_img = Path("temp_images/test_image.png")
    if not dummy_img.exists():
        Path("temp_images").mkdir(exist_ok=True)
        # Create a tiny valid PNG if it doesn't exist
        dummy_img.write_bytes(bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082'))
        
    test_product = {
        "title": "🔥 AUTOMATED TEST PRODUCT - PLEASE IGNORE 🔥",
        "price": 9.99,
        "original_price": 19.99,
        "discount": "50",
        "image_path": str(dummy_img.resolve()),
        "affiliate_link": "https://s.click.aliexpress.com/e/_test",
        "source_url": "https://www.aliexpress.com/"
    }
    
    logger.info("Starting test post to platforms: %s", platforms)
    for plat in platforms:
        try:
            if plat == "telegram":
                telegram_poster.post_to_telegram(test_product)
            elif plat == "facebook":
                automation_engine.post_to_facebook(test_product)
            elif plat == "instagram":
                automation_engine.post_to_instagram(test_product)
        except Exception as e:
            logger.error("Error during test post to %s: %s", plat, e)
    logger.info("Test post execution completed.")





@app.get("/api/preview")
async def api_preview(platform: str = "telegram", limit: int = 5):
    """Get the next 5 unposted products for a platform."""
    from db_manager import get_unposted_products
    products = get_unposted_products(platform, limit=limit)
    return [
        {
            "id": p.id,
            "title": p.title,
            "image_url": p.image_url,
            "image_path": p.image_path,
        }
        for p in products
    ]


# ─── API: CSV Import ────────────────────────────────────────────────────────────
@app.post("/api/import-products")
async def api_import_products(background_tasks: BackgroundTasks, file_path: str = Query(..., description="Full path to the CSV or Excel file")):
    """Import products from a local CSV or Excel file."""
    # Clean the path (remove quotes if pasted)
    clean_path = file_path.strip().strip('"').strip("'")
    logger.info("Product Import triggered for: %s", clean_path)
    
    # Run import in background
    def do_import():
        count = import_products(clean_path)
        logger.info("Product Import finished. %d products added.", count)
        
        # Automatically update the GitHub storefront so new products are visible immediately
        try:
            from github_uploader import update_github_pages
            logger.info("Updating GitHub Pages storefront with new products...")
            update_github_pages()
            logger.info("GitHub Pages storefront updated successfully!")
        except Exception as e:
            logger.error("Failed to update GitHub Pages after import: %s", e)
        
    background_tasks.add_task(do_import)
    return {"status": "ok", "message": f"Import started for {clean_path}. Check Live Logs for progress."}


@app.post("/api/clear-products")
async def api_clear_products():
    """Clear all products and logs from the database."""
    from db_manager import clear_all_products
    clear_all_products()
    return {"status": "ok", "message": "Database cleared successfully."}


# ─── Entry Point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
