"""Aggregate SQLAlchemy queries for the operational Dashboard."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    CustomPricingDetail,
    Customer,
    Product,
    Quotation,
    QuotationAuditEvent,
    QuotationItem,
    QuotationRevision,
)


class DashboardRepository:
    """Executes efficient SQL aggregate and limited recent-record queries."""

    @staticmethod
    def get_quotation_status_counts(db: Session) -> dict[str, int]:
        rows = db.execute(
            select(Quotation.status, func.count(Quotation.id)).group_by(Quotation.status)
        ).all()
        return {str(status): int(count) for status, count in rows}

    @staticmethod
    def get_total_revisions_count(db: Session) -> int:
        return int(db.scalar(select(func.count(QuotationRevision.id))) or 0)

    @staticmethod
    def get_customer_counts(db: Session) -> tuple[int, int]:
        total = int(db.scalar(select(func.count(Customer.id))) or 0)
        active = int(
            db.scalar(
                select(func.count(Customer.id)).where(Customer.is_active.is_(True))
            )
            or 0
        )
        return total, active

    @staticmethod
    def get_product_counts(db: Session) -> tuple[int, int]:
        total = int(db.scalar(select(func.count(Product.id))) or 0)
        active = int(
            db.scalar(
                select(func.count(Product.id)).where(Product.is_active.is_(True))
            )
            or 0
        )
        return total, active

    @staticmethod
    def get_recent_quotations(db: Session, limit: int = 8) -> list[Quotation]:
        stmt = (
            select(Quotation)
            .options(selectinload(Quotation.revisions))
            .order_by(Quotation.updated_at.desc(), Quotation.id.desc())
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_pending_approval_quotations(db: Session, limit: int = 8) -> list[Quotation]:
        stmt = (
            select(Quotation)
            .where(Quotation.status == "PENDING_APPROVAL")
            .options(selectinload(Quotation.revisions))
            .order_by(Quotation.updated_at.asc(), Quotation.id.asc())
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_recent_audit_events(db: Session, limit: int = 10) -> list[QuotationAuditEvent]:
        stmt = (
            select(QuotationAuditEvent)
            .options(
                selectinload(QuotationAuditEvent.quotation),
                selectinload(QuotationAuditEvent.revision),
            )
            .order_by(QuotationAuditEvent.created_at.desc(), QuotationAuditEvent.id.desc())
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_custom_pricing_status_counts(db: Session) -> dict[str, int]:
        rows = db.execute(
            select(
                CustomPricingDetail.approval_status,
                func.count(CustomPricingDetail.id),
            ).group_by(CustomPricingDetail.approval_status)
        ).all()
        return {str(status): int(count) for status, count in rows}

    @staticmethod
    def get_pending_custom_pricing_reviews(
        db: Session, limit: int = 5
    ) -> list[CustomPricingDetail]:
        stmt = (
            select(CustomPricingDetail)
            .where(CustomPricingDetail.approval_status == "PENDING_APPROVAL")
            .options(
                selectinload(CustomPricingDetail.quotation_item)
                .selectinload(QuotationItem.revision)
                .selectinload(QuotationRevision.quotation),
            )
            .order_by(CustomPricingDetail.submitted_at.asc(), CustomPricingDetail.id.asc())
            .limit(limit)
        )
        return list(db.scalars(stmt).all())
