"""CustomPricingDetail ORM model capturing the 11 custom pricing factors."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.custom_pricing_component import CustomPricingComponent
    from app.models.custom_pricing_history import CustomPricingHistory
    from app.models.quotation_item import QuotationItem

PRICING_STATUSES: tuple[str, ...] = (
    "NOT_STARTED",
    "IN_PROGRESS",
    "PENDING_APPROVAL",
    "APPROVED",
    "REJECTED",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CustomPricingDetail(Base):
    """Stores estimator-entered custom pricing inputs and manual final price."""

    __tablename__ = "custom_pricing_details"
    __table_args__ = (
        CheckConstraint(
            "manual_final_price IS NULL OR manual_final_price >= 0",
            name="ck_custom_pricing_final_price_non_negative",
        ),
        CheckConstraint(
            "(material_cost IS NULL OR material_cost >= 0) "
            "AND (labour_fabrication_cost IS NULL OR labour_fabrication_cost >= 0) "
            "AND (accessories_components_cost IS NULL OR accessories_components_cost >= 0) "
            "AND (transportation_cost IS NULL OR transportation_cost >= 0) "
            "AND (welding_finishing_cost IS NULL OR welding_finishing_cost >= 0) "
            "AND (installation_cost IS NULL OR installation_cost >= 0)",
            name="ck_custom_pricing_costs_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quotation_item_id: Mapped[int] = mapped_column(
        ForeignKey("quotation_items.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )

    # 11 owner-confirmed pricing input factors (data-capture only; no auto formula)
    material_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    product_dimensions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sheet_thickness: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    labour_fabrication_cost: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    previous_similar_product_reference: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    accessories_components_cost: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    transportation_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    welding_finishing_cost: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    installation_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    profit_margin: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    stainless_steel_grade: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Manual final price & prototype approval tracking (not real auth/RBAC)
    manual_final_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    estimator_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    approval_status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_STARTED")
    approval_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Extended structured 11-factor capture & workflow metadata (Phase 6)
    pricing_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    dimension_length: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    dimension_width: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    dimension_height: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    dimension_unit: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    thickness_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    thickness_unit: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    sheet_material: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    prev_product_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    prev_quotation_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    prev_quotation_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    prev_selling_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    prev_comparison_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    transportation_requirement: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    transportation_included: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    transportation_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    installation_required: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    installation_included: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    installation_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    margin_type: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    margin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    ss_grade_component: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    ss_grade_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    estimator_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    estimation_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    quotation_item: Mapped["QuotationItem"] = relationship(back_populates="custom_pricing_detail")
    components: Mapped[list["CustomPricingComponent"]] = relationship(
        back_populates="custom_pricing",
        order_by="CustomPricingComponent.id",
        passive_deletes=True,
    )
    history_records: Mapped[list["CustomPricingHistory"]] = relationship(
        back_populates="custom_pricing",
        order_by="CustomPricingHistory.version_number.desc()",
        passive_deletes=True,
    )
