"""
utils.py — Shared utilities for translation, currency formatting, and file conversion.
"""

import logging
import re
import urllib.parse
import requests
from typing import Optional

logger = logging.getLogger(__name__)

GEMINI_API_KEY = "AQ.Ab8RN6JFUO5eKL7FhizbWuA-bCaIsVor5ANFZCrTyU3L1iDg1Q"

def translate_text(text: str, source="en", target="he") -> str:
    """Translate text using Gemini API for natural, fluent translations."""
    if not text:
        return text
    
    lang_names = {"he": "Hebrew", "en": "English", "ar": "Arabic", "ru": "Russian"}
    target_name = lang_names.get(target, target)
    source_name = lang_names.get(source, source)
    
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
        
        prompt = (
            f"Translate this e-commerce product title from {source_name} to natural, fluent {target_name}.\n"
            f"1. Translate all descriptive words into proper {target_name}.\n"
            f"2. Keep only brand names, model names, numbers (e.g., 1/32, iPhone 15), and technical specs in English.\n"
            f"3. Strictly use standard {target_name} script. Absolutely NO Arabic characters.\n"
            f"4. Output ONLY the clean translated title string, without quotes.\n\n"
            f"Title: {text}"
        )
        
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 200}
        }
        
        # Retry up to 3 times with backoff for rate limits
        import time as _time
        for attempt in range(3):
            resp = requests.post(url, json=payload, timeout=15)
            if resp.status_code == 429:
                wait = (attempt + 1) * 10  # 10s, 20s, 30s
                logger.info(f"Gemini rate limited, waiting {wait}s before retry ({attempt+1}/3)...")
                _time.sleep(wait)
                continue
            resp.raise_for_status()
            data = resp.json()
            
            result = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            # Remove any quotes that Gemini might wrap around the translation
            if result.startswith('"') and result.endswith('"'):
                result = result[1:-1]
            
            # Post-processing: Remove any accidental non-Hebrew / non-Latin characters (e.g. Cyrillic, Arabic)
            result = re.sub(r'[^\u0590-\u05FFa-zA-Z0-9\s\.,!\?\'"\(\)\/\-%\$\u20aa\U0001F000-\U0001FFFF]', '', result)
            result = re.sub(r'\s+', ' ', result).strip()

            logger.info(f"Gemini translation: '{text[:40]}...' → '{result[:40]}...'")
            return result
        
        # All retries exhausted
        logger.warning("Gemini rate limit persisted after 3 retries for '%s'", text[:30])
        
    except Exception as e:
        logger.warning("Gemini translation failed for '%s': %s. Falling back to Google Translate.", text[:30], e)
        # Fallback to Google Translate
        try:
            encoded_text = urllib.parse.quote(text)
            url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={source}&tl={target}&dt=t&q={encoded_text}"
            resp = requests.get(url, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if data and data[0] and data[0][0] and data[0][0][0]:
                return data[0][0][0]
        except Exception as e2:
            logger.warning("Fallback translation also failed: %s", e2)
    return text

def contains_hebrew(text: str) -> bool:
    """Check if the text contains any Hebrew characters."""
    return bool(re.search(r'[\u0590-\u05FF]', text))

def format_price(price: Optional[float], is_hebrew: bool) -> str:
    """Format price with the appropriate currency symbol."""
    if price is None:
        return ""
    if is_hebrew:
        return f"{price:.2f} ₪"
    else:
        return f"${price:.2f}"

def get_random_emoji() -> str:
    """Return a random emoji from the user's preferred set."""
    import random
    emojis = ["🚀", "🔥", "🛍️", "✔️", "💡", "⚡️"]
    return random.choice(emojis)

def format_caption(product: dict, template: str) -> str:
    """Format a caption using template tags like {title}, {price}, etc."""
    if not template:
        return ""
    
    # Map product keys to tag values
    # If lang is explicitly passed in product, use it. Otherwise detect from title.
    is_hebrew = product.get("lang") == "he" or contains_hebrew(str(product.get("title", "")))
    
    tags = {
        "{title}": product.get("title", ""),
        "{price}": format_price(product.get("price"), is_hebrew),
        "{original_price}": format_price(product.get("original_price"), is_hebrew),
        "{discount}": product.get("discount", ""),
        "{link}": product.get("affiliate_link", ""),
        "{emoji}": get_random_emoji(),
        "{code}": product.get("id", ""),
    }
    
    caption = template
    for tag, val in tags.items():
        caption = caption.replace(tag, str(val) if val is not None else "")
    
    return caption

def clean_image_url(url: str) -> str:
    """Remove thumbnail suffixes from AliExpress image URLs to get full-size images and ensure https."""
    if not url:
        return url
    if url.startswith("//"):
        url = "https:" + url
    # AliExpress images often have suffixes like .jpg_350x350.jpg or .jpg_Q90.jpg
    # We remove everything after the first known image extension to get the original high-res file.
    return re.sub(r'(\.jpg|\.png|\.webp|\.jpeg)_.*$', r'\1', url)

def excel_to_csv_data(file_path: str) -> list[dict]:
    """Read an Excel file (.xls, .xlsx) and return a list of dictionaries (rows)."""
    import openpyxl
    from pathlib import Path

    p = Path(file_path)
    if not p.exists():
        logger.error("File not found: %s", file_path)
        return []

    ext = p.suffix.lower()
    try:
        if ext == '.xls':
            import xlrd
            wb = xlrd.open_workbook(file_path)
            sheet = wb.sheet_by_index(0)
            headers = [str(sheet.cell_value(0, c)).strip() for c in range(sheet.ncols)]
            data = []
            for r in range(1, sheet.nrows):
                values = [sheet.cell_value(r, c) for c in range(sheet.ncols)]
                if any(values):
                    data.append(dict(zip(headers, values)))
            return data
        else:
            wb = openpyxl.load_workbook(file_path, data_only=True)
            sheet = wb.active
            
            # Get headers
            rows = list(sheet.rows)
            if not rows:
                return []
                
            headers = [str(cell.value).strip() if cell.value else "" for cell in rows[0]]
            
            data = []
            for row in rows[1:]:
                values = [cell.value for cell in row]
                if any(values): # Skip empty rows
                    data.append(dict(zip(headers, values)))
            
            return data
    except Exception as e:
        logger.error("Failed to read Excel file %s: %s", file_path, e)
        return []

def download_image(url: str, save_dir: str = "temp_images", ali_id: str = None) -> str:
    """Download image to a local directory and return the absolute path."""
    import requests
    from urllib.parse import urlparse
    import os
    import logging

    logger = logging.getLogger(__name__)
    
    if not os.path.exists(save_dir):
        os.makedirs(save_dir)
        
    # Clean the URL (remove parameters)
    clean_url = url.split("?")[0]
    ext = os.path.splitext(urlparse(clean_url).path)[1] or ".jpg"
    
    if ali_id:
        filename = f"{ali_id}{ext}"
    else:
        # Use a hash of the clean URL for a unique but stable filename
        import hashlib
        filename = f"img_{hashlib.md5(clean_url.encode()).hexdigest()[:10]}{ext}"
        
    save_path = os.path.join(os.path.abspath(save_dir), filename)
    
    # Check if already exists to avoid redundant downloads
    if os.path.exists(save_path):
        return save_path

    try:
        response = requests.get(url, stream=True, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        with open(save_path, "wb") as f:
            for chunk in response.iter_content(1024):
                f.write(chunk)
        logger.info(f"Downloaded image to {save_path}")
        return save_path
    except Exception as e:
        logger.error(f"Failed to download image from {url}: {e}")
        return ""
