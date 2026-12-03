"""Database operations for Quotations, Revisions, Items, Charges, and Counters."""

from datetime import date
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.customer import Customer
from app.models.quotation import Quotation
from app.models.quotation_counter import QuotationCounter
from app.models.quotation_revision import QuotationRevision


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class QuotationRepository:
    """Encapsulates SQLAlchemy queries for Quotation aggregates."""

    @staticmethod
    def get_by_id(db: Session, quotation_id: int) -> Optional[Quotation]:
        stmt = (
            select(Quotation)
            .where(Quotation.id == quotation_id)
            .options(
                selectinload(Quotation.customer),
                selectinload(Quotation.revisions).selectinload(QuotationRevision.items),
                selectinload(Quotation.revisions).selectinload(QuotationRevision.charges),
                selectinload(Quotation.audit_events),
            )
        )
        return db.scalar(stmt)

    @staticmethod
    def list_quotations(
        db: Session,
        *,
        search: str = "",
        status_filter: str = "all",
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        revision_number: Optional[int] = None,
        page: int = 1,
        page_size: int = 10,
    ) -> tuple[list[Quotation], int]:
        stmt = select(Quotation).join(Customer, Quotation.customer_id == Customer.id)

        if status_filter and status_filter != "all":
            stmt = stmt.where(Quotation.status == status_filter)

        if revision_number is not None:
            stmt = stmt.where(Quotation.current_revision_number == revision_number)

        if date_from is not None or date_to is not None:
            stmt = stmt.join(
                QuotationRevision,
                (QuotationRevision.quotation_id == Quotation.id)
                & (QuotationRevision.is_latest.is_(True)),
            )
            if date_from is not None:
                stmt = stmt.where(QuotationRevision.quotation_date >= date_from)
            if date_to is not None:
                stmt = stmt.where(QuotationRevision.quotation_date <= date_to)

        trimmed = search.strip()
        if trimmed:
            pattern = f"%{_escape_like(trimmed)}%"
            stmt = stmt.where(
                or_(
                    Quotation.quotation_number.ilike(pattern, escape="\\"),
                    Customer.customer_name.ilike(pattern, escape="\\"),
                )
            )

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int(db.scalar(count_stmt) or 0)

        offset = (page - 1) * page_size
        items_stmt = (
            stmt.options(
                selectinload(Quotation.customer),
                selectinload(Quotation.revisions),
            )
            .order_by(Quotation.created_at.desc(), Quotation.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

    @staticmethod
    def next_sequence_number(db: Session, counter_key: str) -> int:
        """Atomically increment and return the next sequence number for counter_key."""
        counter = db.scalar(
            select(QuotationCounter).where(QuotationCounter.counter_key == counter_key)
        )
        if counter is None:
            counter = QuotationCounter(counter_key=counter_key, last_number=1)
            db.add(counter)
            db.flush()
            return 1
        counter.last_number += 1
        db.flush()
        return counter.last_number
