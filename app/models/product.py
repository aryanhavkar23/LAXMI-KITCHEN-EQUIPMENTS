"""Product ORM model."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.quotation_item import QuotationItem

PRODUCT_TYPES: tuple[str, ...] = (
    "STANDARD_MANUFACTURED",
    "CONFIGURABLE_MANUFACTURED",
    "CUSTOM_MANUFACTURED",
    "BOUGHT_OUT",
    "SERVICE",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Product(Base):
    """Represents a product or service in the sample catalogue."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("length(trim(product_code)) > 0", name="ck_products_code_not_empty"),
        CheckConstraint("length(trim(product_name)) > 0", name="ck_products_name_not_empty"),
        CheckConstraint(
            "sample_unit_price IS NULL OR sample_unit_price >= 0",
            name="ck_products_sample_price_non_negative",
        ),
        CheckConstraint(
            "product_type IN ('STANDARD_MANUFACTURED', 'CONFIGURABLE_MANUFACTURED', "
            "'CUSTOM_MANUFACTURED', 'BOUGHT_OUT', 'SERVICE')",
            name="ck_products_valid_type",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    product_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    material: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    stainless_steel_grade: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    dimensions: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    sheet_thickness: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    default_unit: Mapped[str] = mapped_column(String(30), nullable=False, default="Nos")
    sample_unit_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    is_sample_price: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )
    warranty_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    quotation_items: Mapped[list["QuotationItem"]] = relationship(
        back_populates="product",
        passive_deletes=True,
    )
