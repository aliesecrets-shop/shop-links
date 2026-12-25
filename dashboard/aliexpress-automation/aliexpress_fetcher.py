"""
aliexpress_fetcher.py — Scrape trending products from AliExpress
and generate affiliate links. Downloads product images locally.
"""

import hashlib
import logging
import re
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode, urlparse

import requests
from playwright.sync_api import sync_playwright

from config import TEMP_IMAGES_DIR, get_setting
from db_manager import add_product
from utils import (
    clean_image_url, 
    contains_hebrew, 
    format_caption, 
    format_price, 
    translate_text,
    download_image
)

logger = logging.getLogger(__name__)

# ─── Constants ──────────────────────────────────────────────────────────────────
ALIEXPRESS_TRENDING_URL = "https://www.aliexpress.com/popular.html"
ALIEXPRESS_BESTSELLERS_URL = (
    "https://www.aliexpress.com/w/wholesale-gadget.html?SortType=total_tranpro_desc"
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def _generate_affiliate_link(original_url: str) -> str:
    """Append the affiliate tag if needed, but preserve existing affiliate links."""
    # If the link already seems to be an affiliate link (s.click or has aff_ markers), return as is
    if "s.click.aliexpress.com" in original_url or "aff_fcid" in original_url or "sk=" in original_url:
        return original_url

    tag = get_setting("affiliate_tag") or "yourAffTag-20"
    # Clean up the URL
    parsed = urlparse(original_url)
    base = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    params = {"aff_fcid": tag, "sk": tag}
    return f"{base}?{urlencode(params)}"


    return f"{base}?{urlencode(params)}"


def _extract_product_id(url: str) -> str:

    """Extract the numeric product ID from an AliExpress URL."""
    match = re.search(r"/item/(\d+)\.html", url)
    if match:
        return match.group(1)
    # Fallback: hash the URL
    return hashlib.md5(url.encode()).hexdigest()[:12]


def fetch_trending_products(count: int = 5) -> list[dict]:
    """
    Scrape AliExpress best-sellers page for trending products.
    Downloads images and saves products to the database.
    Returns a list of product dicts with keys:
        aliexpress_id, title, price, image_path, affiliate_link, source_url
    """
    products = []
    logger.info("Fetching up to %d trending products from AliExpress...", count)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=USER_AGENT,
                viewport={"width": 1920, "height": 1080},
            )
            page = context.new_page()

            page.goto(ALIEXPRESS_BESTSELLERS_URL, wait_until="domcontentloaded", timeout=30000)
            time.sleep(3)

            # Scroll to load more products
            for _ in range(3):
                page.mouse.wheel(0, 800)
                time.sleep(1)

            # Extract product cards
            cards = page.query_selector_all(
                'a[href*="/item/"][class*="product"], '
                'div[class*="product-card"], '
                'a[href*="/item/"]'
            )

            seen_ids = set()
            for card in cards:
                if len(products) >= count:
                    break

                try:
                    # Get the product link
                    link_el = card if card.get_attribute("href") else card.query_selector("a[href*='/item/']")
                    if not link_el:
                        continue
                    href = link_el.get_attribute("href") or ""
                    if "/item/" not in href:
                        continue

                    # Normalise URL
                    if href.startswith("//"):
                        href = "https:" + href
                    elif href.startswith("/"):
                        href = "https://www.aliexpress.com" + href

                    ali_id = _extract_product_id(href)
                    if ali_id in seen_ids:
                        continue
                    seen_ids.add(ali_id)

                    # Title
                    title_el = card.query_selector(
                        'h1, h2, h3, [class*="title"], [class*="name"]'
                    )
                    title = (title_el.inner_text().strip() if title_el else "").replace("\n", " ")
                    if not title:
                        title = card.inner_text().strip()[:120]
                    if not title:
                        continue

                    # Current Price
                    price_el = card.query_selector('[class*="price-current"], [class*="sale-price"], [class*="price"], [class*="cost"]')
                    price_text = price_el.inner_text().strip() if price_el else ""
                    price_match = re.search(r"[\d,.]+", price_text.replace(",", ""))
                    price = float(price_match.group()) if price_match else None

                    # Original Price and Discount
                    orig_price_el = card.query_selector('del, [class*="original"], [class*="old-price"], [class*="discount"]')
                    orig_price_text = orig_price_el.inner_text().strip() if orig_price_el else ""
                    orig_match = re.search(r"[\d,.]+", orig_price_text.replace(",", ""))
                    original_price = float(orig_match.group()) if orig_match else None

                    discount = None
                    if price and original_price and original_price > price:
                        discount_pct = int(((original_price - price) / original_price) * 100)
                        discount = f"{discount_pct}%"
                    elif orig_price_el and "%" in orig_price_text:
                        disc_match = re.search(r"(\d+)%", orig_price_text)
                        if disc_match:
                            discount = f"{disc_match.group(1)}%"

                    # Image
                    img_el = card.query_selector("img[src]")
                    img_url = img_el.get_attribute("src") if img_el else None
                    if img_url:
                        if img_url.startswith("//"):
                            img_url = "https:" + img_url
                        # Ensure we get the high-res original image
                        img_url = clean_image_url(img_url)

                    # Download image
                    image_path = None
                    if img_url:
                        image_path = download_image(img_url, ali_id=ali_id)

                    # Generate affiliate link
                    aff_link = _generate_affiliate_link(href)

                    # Save to DB
                    db_product = add_product(
                        aliexpress_id=ali_id,
                        title=title,
                        price=price,
                        original_price=original_price,
                        discount=discount,
                        image_path=image_path,
                        image_url=img_url,
                        affiliate_link=aff_link,
                        source_url=href,
                    )

                    products.append(
                        {
                            "id": db_product.id,
                            "aliexpress_id": ali_id,
                            "title": title,
                            "price": price,
                            "original_price": original_price,
                            "discount": discount,
                            "image_path": image_path,
                            "affiliate_link": aff_link,
                            "source_url": href,
                        }
                    )
                    logger.info("Found product: %s", title[:60])

                except Exception as e:
                    logger.warning("Error parsing product card: %s", e)
                    continue

            browser.close()

    except Exception as e:
        logger.error("Fatal error during AliExpress scraping: %s", e)

    logger.info("Fetched %d products.", len(products))
    return products
