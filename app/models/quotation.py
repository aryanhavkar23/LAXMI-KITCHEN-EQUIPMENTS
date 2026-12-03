"""Quotation parent ORM model."""

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.quotation_audit_event import QuotationAuditEvent
    from app.models.quotation_revision import QuotationRevision

QUOTATION_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "PENDING_APPROVAL",
    "APPROVED",
    "SENT",
    "ACCEPTED",
    "REJECTED",
    "EXPIRED",
    "CANCELLED",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Quotation(Base):
    """Stable parent quotation identity across all revisions."""

    __tablename__ = "quotations"
    __table_args__ = (
        CheckConstraint("current_revision_number >= 1", name="ck_quotations_revision_positive"),
        CheckConstraint(
            "status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'SENT', "
            "'ACCEPTED', 'REJECTED', 'EXPIRED', 'CANCELLED')",
            name="ck_quotations_valid_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quotation_number: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    current_revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="DRAFT", index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    customer: Mapped["Customer"] = relationship(back_populates="quotations")
    revisions: Mapped[list["QuotationRevision"]] = relationship(
        back_populates="quotation",
        order_by="QuotationRevision.revision_number",
        passive_deletes=True,
    )
    audit_events: Mapped[list["QuotationAuditEvent"]] = relationship(
        back_populates="quotation",
        order_by="QuotationAuditEvent.created_at.asc(), QuotationAuditEvent.id.asc()",
        passive_deletes=True,
    )
