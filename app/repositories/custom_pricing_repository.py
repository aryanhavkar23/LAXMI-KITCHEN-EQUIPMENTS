"""Database operations for CustomPricingDetail, components, and history."""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    CustomPricingDetail,
    CustomPricingHistory,
    Quotation,
    QuotationItem,
    QuotationRevision,
)


class CustomPricingRepository:
    """Encapsulates SQLAlchemy queries for custom pricing and review history."""

    @staticmethod
    def get_quotation_item_in_quotation(
        db: Session,
        quotation_id: int,
        item_id: int,
    ) -> Optional[tuple[Quotation, QuotationRevision, QuotationItem]]:
        """Fetch QuotationItem ensuring it belongs to the requested Quotation."""
        item = db.scalar(
            select(QuotationItem)
            .where(QuotationItem.id == item_id)
            .options(
                selectinload(QuotationItem.product),
                selectinload(QuotationItem.custom_pricing_detail).selectinload(
                    CustomPricingDetail.components
                ),
                selectinload(QuotationItem.custom_pricing_detail).selectinload(
                    CustomPricingDetail.history_records
                ),
                selectinload(QuotationItem.revision).selectinload(QuotationRevision.quotation),
            )
        )
        if item is None:
            return None
        revision = item.revision
        quotation = revision.quotation
        if quotation.id != quotation_id:
            return None
        return quotation, revision, item

    @staticmethod
    def get_by_id(db: Session, pricing_id: int) -> Optional[CustomPricingDetail]:
        stmt = (
            select(CustomPricingDetail)
            .where(CustomPricingDetail.id == pricing_id)
            .options(
                selectinload(CustomPricingDetail.components),
                selectinload(CustomPricingDetail.history_records),
                selectinload(CustomPricingDetail.quotation_item)
                .selectinload(QuotationItem.revision)
                .selectinload(QuotationRevision.quotation),
                selectinload(CustomPricingDetail.quotation_item).selectinload(
                    QuotationItem.product
                ),
            )
        )
        return db.scalar(stmt)

    @staticmethod
    def list_pending_reviews(db: Session) -> list[CustomPricingDetail]:
        stmt = (
            select(CustomPricingDetail)
            .where(CustomPricingDetail.approval_status == "PENDING_APPROVAL")
            .options(
                selectinload(CustomPricingDetail.quotation_item)
                .selectinload(QuotationItem.revision)
                .selectinload(QuotationRevision.quotation),
            )
            .order_by(CustomPricingDetail.submitted_at.asc(), CustomPricingDetail.id.asc())
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_latest_history(
        db: Session,
        custom_pricing_id: int,
    ) -> Optional[CustomPricingHistory]:
        stmt = (
            select(CustomPricingHistory)
            .where(CustomPricingHistory.custom_pricing_id == custom_pricing_id)
            .order_by(CustomPricingHistory.version_number.desc())
            .limit(1)
        )
        return db.scalar(stmt)
