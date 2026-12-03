"""QuotationCharge ORM model for additional charges on a quotation revision."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.quotation_revision import QuotationRevision

CHARGE_CATEGORIES: tuple[str, ...] = (
    "PACKING",
    "TRANSPORTATION",
    "INSTALLATION",
    "OTHER",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class QuotationCharge(Base):
    """Represents an additional charge with individual taxability flag."""

    __tablename__ = "quotation_charges"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_charges_amount_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision_id: Mapped[int] = mapped_column(
        ForeignKey("quotation_revisions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    charge_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    is_taxable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    revision: Mapped["QuotationRevision"] = relationship(back_populates="charges")
