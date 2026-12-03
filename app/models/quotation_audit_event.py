"""QuotationAuditEvent ORM model for append-only status history and action audit trail."""

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.quotation import Quotation
    from app.models.quotation_revision import QuotationRevision


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class QuotationAuditEvent(Base):
    """Append-only lifecycle status transition and action audit record."""

    __tablename__ = "quotation_audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quotation_id: Mapped[int] = mapped_column(
        ForeignKey("quotations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    revision_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("quotation_revisions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    action_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    previous_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )

    quotation: Mapped["Quotation"] = relationship(back_populates="audit_events")
    revision: Mapped[Optional["QuotationRevision"]] = relationship()
