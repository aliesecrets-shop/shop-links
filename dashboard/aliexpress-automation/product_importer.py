"""
product_importer.py — Import products from CSV or Excel files into the local database.
"""

import csv
import logging
from pathlib import Path
from typing import Optional
import hashlib
import re

from db_manager import add_product
from utils import excel_to_csv_data, clean_image_url, download_image

logger = logging.getLogger(__name__)

# Flexible column mapping (list of possible names)
COLUMNS = {
    "title": ["Product Name", "Product Desc", "Title", "Name", "Desc", "Subject"],
    "original_price": ["OriginalPrice", "Origin Price", "Original Price", "Old Price", "Price Before", "MSRP"],
    "price": ["SalePrice", "Discount Price", "Price", "Current Price", "Sale Price", "Amount"],
    "discount": ["Discount(%)", "Discount", "Off", "Saving", "Reduction"],
    "affiliate_link": ["Tracking url", "Tracking", "Promotion Url", "Affiliate Link", "Product link", "Link", "URL", "Ali Link", "Code Promotion Url"],
    "image_url": ["Product Image Url", "Image Url", "Image", "Photo", "Pic", "Img"],
}

def import_products(file_path: str) -> int:
    """
    Read products from CSV or Excel and add to database. 
    Returns the number of products successfully imported.
    """
    # Clean path (strip quotes if pasted)
    file_path = file_path.strip().strip('"').strip("'")
    p = Path(file_path)
    if not p.exists():
        logger.error("File not found: %s", file_path)
        return 0

    ext = p.suffix.lower()
    if ext in ('.xlsx', '.xls'):
        rows = excel_to_csv_data(file_path)
    elif ext == '.csv':
        rows = _read_csv(file_path)
    else:
        logger.error("Unsupported file format: %s", ext)
        return 0

    imported_count = 0
    if rows:
        headers = list(rows[0].keys())
        logger.info("Keys found in file: %s", headers)
        try:
            with open("static/debug_headers.txt", "w", encoding="utf-8") as f:
                f.write(", ".join(headers))
        except: pass

    for row in rows:
        try:
            # Flexible mapping helper
            def get_val(key):
                # 1. Direct match
                for possible_name in COLUMNS[key]:
                    if possible_name in row: return row[possible_name]
                
                # 2. Normalized match (lowercase, no spaces, no underscores)
                def normalize(s):
                    return re.sub(r'[^a-z0-9]', '', str(s).lower())

                row_norm_keys = {normalize(k): k for k in row.keys() if k}
                for possible_name in COLUMNS[key]:
                    norm_possible = normalize(possible_name)
                    if norm_possible in row_norm_keys:
                        return row[row_norm_keys[norm_possible]]
                
                # 3. Content matching fallback
                if key == "image_url":
                    for k, v in row.items():
                        if v and isinstance(v, str) and (v.startswith("http") or v.startswith("//")) and (".jpg" in v or ".png" in v):
                            logger.info(f"Matched {key} via content matching on column '{k}'")
                            return v
                
                logger.debug(f"Could not find value for key: {key}")
                return ""

            title = get_val("title")
            if not title:
                continue
                
            # Clean prices
            def _parse_price(val):
                if val is None or val == "": return None
                try:
                    # Remove currency symbols and commas
                    clean_val = re.sub(r'[^\d.]', '', str(val).replace(",", ""))
                    return float(clean_val) if clean_val else None
                except: return None

            orig_price = _parse_price(get_val("original_price"))
            price = _parse_price(get_val("price"))
            
            # Robust discount parsing - handle numeric and string percentages
            discount_val = get_val("discount")
            if discount_val is None or discount_val == "":
                discount = ""
            else:
                discount = str(discount_val).strip()
                # If it's just a number, append % for consistency if it's high enough to be a percentage
                if discount.replace('.', '').isdigit() and not discount.endswith('%'):
                    try:
                        d_num = float(discount)
                        if 0 < d_num <= 100:
                            discount = f"{int(d_num)}%" if d_num.is_integer() else f"{d_num}%"
                    except: pass

            aff_link = str(get_val("affiliate_link")).strip()
            
            img_url = clean_image_url(str(get_val("image_url")).strip())
            if not img_url:
                logger.warning(f"No image URL found for product: {title}")

            
            img_path = download_image(img_url) if img_url else None

            # Generate unique ID
            ali_id = hashlib.md5((title + aff_link).encode()).hexdigest()[:12]

            add_product(
                aliexpress_id=ali_id,
                title=title,
                price=price,
                original_price=orig_price,
                discount=discount,
                image_url=img_url,
                image_path=img_path, # Now populated!
                affiliate_link=aff_link,
                source_url=aff_link,
            )
            logger.info(f"Imported: {title} (ID: {ali_id})")
            imported_count += 1
        except Exception as e:
            logger.warning("Failed to import row: %s", e)
            continue
            
    logger.info("Successfully imported %d products from %s.", imported_count, p.name)
    return imported_count

def _read_csv(file_path: str) -> list[dict]:
    """Helper to read CSV with handling for BOM."""
    try:
        data = []
        with open(file_path, mode='r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                data.append(row)
        return data
    except Exception as e:
        logger.error("Error reading CSV %s: %s", file_path, e)
        return []
