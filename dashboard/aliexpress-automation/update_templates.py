import json

with open('data/settings.json', 'r', encoding='utf-8') as f:
    settings = json.load(f)

settings['caption_template_en'] = """🔗 Direct Link: {link}
🔥 Code: {code} 👇

{emoji} {title}

💰 Original Price: {original_price}
🔥 Sale Price: {price}
📉 Discount: {discount}

🛍️ View all deals on our site: https://aliesecrets-shop.github.io/shop-links/"""

settings['caption_template'] = """🔗 קישור ישיר: {link}
🔥 קוד פריט: {code} 👇

{emoji} {title}

💰 מחיר מקורי: {original_price}
🔥 מחיר סופי: {price}
📉 הנחה: {discount}

🛍️ לכל המבצעים שלנו: https://aliesecrets-shop.github.io/shop-links/"""

with open('data/settings.json', 'w', encoding='utf-8') as f:
    json.dump(settings, f, indent=2, ensure_ascii=False)

print("Updated settings.json templates!")
