"""
telegram_poster.py — Post products to Telegram via the Bot API.
Uses sendPhoto to post product images with formatted captions.
"""

import logging
import os
import random
from pathlib import Path
from typing import Optional

import requests

from config import get_setting
from utils import (
    clean_image_url,
    contains_hebrew,
    format_caption,
    format_price,
    translate_text,
)

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}"


def _format_caption(product: dict) -> str:
    """Prepare the Telegram caption based on product data and user template."""
    custom_template = get_setting("caption_template")
    if custom_template:
        product_dict = {
            "title": product.get("title") if isinstance(product, dict) else product.title,
            "price": product.get("price") if isinstance(product, dict) else product.price,
            "original_price": product.get("original_price") if isinstance(product, dict) else product.original_price,
            "discount": product.get("discount") if isinstance(product, dict) else product.discount,
            "affiliate_link": product.get("affiliate_link") if isinstance(product, dict) else product.affiliate_link
        }
        return format_caption(product_dict, custom_template)

    # Legacy fallback logic...
    def get_attr(obj, attr, default=None):
        if isinstance(obj, dict): return obj.get(attr, default)
        return getattr(obj, attr, default)

    title = get_attr(product, "title", "Check this out!")
    
    # Check if we should translate (User preferred Hebrew for Telegram)
    translated_title = translate_text(title)
    is_heb = contains_hebrew(translated_title)
    
    price = get_attr(product, "price")
    orig_price = get_attr(product, "original_price")
    discount = get_attr(product, "discount")
    aff_link = get_attr(product, "affiliate_link", "")

    # Random emoji
    emoji_variants = ["🚀", "🔥", "🛍️", "✔️", "💡", "⚡️"]
    emoji = random.choice(emoji_variants)

    # Format prices with currency
    price_str = format_price(price, is_heb)
    orig_price_str = format_price(orig_price, is_heb)

    # Building caption
    lines = [f"{emoji} {translated_title}"]
    
    if orig_price:
        lines.append(f"💰 {'מחיר מקורי' if is_heb else 'Original Price'}: {orig_price_str}")
    if price:
        lines.append(f"💰 {'מחיר כרגע' if is_heb else 'Current Price'}: {price_str}")
    if discount:
        d_str = str(discount)
        if not d_str.endswith('%') and d_str.replace('.', '').isdigit():
             d_str = f"{discount}%"
        lines.append(f"✔️  {'הנחה' if is_heb else 'Discount'}: {d_str}")
        
    lines.append(f"🔗 {'לרכישה' if is_heb else 'Buy Now'}: {aff_link}")

    return "\n".join(lines).strip()


def post_to_telegram(product: dict, caption: str = None) -> dict:
    """
    Post a product to the configured Telegram channel.

    Args:
        product: dict with keys: title, price, image_path, affiliate_link
        caption: optional pre-formatted caption

    Returns:
        dict with 'success' bool and optional 'error' message.
    """
    token = get_setting("telegram_bot_token")
    channel_id = get_setting("telegram_channel_id")

    if not token or not channel_id:
        msg = "Telegram bot token or channel ID not configured."
        logger.error(msg)
        return {"success": False, "error": msg}

    if not caption:
        caption = _format_caption(product)
        
    api_url = f"{TELEGRAM_API_BASE.format(token=token)}/sendPhoto"

    try:
        image_path = product.get("image_path")
        image_url = clean_image_url(product.get("image_url"))
        success = False
        error_msg = ""

        # Strategy 1: Try sending via official URL (FASTEST)
        if image_url:
            try:
                resp = requests.post(
                    f"{TELEGRAM_API_BASE.format(token=token)}/sendPhoto",
                    data={
                        "chat_id": channel_id,
                        "photo": image_url,
                        "caption": caption,
                        "parse_mode": "HTML",
                    },
                    timeout=20,
                )
                res_data = resp.json()
                if res_data.get("ok"):
                    logger.info("✓ Telegram post successful via image_url. Response: %s", res_data)
                    return {"success": True}
                else:
                    error_msg = res_data.get("description", "Unknown error")
                    logger.warning("Telegram URL upload failed: %s (Chat ID: %s, URL: %s). Resp: %s", error_msg, channel_id, image_url, res_data)
            except Exception as e:
                logger.warning("Telegram URL upload exception: %s", e)

        # Strategy 2: Fallback to local file upload
        if image_path and os.path.exists(image_path):
            try:
                with open(image_path, "rb") as img_file:
                    resp = requests.post(
                        f"{TELEGRAM_API_BASE.format(token=token)}/sendPhoto",
                        data={
                            "chat_id": channel_id,
                            "caption": caption,
                            "parse_mode": "HTML",
                        },
                        files={"photo": img_file},
                        timeout=30,
                    )
                    res_data = resp.json()
                    if res_data.get("ok"):
                        logger.info("✓ Telegram post successful via image_path.")
                        return {"success": True}
                    else:
                        error_msg = res_data.get("description", "File upload failed")
            except Exception as e:
                logger.error("Telegram local file upload error: %s", e)
        
        # Strategy 3: Text-only fallback
        if not success:
             logger.warning("All image strategies failed. Sending text-only as last resort.")
             resp = requests.post(
                 f"{TELEGRAM_API_BASE.format(token=token)}/sendMessage",
                 json={
                     "chat_id": channel_id,
                     "text": caption,
                     "parse_mode": "HTML",
                 },
                 timeout=20,
             )
             if resp.json().get("ok"):
                 return {"success": True}

        return {"success": False, "error": error_msg or "Failed to post to Telegram."}

    except Exception as e:
        logger.error("Unexpected error in telegram_poster: %s", e)
        error_msg = str(e)
        if "404" in error_msg or "Not Found" in error_msg:
            return {"success": False, "error": f"Telegram API: Not Found. Check if Bot Token and Chat ID (@{get_setting('telegram_channel_id')}) are correct and bot is an admin."}
        return {"success": False, "error": error_msg}


def test_telegram_connection() -> dict:
    """Test the Telegram bot token by calling getMe."""
    token = get_setting("telegram_bot_token")
    if not token:
        return {"success": False, "error": "No bot token configured."}

    try:
        resp = requests.get(
            f"{TELEGRAM_API_BASE.format(token=token)}/getMe",
            timeout=10,
        )
        data = resp.json()
        if data.get("ok"):
            bot_name = data["result"].get("username", "Unknown")
            return {"success": True, "bot_name": bot_name}
        return {"success": False, "error": data.get("description", "Unknown error")}
    except Exception as e:
        return {"success": False, "error": str(e)}
