"""Centralized quotation lifecycle status transition and audit trail service."""

from datetime import datetime, timezone
import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import Quotation, QuotationAuditEvent, QuotationRevision

ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "DRAFT": ("PENDING_APPROVAL", "CANCELLED"),
    "PENDING_APPROVAL": ("APPROVED", "REJECTED", "CANCELLED"),
    "REJECTED": (),  # Must create a new working revision to resubmit
    "APPROVED": ("SENT", "CANCELLED"),
    "SENT": ("ACCEPTED", "CANCELLED"),
    "ACCEPTED": (),
    "CANCELLED": (),
    "EXPIRED": (),
}

ACTION_BY_TARGET_STATUS: dict[str, str] = {
    "PENDING_APPROVAL": "SUBMITTED_FOR_APPROVAL",
    "APPROVED": "APPROVED",
    "REJECTED": "REJECTED",
    "SENT": "SENT",
    "ACCEPTED": "ACCEPTED",
    "CANCELLED": "CANCELLED",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class QuotationLifecycleService:
    """Validates and executes all quotation status transitions atomically."""

    @staticmethod
    def record_audit_event(
        db: Session,
        *,
        quotation_id: int,
        revision_id: Optional[int],
        action_type: str,
        previous_status: Optional[str] = None,
        new_status: Optional[str] = None,
        actor_name: Optional[str] = None,
        reason: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> QuotationAuditEvent:
        """Append an immutable audit event (actor_id stays None until auth exists)."""
        event = QuotationAuditEvent(
            quotation_id=quotation_id,
            revision_id=revision_id,
            action_type=action_type,
            previous_status=previous_status,
            new_status=new_status,
            actor_name=(actor_name or "").strip() or None,
            actor_id=None,
            reason=(reason or "").strip() or None,
            metadata_json=json.dumps(metadata) if metadata else None,
        )
        db.add(event)
        return event

    @staticmethod
    def transition_status(
        db: Session,
        quotation: Quotation,
        revision: QuotationRevision,
        *,
        target_status: str,
        actor_name: Optional[str] = None,
        reason: Optional[str] = None,
        acceptance_source: Optional[str] = None,
    ) -> QuotationAuditEvent:
        """Validate prerequisites, update quotation/revision status, and record audit event."""
        if revision.quotation_id != quotation.id:
            raise ValueError("Selected revision does not belong to this quotation.")
        if not revision.is_latest:
            raise ValueError("Lifecycle actions can only be performed on the latest revision.")

        current_status = quotation.status
        allowed = ALLOWED_TRANSITIONS.get(current_status, ())
        if target_status not in allowed:
            raise ValueError(
                f"Invalid status transition from '{current_status}' to '{target_status}'."
            )

        cleaned_actor = (actor_name or "").strip() or None
        cleaned_reason = (reason or "").strip() or None
        cleaned_source = (acceptance_source or "").strip() or None

        if target_status == "PENDING_APPROVAL" and not revision.items:
            raise ValueError("Cannot submit an empty quotation for approval.")
        if target_status == "REJECTED" and not cleaned_reason:
            raise ValueError("A rejection reason is required.")
        if target_status == "CANCELLED" and not cleaned_reason:
            raise ValueError("A cancellation reason is required.")
        if target_status == "SENT" and not cleaned_actor:
            raise ValueError("Sender name is required to record sending the quotation.")
        if target_status == "ACCEPTED":
            if not cleaned_source or not cleaned_reason:
                raise ValueError(
                    "Both acceptance source/evidence and acceptance notes are required "
                    "(prototype manual recording)."
                )

        now = _utc_now()
        quotation.status = target_status
        revision.revision_status = target_status

        metadata: dict[str, Any] = {"revision_number": revision.revision_number}
        if target_status == "APPROVED":
            revision.approval_status = "APPROVED"
            revision.approved_by = cleaned_actor
            revision.approved_at = now
            metadata["financial_verified"] = revision.financial_verified
        elif target_status == "REJECTED":
            revision.approval_status = "REJECTED"
        elif target_status == "SENT":
            revision.sent_at = now
            revision.sent_by = cleaned_actor
            revision.sent_notes = cleaned_reason
        elif target_status == "ACCEPTED":
            revision.accepted_at = now
            revision.accepted_by = cleaned_actor
            revision.acceptance_source = cleaned_source
            revision.acceptance_notes = cleaned_reason
            metadata["acceptance_source"] = cleaned_source
            metadata["recorded_manually"] = True

        event = QuotationLifecycleService.record_audit_event(
            db,
            quotation_id=quotation.id,
            revision_id=revision.id,
            action_type=ACTION_BY_TARGET_STATUS[target_status],
            previous_status=current_status,
            new_status=target_status,
            actor_name=cleaned_actor,
            reason=cleaned_reason,
            metadata=metadata,
        )
        db.commit()
        db.refresh(quotation)
        db.refresh(revision)
        return event
