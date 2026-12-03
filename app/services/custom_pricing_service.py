"""Business logic service for Custom Product Pricing & Approval Workflow."""

from datetime import datetime, timezone
import json
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    CustomPricingComponent,
    CustomPricingDetail,
    CustomPricingHistory,
    Quotation,
    QuotationItem,
)
from app.repositories.custom_pricing_repository import CustomPricingRepository
from app.schemas.custom_pricing import ApprovalDecisionSchema, CustomPricingFormSchema
from app.services.quotation_calculation_service import QuotationCalculationService


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CustomPricingService:
    """Manages 11-factor capture, immutable submission snapshots, and approvals."""

    @staticmethod
    def get_or_init_pricing(
        db: Session,
        item: QuotationItem,
    ) -> CustomPricingDetail:
        if item.custom_pricing_detail is not None:
            return item.custom_pricing_detail
        pricing = CustomPricingDetail(
            quotation_item_id=item.id,
            approval_status="NOT_STARTED",
            pricing_version=1,
        )
        db.add(pricing)
        db.flush()
        return pricing

    @staticmethod
    def _build_snapshot_json(pricing: CustomPricingDetail) -> str:
        payload: dict[str, Any] = {
            "pricing_version": pricing.pricing_version,
            "material_cost": str(pricing.material_cost) if pricing.material_cost is not None else None,
            "dimension_length": str(pricing.dimension_length) if pricing.dimension_length is not None else None,
            "dimension_width": str(pricing.dimension_width) if pricing.dimension_width is not None else None,
            "dimension_height": str(pricing.dimension_height) if pricing.dimension_height is not None else None,
            "dimension_unit": pricing.dimension_unit,
            "product_dimensions": pricing.product_dimensions,
            "thickness_value": str(pricing.thickness_value) if pricing.thickness_value is not None else None,
            "thickness_unit": pricing.thickness_unit,
            "sheet_material": pricing.sheet_material,
            "sheet_thickness": pricing.sheet_thickness,
            "labour_fabrication_cost": str(pricing.labour_fabrication_cost) if pricing.labour_fabrication_cost is not None else None,
            "prev_product_name": pricing.prev_product_name,
            "prev_quotation_number": pricing.prev_quotation_number,
            "prev_quotation_date": pricing.prev_quotation_date.isoformat() if pricing.prev_quotation_date else None,
            "prev_selling_price": str(pricing.prev_selling_price) if pricing.prev_selling_price is not None else None,
            "prev_comparison_notes": pricing.prev_comparison_notes,
            "previous_similar_product_reference": pricing.previous_similar_product_reference,
            "accessories_components_cost": str(pricing.accessories_components_cost) if pricing.accessories_components_cost is not None else None,
            "transportation_requirement": pricing.transportation_requirement,
            "transportation_cost": str(pricing.transportation_cost) if pricing.transportation_cost is not None else None,
            "transportation_included": pricing.transportation_included,
            "transportation_notes": pricing.transportation_notes,
            "welding_finishing_cost": str(pricing.welding_finishing_cost) if pricing.welding_finishing_cost is not None else None,
            "installation_required": pricing.installation_required,
            "installation_cost": str(pricing.installation_cost) if pricing.installation_cost is not None else None,
            "installation_included": pricing.installation_included,
            "installation_notes": pricing.installation_notes,
            "profit_margin": str(pricing.profit_margin) if pricing.profit_margin is not None else None,
            "margin_type": pricing.margin_type,
            "margin_notes": pricing.margin_notes,
            "stainless_steel_grade": pricing.stainless_steel_grade,
            "ss_grade_component": pricing.ss_grade_component,
            "ss_grade_notes": pricing.ss_grade_notes,
            "manual_final_price": str(pricing.manual_final_price) if pricing.manual_final_price is not None else None,
            "estimator_name": pricing.estimator_name,
            "estimation_date": pricing.estimation_date.isoformat() if pricing.estimation_date else None,
            "estimator_notes": pricing.estimator_notes,
            "components": [
                {
                    "category": c.component_category,
                    "item_name": c.item_name,
                    "description": c.description,
                    "material_grade": c.material_grade,
                    "quantity": str(c.quantity) if c.quantity is not None else None,
                    "unit": c.unit,
                    "unit_cost": str(c.unit_cost) if c.unit_cost is not None else None,
                    "total_cost": str(c.total_cost) if c.total_cost is not None else None,
                    "notes": c.notes,
                }
                for c in pricing.components
            ],
        }
        return json.dumps(payload)

    @staticmethod
    def save_pricing_draft(
        db: Session,
        quotation: Quotation,
        item: QuotationItem,
        data: CustomPricingFormSchema,
    ) -> CustomPricingDetail:
        if quotation.status != "DRAFT":
            raise ValueError("Cannot edit custom pricing for a non-draft quotation.")

        pricing = CustomPricingService.get_or_init_pricing(db, item)
        if pricing.approval_status == "PENDING_APPROVAL":
            raise ValueError(
                "This pricing estimate is currently Pending Approval and cannot be edited directly. "
                "Return it for revision first."
            )

        # If previously APPROVED or REJECTED, editing starts a new IN_PROGRESS attempt
        if pricing.approval_status in ("APPROVED", "REJECTED"):
            pricing.pricing_version += 1

        # Update quotation-item-specific snapshots only (never master Product)
        if data.item_description_snapshot is not None:
            item.description_snapshot = data.item_description_snapshot
        if data.item_dimensions_snapshot is not None:
            item.dimensions_snapshot = data.item_dimensions_snapshot
        if data.item_material_snapshot is not None:
            item.material_snapshot = data.item_material_snapshot
        if data.stainless_steel_grade is not None:
            item.grade_snapshot = data.stainless_steel_grade
        if data.sheet_thickness is not None:
            item.thickness_snapshot = data.sheet_thickness
        elif data.thickness_value is not None and data.thickness_unit:
            item.thickness_snapshot = f"{data.thickness_value:g} {data.thickness_unit}"

        pricing.material_cost = data.material_cost
        pricing.dimension_length = data.dimension_length
        pricing.dimension_width = data.dimension_width
        pricing.dimension_height = data.dimension_height
        pricing.dimension_unit = data.dimension_unit
        pricing.product_dimensions = data.product_dimensions

        pricing.thickness_value = data.thickness_value
        pricing.thickness_unit = data.thickness_unit
        pricing.sheet_material = data.sheet_material
        pricing.sheet_thickness = data.sheet_thickness

        pricing.labour_fabrication_cost = data.labour_fabrication_cost
        pricing.prev_product_name = data.prev_product_name
        pricing.prev_quotation_number = data.prev_quotation_number
        pricing.prev_quotation_date = data.prev_quotation_date
        pricing.prev_selling_price = data.prev_selling_price
        pricing.prev_comparison_notes = data.prev_comparison_notes
        pricing.previous_similar_product_reference = data.previous_similar_product_reference

        pricing.accessories_components_cost = data.accessories_components_cost
        pricing.transportation_requirement = data.transportation_requirement
        pricing.transportation_cost = data.transportation_cost
        pricing.transportation_included = data.transportation_included
        pricing.transportation_notes = data.transportation_notes

        pricing.welding_finishing_cost = data.welding_finishing_cost
        pricing.installation_required = data.installation_required
        pricing.installation_cost = data.installation_cost
        pricing.installation_included = data.installation_included
        pricing.installation_notes = data.installation_notes

        pricing.profit_margin = data.profit_margin
        pricing.margin_type = data.margin_type
        pricing.margin_notes = data.margin_notes

        pricing.stainless_steel_grade = data.stainless_steel_grade
        pricing.ss_grade_component = data.ss_grade_component
        pricing.ss_grade_notes = data.ss_grade_notes

        pricing.manual_final_price = data.manual_final_price
        pricing.estimator_name = data.estimator_name
        pricing.estimation_date = data.estimation_date
        pricing.estimator_notes = data.estimator_notes
        pricing.approval_status = "IN_PROGRESS"

        for existing_comp in list(pricing.components):
            db.delete(existing_comp)
        db.flush()

        for comp in data.components:
            db.add(
                CustomPricingComponent(
                    custom_pricing_id=pricing.id,
                    component_category=comp.component_category,
                    item_name=comp.item_name,
                    description=comp.description,
                    material_grade=comp.material_grade,
                    quantity=comp.quantity,
                    unit=comp.unit,
                    unit_cost=comp.unit_cost,
                    total_cost=comp.total_cost,
                    notes=comp.notes,
                )
            )

        db.commit()
        db.refresh(pricing)
        return pricing

    @staticmethod
    def submit_for_approval(
        db: Session,
        quotation: Quotation,
        item: QuotationItem,
    ) -> CustomPricingDetail:
        if quotation.status != "DRAFT":
            raise ValueError("Cannot submit pricing for a non-draft quotation.")

        pricing = item.custom_pricing_detail
        if pricing is None:
            raise ValueError("Please save pricing details before submitting for approval.")
        if pricing.approval_status == "PENDING_APPROVAL":
            raise ValueError("This estimate is already Pending Approval.")
        if pricing.manual_final_price is None:
            raise ValueError(
                "A proposed final selling price must be entered manually before submitting for approval."
            )

        now = _utc_now()
        pricing.approval_status = "PENDING_APPROVAL"
        pricing.submitted_at = now

        # Create immutable snapshot in custom_pricing_history
        history_entry = CustomPricingHistory(
            custom_pricing_id=pricing.id,
            quotation_item_id=item.id,
            version_number=pricing.pricing_version,
            status="PENDING_APPROVAL",
            proposed_price=pricing.manual_final_price,
            estimator_name=pricing.estimator_name,
            estimator_notes=pricing.estimator_notes,
            snapshot_json=CustomPricingService._build_snapshot_json(pricing),
            submitted_at=now,
        )
        db.add(history_entry)
        db.commit()
        db.refresh(pricing)
        return pricing

    @staticmethod
    def return_for_revision(
        db: Session,
        pricing: CustomPricingDetail,
        decision: ApprovalDecisionSchema,
    ) -> CustomPricingDetail:
        if pricing.approval_status != "PENDING_APPROVAL":
            raise ValueError("Only Pending Approval estimates can be returned for revision.")

        now = _utc_now()
        latest_history = CustomPricingRepository.get_latest_history(db, pricing.id)
        if latest_history is not None and latest_history.status == "PENDING_APPROVAL":
            latest_history.status = "RETURNED_FOR_REVISION"
            latest_history.reviewer_name = decision.reviewer_name
            latest_history.decision_notes = decision.decision_notes
            latest_history.reviewed_at = now

        pricing.approval_status = "IN_PROGRESS"
        pricing.pricing_version += 1
        pricing.reviewed_by = decision.reviewer_name
        pricing.reviewed_at = now
        pricing.approval_notes = decision.decision_notes
        db.commit()
        db.refresh(pricing)
        return pricing

    @staticmethod
    def approve_pricing(
        db: Session,
        pricing: CustomPricingDetail,
        decision: ApprovalDecisionSchema,
    ) -> CustomPricingDetail:
        if pricing.approval_status != "PENDING_APPROVAL":
            raise ValueError("Only Pending Approval estimates can be approved.")
        if not decision.confirm_approval:
            raise ValueError("Explicit confirmation is required to approve a proposed selling price.")
        if pricing.manual_final_price is None:
            raise ValueError("Cannot approve an estimate without a proposed selling price.")

        item = pricing.quotation_item
        revision = item.revision
        quotation = revision.quotation
        if quotation.status != "DRAFT":
            raise ValueError("Cannot apply approved pricing to a non-draft quotation.")

        now = _utc_now()
        pricing.approval_status = "APPROVED"
        pricing.reviewed_by = decision.reviewer_name
        pricing.reviewed_at = now
        pricing.approval_notes = decision.decision_notes

        latest_history = CustomPricingRepository.get_latest_history(db, pricing.id)
        if latest_history is not None and latest_history.status == "PENDING_APPROVAL":
            latest_history.status = "APPROVED"
            latest_history.reviewer_name = decision.reviewer_name
            latest_history.decision_notes = decision.decision_notes
            latest_history.reviewed_at = now

        # Apply approved selling price to QuotationItem & recalculate via central calculation service
        # Note: financial_verified remains False until business tax/charge rules are confirmed
        item.unit_price = pricing.manual_final_price
        item.is_custom_product = True
        calc_result = QuotationCalculationService.calculate_from_revision(revision)
        QuotationCalculationService.apply_to_revision(revision, calc_result)

        db.commit()
        db.refresh(pricing)
        return pricing

    @staticmethod
    def reject_pricing(
        db: Session,
        pricing: CustomPricingDetail,
        decision: ApprovalDecisionSchema,
    ) -> CustomPricingDetail:
        if pricing.approval_status != "PENDING_APPROVAL":
            raise ValueError("Only Pending Approval estimates can be rejected.")
        if not decision.decision_notes:
            raise ValueError("A rejection reason is required.")

        now = _utc_now()
        pricing.approval_status = "REJECTED"
        pricing.reviewed_by = decision.reviewer_name
        pricing.reviewed_at = now
        pricing.approval_notes = decision.decision_notes

        latest_history = CustomPricingRepository.get_latest_history(db, pricing.id)
        if latest_history is not None and latest_history.status == "PENDING_APPROVAL":
            latest_history.status = "REJECTED"
            latest_history.reviewer_name = decision.reviewer_name
            latest_history.decision_notes = decision.decision_notes
            latest_history.reviewed_at = now

        db.commit()
        db.refresh(pricing)
        return pricing
