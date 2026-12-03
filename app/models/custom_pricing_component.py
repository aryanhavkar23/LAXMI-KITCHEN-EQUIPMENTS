"""CustomPricingComponent ORM model for structured multi-entry pricing factors."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.custom_pricing_detail import CustomPricingDetail

COMPONENT_CATEGORIES: tuple[str, ...] = (
    "MATERIAL",
    "LABOUR",
    "ACCESSORY",
    "WELDING_FINISHING",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CustomPricingComponent(Base):
    """Structured component row for materials, labour, accessories, or welding/finishing."""

    __tablename__ = "custom_pricing_components"
    __table_args__ = (
        CheckConstraint(
            "component_category IN ('MATERIAL', 'LABOUR', 'ACCESSORY', 'WELDING_FINISHING')",
            name="ck_pricing_components_valid_category",
        ),
        CheckConstraint(
            "quantity IS NULL OR quantity >= 0",
            name="ck_pricing_components_qty_non_negative",
        ),
        CheckConstraint(
            "unit_cost IS NULL OR unit_cost >= 0",
            name="ck_pricing_components_unit_cost_non_negative",
        ),
        CheckConstraint(
            "total_cost IS NULL OR total_cost >= 0",
            name="ck_pricing_components_total_cost_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    custom_pricing_id: Mapped[int] = mapped_column(
        ForeignKey("custom_pricing_details.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    component_category: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    item_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    material_grade: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    total_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    custom_pricing: Mapped["CustomPricingDetail"] = relationship(back_populates="components")
