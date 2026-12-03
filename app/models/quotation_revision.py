"""QuotationRevision ORM model preserving historical quotation snapshots."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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
    from app.models.quotation import Quotation
    from app.models.quotation_charge import QuotationCharge
    from app.models.quotation_item import QuotationItem


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class QuotationRevision(Base):
    """Immutable-by-convention snapshot of a quotation at a specific revision."""

    __tablename__ = "quotation_revisions"
    __table_args__ = (
        UniqueConstraint("quotation_id", "revision_number", name="uq_quotation_revision_number"),
        CheckConstraint("revision_number >= 1", name="ck_revisions_number_positive"),
        CheckConstraint(
            "subtotal >= 0 AND discount_value >= 0 AND discount_amount >= 0 "
            "AND taxable_amount >= 0 AND total_tax >= 0 AND packing_charge >= 0 "
            "AND transportation_charge >= 0 AND installation_charge >= 0 AND grand_total >= 0",
            name="ck_revisions_amounts_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quotation_id: Mapped[int] = mapped_column(
        ForeignKey("quotations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_revision_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey(
            "quotation_revisions.id",
            name="fk_quotation_revisions_source_revision_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    revision_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="DRAFT", server_default="DRAFT", index=True
    )
    revision_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    quotation_date: Mapped[date] = mapped_column(Date, nullable=False)
    validity_days: Mapped[int] = mapped_column(Integer, nullable=False, default=10, server_default="10")
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    subject: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        default="QUOTATION FOR KITCHEN EQUIPMENT",
        server_default="QUOTATION FOR KITCHEN EQUIPMENT",
    )
    prepared_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    discount_type: Mapped[str] = mapped_column(String(20), nullable=False, default="NONE")
    discount_value: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    taxable_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    total_tax: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    packing_charge: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    transportation_charge: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    installation_charge: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    grand_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )

    payment_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    delivery_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cancellation_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    unloading_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    warranty_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    terms_and_conditions_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    material_specifications_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    warranty_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    company_name_snapshot: Mapped[str] = mapped_column(
        String(255), nullable=False, default="Laxmi Kitchen Equipments"
    )
    customer_name_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_contact_person_snapshot: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    customer_phone_snapshot: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    customer_email_snapshot: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    customer_address_snapshot: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bank_details_snapshot: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    calculation_snapshot_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    financial_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    pdf_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    approval_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    approved_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    sent_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    accepted_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    acceptance_source: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    acceptance_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_latest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    quotation: Mapped["Quotation"] = relationship(back_populates="revisions")
    items: Mapped[list["QuotationItem"]] = relationship(
        back_populates="revision",
        order_by="QuotationItem.serial_number",
        passive_deletes=True,
    )
    charges: Mapped[list["QuotationCharge"]] = relationship(
        back_populates="revision",
        passive_deletes=True,
    )
