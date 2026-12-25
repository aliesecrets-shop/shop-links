import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))

from telegram_poster import test_telegram_connection, post_to_telegram
import logging

logging.basicConfig(level=logging.INFO)

print("1. Testing connection (getMe)...")
print(test_telegram_connection())

print("\n2. Testing post_to_telegram (Text only)...")
# dummy product
product = {"title": "Test Product", "price": "10.00", "affiliate_link": "http://example.com"}
print(post_to_telegram(product, caption="Test caption from script"))

import os
import glob
print("\n4. Testing post_to_telegram with a REAL image...")
logs_images = glob.glob(str(Path(__file__).parent / "logs" / "*.png"))
if logs_images:
    real_img = logs_images[0]
    product_img_real = {"title": "Real Image Test", "price": "10.00", "affiliate_link": "http://example.com", "image_path": real_img}
    print(post_to_telegram(product_img_real, caption="Test caption with REAL image"))
else:
    print("No images found to test.")
