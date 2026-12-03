"""CustomPricingHistory ORM model preserving immutable pricing review attempts."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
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


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CustomPricingHistory(Base):
    """Immutable snapshot of each submitted custom pricing review attempt."""

    __tablename__ = "custom_pricing_history"
    __table_args__ = (
        UniqueConstraint(
            "custom_pricing_id", "version_number", name="uq_pricing_history_version"
        ),
        CheckConstraint("version_number >= 1", name="ck_pricing_history_version_positive"),
        CheckConstraint(
            "proposed_price IS NULL OR proposed_price >= 0",
            name="ck_pricing_history_price_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    custom_pricing_id: Mapped[int] = mapped_column(
        ForeignKey("custom_pricing_details.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quotation_item_id: Mapped[int] = mapped_column(
        ForeignKey("quotation_items.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    proposed_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    estimator_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    estimator_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    reviewer_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    decision_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    custom_pricing: Mapped["CustomPricingDetail"] = relationship(back_populates="history_records")
