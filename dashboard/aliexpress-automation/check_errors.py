
import sys
from pathlib import Path
# Add project root to sys.path
sys.path.append(str(Path(__file__).parent))

from db_manager import get_db, PostLog, Product
from sqlalchemy import desc

def check_errors():
    db = get_db()
    try:
        # Get the latest 20 logs with errors
        logs = db.query(PostLog, Product).outerjoin(Product, PostLog.product_id == Product.id).filter(PostLog.status == "failed").order_by(desc(PostLog.posted_at)).limit(20).all()
        
        if not logs:
            print("No failed posts found in the log.")
            return

        print(f"{'Platform':<15} | {'Title':<40} | {'Error'}")
        print("-" * 100)
        for log, product in logs:
            title = product.title[:37] + "..." if product and product.title else "Unknown"
            print(f"{log.platform:<15} | {title:<40} | {log.error_msg}")
            
    finally:
        db.close()

if __name__ == "__main__":
    check_errors()
