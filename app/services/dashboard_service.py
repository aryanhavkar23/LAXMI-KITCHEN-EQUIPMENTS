"""Dashboard business service assembling database-driven operational metrics."""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.repositories.dashboard_repository import DashboardRepository

try:
    IST_TZ: Any = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    IST_TZ = timezone(timedelta(hours=5, minutes=30), name="IST")


def format_ist(dt: Optional[datetime]) -> str:
    """Convert a UTC/naive datetime to readable Asia/Kolkata display string."""
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST_TZ).strftime("%d %b %Y, %I:%M %p IST")


class DashboardService:
    """Collects operational metrics without inventing unverified financial KPIs."""

    @staticmethod
    def get_dashboard_data(db: Session) -> dict[str, Any]:
        status_counts = DashboardRepository.get_quotation_status_counts(db)
        total_quotations = sum(status_counts.values())
        total_revisions = DashboardRepository.get_total_revisions_count(db)

        total_customers, active_customers = DashboardRepository.get_customer_counts(db)
        total_products, active_products = DashboardRepository.get_product_counts(db)

        recent_quotations_raw = DashboardRepository.get_recent_quotations(db, limit=8)
        recent_quotations = []
        for q in recent_quotations_raw:
            latest = next((r for r in q.revisions if r.is_latest), None) or (
                q.revisions[-1] if q.revisions else None
            )
            recent_quotations.append(
                {
                    "quotation": q,
                    "latest": latest,
                    "customer_name": (
                        latest.customer_name_snapshot if latest else "Not Specified"
                    ),
                    "created_display": format_ist(q.created_at),
                    "updated_display": format_ist(q.updated_at),
                }
            )

        pending_quotations_raw = DashboardRepository.get_pending_approval_quotations(db, limit=8)
        pending_quotations = []
        for q in pending_quotations_raw:
            latest = next((r for r in q.revisions if r.is_latest), None) or (
                q.revisions[-1] if q.revisions else None
            )
            pending_quotations.append(
                {
                    "quotation": q,
                    "latest": latest,
                    "customer_name": (
                        latest.customer_name_snapshot if latest else "Not Specified"
                    ),
                    "updated_display": format_ist(q.updated_at),
                }
            )

        audit_events_raw = DashboardRepository.get_recent_audit_events(db, limit=10)
        recent_activity = [
            {
                "event": ev,
                "quotation_number": ev.quotation.quotation_number if ev.quotation else "—",
                "revision_number": ev.revision.revision_number if ev.revision else None,
                "timestamp_display": format_ist(ev.created_at),
            }
            for ev in audit_events_raw
        ]

        cp_counts = DashboardRepository.get_custom_pricing_status_counts(db)
        cp_total = sum(cp_counts.values())
        pending_cp_reviews = DashboardRepository.get_pending_custom_pricing_reviews(db, limit=5)

        return {
            "current_date_ist": datetime.now(IST_TZ).strftime("%A, %d %B %Y"),
            "quotation_stats": {
                "total": total_quotations,
                "total_revisions": total_revisions,
                "DRAFT": status_counts.get("DRAFT", 0),
                "PENDING_APPROVAL": status_counts.get("PENDING_APPROVAL", 0),
                "APPROVED": status_counts.get("APPROVED", 0),
                "SENT": status_counts.get("SENT", 0),
                "ACCEPTED": status_counts.get("ACCEPTED", 0),
                "REJECTED": status_counts.get("REJECTED", 0),
                "CANCELLED": status_counts.get("CANCELLED", 0),
            },
            "customer_stats": {"total": total_customers, "active": active_customers},
            "product_stats": {"total": total_products, "active": active_products},
            "recent_quotations": recent_quotations,
            "pending_quotations": pending_quotations,
            "recent_activity": recent_activity,
            "custom_pricing_stats": {
                "total": cp_total,
                "NOT_STARTED": cp_counts.get("NOT_STARTED", 0),
                "IN_PROGRESS": cp_counts.get("IN_PROGRESS", 0),
                "PENDING_APPROVAL": cp_counts.get("PENDING_APPROVAL", 0),
                "APPROVED": cp_counts.get("APPROVED", 0),
                "REJECTED": cp_counts.get("REJECTED", 0),
            },
            "pending_cp_reviews": pending_cp_reviews,
        }
