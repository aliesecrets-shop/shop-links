import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))

from db_manager import get_db, Product, PostLog

db = get_db()
try:
    deleted_postlogs = db.query(PostLog).delete()
    deleted_prods = db.query(Product).delete()
    db.commit()
    print(f"Deleted {deleted_prods} products and {deleted_postlogs} post logs.")
except Exception as e:
    db.rollback()
    print("Error:", e)
finally:
    db.close()
