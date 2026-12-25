
import os
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.append(str(Path(__file__).parent))

import sys
if sys.stdout.encoding != 'utf-8':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')


from product_importer import import_products
from db_manager import init_db, get_recent_products, clear_all_products
from automation_engine import _format_post_caption
import csv

def test_import_and_formatting():
    init_db()
    clear_all_products()
    
    # Create a dummy CSV with Hebrew title and a real image link
    csv_content = [
        ["Product Name", "Product Image Url", "OriginalPrice", "Discount(%)", "SalePrice", "Tracking url"],
        ["תיק נשים יוקרתי", "https://picsum.photos/200/300", "100.00", "20", "80.00", "https://s.click.aliexpress.com/e/_imported"]
    ]
    
    csv_path = "test_import_he.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(csv_content)
        
    print(f"Importing from {csv_path}...")
    import_products(csv_path)
    
    products = get_recent_products(limit=1)
    product = products[0]
    
    # Image Verification
    print(f"\n--- Checking Image for Product: {product.title} ---")
    print(f"Image URL: {product.image_url}")
    print(f"Image Path: {product.image_path}")
    
    assert product.image_path is not None, "Image path should be populated"
    assert os.path.exists(product.image_path), f"Image file should exist at {product.image_path}"
    print("✅ Image download verified.")

    product_dict = {
        "id": product.id,
        "title": product.title,
        "price": product.price,
        "original_price": product.original_price,
        "discount": product.discount,
        "image_path": product.image_path,
        "image_url": product.image_url,
        "affiliate_link": product.affiliate_link
    }
    
    print("\n--- Testing Hebrew-to-English Translation ---")
    # For Facebook Page, we want it in English even if input was Hebrew
    eng_caption = _format_post_caption(product_dict, lang="en")
    print("English Caption (from Hebrew input):")
    print(eng_caption)
    
    # Check if a few common English words appear in the translated title (e.g., Luxury, Women, Bag)
    # The actual translation might vary, but it should NOT be Hebrew.
    from utils import contains_hebrew
    assert not contains_hebrew(eng_caption.split('\n')[0]), "Title should not be Hebrew in English caption"
    assert "https://s.click.aliexpress.com/e/_imported" in eng_caption, "Link should be preserved"

    print("\n--- Testing Hebrew Posting (Stay Hebrew) ---")
    heb_caption = _format_post_caption({"title": product.title, "price": product.price, "original_price": product.original_price, "discount": product.discount, "affiliate_link": product.affiliate_link}, lang="he")
    print("Hebrew Caption:")
    print(heb_caption)
    assert contains_hebrew(heb_caption.split('\n')[0]), "Title should be Hebrew in Hebrew caption"
    
    print("\n✅ Verification successful!")
    
    # Cleanup
    if os.path.exists(csv_path):
        os.remove(csv_path)

if __name__ == "__main__":
    test_import_and_formatting()
