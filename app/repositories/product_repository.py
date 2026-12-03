"""Database operations for Product records."""

from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.product import Product
from app.schemas.product import ProductFormSchema


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcard characters for safe parameterized matching."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ProductRepository:
    """Encapsulates all SQLAlchemy queries for Product."""

    @staticmethod
    def get_by_id(db: Session, product_id: int) -> Optional[Product]:
        return db.get(Product, product_id)

    @staticmethod
    def get_by_code(
        db: Session,
        product_code: str,
        *,
        exclude_id: Optional[int] = None,
    ) -> Optional[Product]:
        stmt = select(Product).where(func.upper(Product.product_code) == product_code.strip().upper())
        if exclude_id is not None:
            stmt = stmt.where(Product.id != exclude_id)
        return db.scalar(stmt)

    @staticmethod
    def get_distinct_categories(db: Session) -> list[str]:
        stmt = select(Product.category).distinct().order_by(Product.category.asc())
        return [cat for cat in db.scalars(stmt).all() if cat]

    @staticmethod
    def list_products(
        db: Session,
        *,
        status: str = "active",
        category: str = "",
        product_type: str = "",
        search: str = "",
        page: int = 1,
        page_size: int = 10,
    ) -> tuple[list[Product], int]:
        stmt = select(Product)

        if status == "active":
            stmt = stmt.where(Product.is_active.is_(True))
        elif status == "inactive":
            stmt = stmt.where(Product.is_active.is_(False))

        if category.strip():
            stmt = stmt.where(Product.category == category.strip())

        if product_type.strip():
            stmt = stmt.where(Product.product_type == product_type.strip())

        trimmed_search = search.strip()
        if trimmed_search:
            pattern = f"%{_escape_like(trimmed_search)}%"
            stmt = stmt.where(
                or_(
                    Product.product_code.ilike(pattern, escape="\\"),
                    Product.product_name.ilike(pattern, escape="\\"),
                    Product.description.ilike(pattern, escape="\\"),
                    Product.category.ilike(pattern, escape="\\"),
                    Product.material.ilike(pattern, escape="\\"),
                )
            )

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int(db.scalar(count_stmt) or 0)

        offset = (page - 1) * page_size
        items_stmt = (
            stmt.order_by(Product.product_name.asc(), Product.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

    @staticmethod
    def find_similar_names(
        db: Session,
        *,
        product_name: str,
        exclude_id: Optional[int] = None,
    ) -> list[Product]:
        cleaned = product_name.strip()
        if not cleaned:
            return []
        pattern = f"%{_escape_like(cleaned)}%"
        stmt = select(Product).where(Product.product_name.ilike(pattern, escape="\\"))
        if exclude_id is not None:
            stmt = stmt.where(Product.id != exclude_id)
        return list(db.scalars(stmt.limit(10)).all())

    @staticmethod
    def create(db: Session, data: ProductFormSchema) -> Product:
        payload = data.model_dump(exclude={"price_classification"})
        product = Product(
            **payload,
            is_sample_price=data.is_sample_price,
            is_active=True,
        )
        db.add(product)
        db.commit()
        db.refresh(product)
        return product

    @staticmethod
    def update(db: Session, product: Product, data: ProductFormSchema) -> Product:
        payload = data.model_dump(exclude={"price_classification"})
        for field_name, value in payload.items():
            setattr(product, field_name, value)
        product.is_sample_price = data.is_sample_price
        db.commit()
        db.refresh(product)
        return product

    @staticmethod
    def set_active_status(db: Session, product: Product, is_active: bool) -> Product:
        product.is_active = is_active
        db.commit()
        db.refresh(product)
        return product
