"""QuotationItem ORM model with snapshotted product specifications."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.custom_pricing_detail import CustomPricingDetail
    from app.models.product import Product
    from app.models.quotation_revision import QuotationRevision


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class QuotationItem(Base):
    """Line item belonging to a specific quotation revision."""

    __tablename__ = "quotation_items"
    __table_args__ = (
        UniqueConstraint("revision_id", "serial_number", name="uq_revision_item_serial"),
        CheckConstraint("serial_number >= 1", name="ck_items_serial_positive"),
        CheckConstraint("quantity > 0", name="ck_items_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_items_unit_price_non_negative"),
        CheckConstraint("line_amount >= 0", name="ck_items_line_amount_non_negative"),
        CheckConstraint("gst_rate >= 0 AND gst_rate <= 100", name="ck_items_gst_rate_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision_id: Mapped[int] = mapped_column(
        ForeignKey("quotation_revisions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    serial_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    description_snapshot: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dimensions_snapshot: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    material_snapshot: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    grade_snapshot: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    thickness_snapshot: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(30), nullable=False, default="Nos")
    gst_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("18.00"), server_default="18.00"
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    is_custom_product: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    revision: Mapped["QuotationRevision"] = relationship(back_populates="items")
    product: Mapped[Optional["Product"]] = relationship(back_populates="quotation_items")
    custom_pricing_detail: Mapped[Optional["CustomPricingDetail"]] = relationship(
        back_populates="quotation_item",
        uselist=False,
        passive_deletes=True,
    )
