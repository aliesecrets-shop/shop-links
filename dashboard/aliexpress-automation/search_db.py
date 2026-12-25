import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))
from db_manager import get_db, Product

def search_product():
    db = get_db()
    try:
        products = db.query(Product).filter(Product.title.like("%4K Digital Camera%")).all()
        if not products:
            print("Product not found.")
            return
        for p in products:
            print(f"ID: {p.id}")
            print(f"Title: {p.title}")
            print(f"Image Path: {p.image_path}")
            print(f"Path Exists: {Path(p.image_path).exists() if p.image_path else False}")
            print("-" * 20)
    finally:
        db.close()

if __name__ == "__main__":
    search_product()
