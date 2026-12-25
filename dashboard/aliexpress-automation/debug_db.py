import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))
from db_manager import get_db, Product

def debug_product():
    db = get_db()
    try:
        # Get the latest 5 products
        products = db.query(Product).order_by(Product.id.desc()).limit(5).all()
        for p in products:
            print(f"ID: {p.id}")
            print(f"Title: {p.title[:50]}...")
            print(f"Image URL: {p.image_url}")
            print(f"Image Path: {p.image_path}")
            print(f"Path Exists: {Path(p.image_path).exists() if p.image_path else False}")
            print("-" * 20)
    finally:
        db.close()

if __name__ == "__main__":
    debug_product()
