"""Quotation Revision Management, Locking, and Read-Only Comparison Service."""

import json
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Quotation,
    QuotationCharge,
    QuotationItem,
    QuotationRevision,
)
from app.services.quotation_calculation_service import QuotationCalculationService
from app.services.quotation_lifecycle_service import QuotationLifecycleService


class QuotationRevisionService:
    """Manages revision creation, editability locking, and comparison."""

    @staticmethod
    def is_revision_editable(quotation: Quotation, revision: QuotationRevision) -> bool:
        """Only the latest DRAFT revision of a DRAFT quotation is editable."""
        return (
            quotation.status == "DRAFT"
            and revision.revision_status == "DRAFT"
            and revision.is_latest is True
        )

    @staticmethod
    def get_revision_in_quotation(
        db: Session,
        quotation: Quotation,
        revision_id: int,
    ) -> Optional[QuotationRevision]:
        for rev in quotation.revisions:
            if rev.id == revision_id:
                return rev
        return None

    @staticmethod
    def get_revision_by_number(
        quotation: Quotation,
        revision_number: int,
    ) -> Optional[QuotationRevision]:
        for rev in quotation.revisions:
            if rev.revision_number == revision_number:
                return rev
        return None

    @staticmethod
    def create_new_revision(
        db: Session,
        quotation: Quotation,
        source_revision: QuotationRevision,
        *,
        actor_name: Optional[str] = None,
        revision_notes: Optional[str] = None,
    ) -> QuotationRevision:
        """Create a new DRAFT revision copying all snapshots from source_revision."""
        if source_revision.quotation_id != quotation.id:
            raise ValueError("Source revision does not belong to this quotation.")
        if quotation.status in ("ACCEPTED", "CANCELLED"):
            raise ValueError(
                f"Cannot create a new revision for a '{quotation.status}' quotation."
            )
        if quotation.status == "PENDING_APPROVAL":
            raise ValueError(
                "Cannot create a new revision while the current revision is Pending Approval."
            )

        # Atomic next revision number from DB max + UniqueConstraint protection
        current_max = int(
            db.scalar(
                select(func.max(QuotationRevision.revision_number)).where(
                    QuotationRevision.quotation_id == quotation.id
                )
            )
            or 0
        )
        next_rev_num = current_max + 1

        for rev in quotation.revisions:
            rev.is_latest = False

        prev_status = quotation.status
        quotation.current_revision_number = next_rev_num
        quotation.status = "DRAFT"

        new_rev = QuotationRevision(
            quotation_id=quotation.id,
            revision_number=next_rev_num,
            source_revision_id=source_revision.id,
            revision_status="DRAFT",
            revision_notes=(revision_notes or "").strip() or None,
            created_by=(actor_name or "").strip() or None,
            quotation_date=source_revision.quotation_date,
            validity_days=source_revision.validity_days,
            valid_until=source_revision.valid_until,
            subject=source_revision.subject,
            prepared_by=source_revision.prepared_by,
            subtotal=source_revision.subtotal,
            discount_type=source_revision.discount_type,
            discount_value=source_revision.discount_value,
            discount_amount=source_revision.discount_amount,
            taxable_amount=source_revision.taxable_amount,
            total_tax=source_revision.total_tax,
            packing_charge=source_revision.packing_charge,
            transportation_charge=source_revision.transportation_charge,
            installation_charge=source_revision.installation_charge,
            grand_total=source_revision.grand_total,
            payment_terms=source_revision.payment_terms,
            delivery_terms=source_revision.delivery_terms,
            cancellation_terms=source_revision.cancellation_terms,
            unloading_terms=source_revision.unloading_terms,
            warranty_terms=source_revision.warranty_terms,
            terms_and_conditions_text=source_revision.terms_and_conditions_text,
            material_specifications_text=source_revision.material_specifications_text,
            warranty_text=source_revision.warranty_text,
            company_name_snapshot=source_revision.company_name_snapshot,
            customer_name_snapshot=source_revision.customer_name_snapshot,
            customer_contact_person_snapshot=source_revision.customer_contact_person_snapshot,
            customer_phone_snapshot=source_revision.customer_phone_snapshot,
            customer_email_snapshot=source_revision.customer_email_snapshot,
            customer_address_snapshot=source_revision.customer_address_snapshot,
            bank_details_snapshot=source_revision.bank_details_snapshot,
            calculation_snapshot_json=source_revision.calculation_snapshot_json,
            financial_verified=source_revision.financial_verified,
            approval_status="PENDING",
            is_latest=True,
        )
        db.add(new_rev)
        db.flush()

        for src_item in source_revision.items:
            db.add(
                QuotationItem(
                    revision_id=new_rev.id,
                    product_id=src_item.product_id,
                    serial_number=src_item.serial_number,
                    product_name_snapshot=src_item.product_name_snapshot,
                    description_snapshot=src_item.description_snapshot,
                    dimensions_snapshot=src_item.dimensions_snapshot,
                    material_snapshot=src_item.material_snapshot,
                    grade_snapshot=src_item.grade_snapshot,
                    thickness_snapshot=src_item.thickness_snapshot,
                    quantity=src_item.quantity,
                    unit=src_item.unit,
                    gst_rate=src_item.gst_rate,
                    unit_price=src_item.unit_price,
                    line_amount=src_item.line_amount,
                    is_custom_product=src_item.is_custom_product,
                )
            )

        for src_charge in source_revision.charges:
            db.add(
                QuotationCharge(
                    revision_id=new_rev.id,
                    charge_name=src_charge.charge_name,
                    description=src_charge.description,
                    amount=src_charge.amount,
                    is_taxable=src_charge.is_taxable,
                )
            )

        QuotationLifecycleService.record_audit_event(
            db,
            quotation_id=quotation.id,
            revision_id=new_rev.id,
            action_type="REVISION_CREATED",
            previous_status=prev_status,
            new_status="DRAFT",
            actor_name=actor_name,
            reason=revision_notes,
            metadata={
                "source_revision_number": source_revision.revision_number,
                "new_revision_number": next_rev_num,
            },
        )
        db.commit()
        db.refresh(new_rev)
        db.refresh(quotation)
        return new_rev

    @staticmethod
    def compare_revisions(
        from_rev: QuotationRevision,
        to_rev: QuotationRevision,
    ) -> dict[str, Any]:
        """Read-only comparison between two revisions of the same quotation."""
        if from_rev.quotation_id != to_rev.quotation_id:
            raise ValueError("Cannot compare revisions belonging to different quotations.")

        customer_fields = [
            ("Customer Name", from_rev.customer_name_snapshot, to_rev.customer_name_snapshot),
            ("Contact Person", from_rev.customer_contact_person_snapshot or "—", to_rev.customer_contact_person_snapshot or "—"),
            ("Phone", from_rev.customer_phone_snapshot or "—", to_rev.customer_phone_snapshot or "—"),
            ("Email", from_rev.customer_email_snapshot or "—", to_rev.customer_email_snapshot or "—"),
            ("Address", from_rev.customer_address_snapshot or "—", to_rev.customer_address_snapshot or "—"),
        ]
        customer_diffs = [
            {"field": f, "from": a, "to": b, "changed": a != b}
            for f, a, b in customer_fields
        ]

        # Item comparison by (serial_number, product_name_snapshot)
        from_map = {
            (i.serial_number, i.product_name_snapshot): i for i in from_rev.items
        }
        to_map = {
            (i.serial_number, i.product_name_snapshot): i for i in to_rev.items
        }
        all_keys = sorted(set(from_map.keys()) | set(to_map.keys()), key=lambda k: k[0])

        item_diffs: list[dict[str, Any]] = []
        for key in all_keys:
            a = from_map.get(key)
            b = to_map.get(key)
            if a is None and b is not None:
                item_diffs.append({"status": "ADDED", "name": b.product_name_snapshot, "from": None, "to": b})
            elif b is None and a is not None:
                item_diffs.append({"status": "REMOVED", "name": a.product_name_snapshot, "from": a, "to": None})
            elif a is not None and b is not None:
                changed = (
                    (a.description_snapshot or "") != (b.description_snapshot or "")
                    or (a.dimensions_snapshot or "") != (b.dimensions_snapshot or "")
                    or a.quantity != b.quantity
                    or a.unit != b.unit
                    or a.unit_price != b.unit_price
                    or a.gst_rate != b.gst_rate
                    or a.line_amount != b.line_amount
                )
                item_diffs.append(
                    {
                        "status": "MODIFIED" if changed else "UNCHANGED",
                        "name": b.product_name_snapshot,
                        "from": a,
                        "to": b,
                    }
                )

        charge_diffs = [
            {
                "name": label,
                "from": a_val,
                "to": b_val,
                "changed": a_val != b_val,
            }
            for label, a_val, b_val in (
                ("Packing Charge", from_rev.packing_charge, to_rev.packing_charge),
                ("Transportation Charge", from_rev.transportation_charge, to_rev.transportation_charge),
                ("Installation Charge", from_rev.installation_charge, to_rev.installation_charge),
            )
        ]

        from_snap = QuotationCalculationService.parse_snapshot(from_rev)
        to_snap = QuotationCalculationService.parse_snapshot(to_rev)
        financial_comparison = {
            "from_snapshot": from_snap,
            "to_snapshot": to_snap,
            "from_unavailable": from_snap is None,
            "to_unavailable": to_snap is None,
        }

        term_fields = [
            ("Subject", from_rev.subject, to_rev.subject),
            ("Prepared By", from_rev.prepared_by or "—", to_rev.prepared_by or "—"),
            ("Validity Days", str(from_rev.validity_days), str(to_rev.validity_days)),
            ("Terms and Condition", from_rev.terms_and_conditions_text or "", to_rev.terms_and_conditions_text or ""),
            ("Material Specifications", from_rev.material_specifications_text or "", to_rev.material_specifications_text or ""),
            ("Warranty", from_rev.warranty_text or "", to_rev.warranty_text or ""),
            ("Bank Details", from_rev.bank_details_snapshot or "", to_rev.bank_details_snapshot or ""),
        ]
        term_diffs = [
            {"field": f, "from": a, "to": b, "changed": a != b}
            for f, a, b in term_fields
        ]

        return {
            "from_rev": from_rev,
            "to_rev": to_rev,
            "customer_diffs": customer_diffs,
            "item_diffs": item_diffs,
            "charge_diffs": charge_diffs,
            "financial_comparison": financial_comparison,
            "term_diffs": term_diffs,
        }
