"""
db_manager.py — SQLite database via SQLAlchemy.
Tracks fetched products and posting history to prevent double-posting.
"""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
    func,
)
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from config import DB_PATH

# ─── Engine & Session ───────────────────────────────────────────────────────────
engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
    echo=False,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


# ─── Models ─────────────────────────────────────────────────────────────────────
class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    aliexpress_id = Column(String(64), unique=True, nullable=False, index=True)
    title = Column(String(512), nullable=False)
    price = Column(Float, nullable=True)
    original_price = Column(Float, nullable=True)
    discount = Column(String(32), nullable=True)
    image_path = Column(Text, nullable=True)
    image_url = Column(Text, nullable=True)
    affiliate_link = Column(Text, nullable=True)
    source_url = Column(Text, nullable=True)
    created_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )


class PostLog(Base):
    __tablename__ = "post_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, nullable=False, index=True)
    platform = Column(String(32), nullable=False)  # telegram / facebook / instagram
    status = Column(String(16), nullable=False, default="pending")  # pending/success/failed
    posted_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )
    error_msg = Column(Text, nullable=True)


# ─── Helpers ────────────────────────────────────────────────────────────────────
def init_db() -> None:
    """Create all tables if they don't exist."""
    Base.metadata.create_all(bind=engine)


def get_db() -> Session:
    """Return a new DB session (caller must close)."""
    return SessionLocal()


def add_product(
    aliexpress_id: str,
    title: str,
    price: Optional[float] = None,
    original_price: Optional[float] = None,
    discount: Optional[str] = None,
    image_path: Optional[str] = None,
    image_url: Optional[str] = None,
    affiliate_link: Optional[str] = None,
    source_url: Optional[str] = None,
) -> Product:
    """Insert a product if it doesn't already exist; return the Product row."""
    db = SessionLocal()
    try:
        existing = (
            db.query(Product)
            .filter(Product.aliexpress_id == aliexpress_id)
            .first()
        )
        if existing:
            return existing
        product = Product(
            aliexpress_id=aliexpress_id,
            title=title,
            price=price,
            original_price=original_price,
            discount=discount,
            image_path=image_path,
            image_url=image_url,
            affiliate_link=affiliate_link,
            source_url=source_url,
        )
        db.add(product)
        db.commit()
        db.refresh(product)
        return product
    finally:
        db.close()


def is_posted(product_id: int, platform: str) -> bool:
    """Check whether a product has already been successfully posted to a platform."""
    db = SessionLocal()
    try:
        return (
            db.query(PostLog)
            .filter(
                PostLog.product_id == product_id,
                PostLog.platform == platform,
                PostLog.status == "success",
            )
            .first()
            is not None
        )
    finally:
        db.close()


def log_post(
    product_id: int,
    platform: str,
    status: str = "success",
    error_msg: Optional[str] = None,
) -> PostLog:
    """Record a posting attempt."""
    db = SessionLocal()
    try:
        entry = PostLog(
            product_id=product_id,
            platform=platform,
            status=status,
            error_msg=error_msg,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry
    finally:
        db.close()


def get_post_history(limit: int = 100, platform: Optional[str] = None) -> list[dict]:
    """Return recent post logs joined with product info."""
    db = get_db()
    try:
        query = (
            db.query(PostLog, Product)
            .outerjoin(Product, PostLog.product_id == Product.id)
            .order_by(PostLog.posted_at.desc())
        )
        if platform:
            query = query.filter(PostLog.platform == platform)
        rows = query.limit(limit).all()
        result = []
        for log, product in rows:
            result.append(
                {
                    "id": log.id,
                    "product_id": log.product_id,
                    "aliexpress_id": product.aliexpress_id if product else None,
                    "product_title": product.title if product else "Unknown",
                    "platform": log.platform,
                    "status": log.status,
                    "posted_at": log.posted_at.isoformat() + "Z" if log.posted_at else None,
                    "error_msg": log.error_msg,
                }
            )
        return result
    finally:
        db.close()


def get_stats() -> dict:
    """Return aggregate posting statistics."""
    db = get_db()
    try:
        from sqlalchemy import func, distinct
        total_products = db.query(func.count(Product.id)).scalar() or 0
        
        # Distinct products that have been successfully posted
        posted_products = (
            db.query(func.count(distinct(Product.id)))
            .join(PostLog, Product.id == PostLog.product_id)
            .filter(PostLog.status == "success")
            .scalar()
            or 0
        )
        remaining_products = max(0, total_products - posted_products)

        total_posts = db.query(func.count(PostLog.id)).scalar() or 0
        successful = (
            db.query(func.count(PostLog.id))
            .filter(PostLog.status == "success")
            .scalar()
            or 0
        )
        failed = (
            db.query(func.count(PostLog.id))
            .filter(PostLog.status == "failed")
            .scalar()
            or 0
        )

        return {
            "total_products": total_products,
            "posted_products": posted_products,
            "remaining_products": remaining_products,
            "total_posts": total_posts,
            "successful": successful,
            "failed": failed,
            "success_rate": round(successful / total_posts * 100, 1) if total_posts else 0,
        }
    finally:
        db.close()


def get_unposted_products(platform: str, limit: int = 5) -> list[Product]:
    """Return products that have NOT been successfully posted to the given platform."""
    db = SessionLocal()
    try:
        posted_ids = (
            db.query(PostLog.product_id)
            .filter(PostLog.platform == platform, PostLog.status == "success")
            .subquery()
        )
        products = (
            db.query(Product)
            .filter(~Product.id.in_(posted_ids))
            .order_by(Product.created_at.desc())
            .limit(limit)
            .all()
        )
        # Detach from session so they can be used after close
        for p in products:
            db.expunge(p)
        return products
    finally:
        db.close()

def get_recent_products(limit: int = 100):
    """Return the latest N products added to the database."""
    db = SessionLocal()
    try:
        products = db.query(Product).order_by(Product.id.desc()).limit(limit).all()
        for p in products:
            db.expunge(p)
        return products
    finally:
        db.close()

def clear_all_products():
    """Delete all products and logs from the database."""
    db = SessionLocal()
    try:
        db.query(PostLog).delete()
        db.query(Product).delete()
        db.commit()
    finally:
        db.close()
