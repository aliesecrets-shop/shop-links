import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))
from db_manager import get_db, PostLog, Product

def check_recent_posts():
    db = get_db()
    try:
        logs = db.query(PostLog, Product).outerjoin(Product, PostLog.product_id == Product.id).order_by(PostLog.posted_at.desc()).limit(15).all()
        print(f"{'Time':<20} | {'Platform':<12} | {'Status':<10} | {'Product Title'}")
        print("-" * 80)
        for log, product in logs:
            title = product.title[:40] if product else "Unknown"
            print(f"{log.posted_at.strftime('%Y-%m-%d %H:%M'):<20} | {log.platform:<12} | {log.status:<10} | {title}")
    finally:
        db.close()

if __name__ == "__main__":
    check_recent_posts()
