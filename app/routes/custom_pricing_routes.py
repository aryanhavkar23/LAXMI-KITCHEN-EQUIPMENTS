"""Custom Product Pricing & Approval Workflow HTML routes."""

from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.custom_pricing_repository import CustomPricingRepository
from app.schemas.custom_pricing import (
    DIMENSION_UNITS,
    INSTALLATION_OPTIONS,
    MARGIN_TYPES,
    THICKNESS_UNITS,
    ApprovalDecisionSchema,
    CustomPricingFormSchema,
)
from app.schemas.customer import extract_field_errors
from app.services.csrf import get_or_create_csrf_token, set_csrf_cookie, verify_csrf_token
from app.services.custom_pricing_service import CustomPricingService

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _format_inr(value: Optional[Decimal]) -> str:
    if value is None:
        return "Not Provided"
    return f"₹{value:,.2f}"


templates.env.filters["inr"] = _format_inr

router = APIRouter(tags=["Custom Pricing"])


def _render(
    template_name: str,
    request: Request,
    context: dict[str, Any],
    *,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    csrf_token = get_or_create_csrf_token(request)
    full_context = {
        "request": request,
        "csrf_token": csrf_token,
        "dimension_units": DIMENSION_UNITS,
        "thickness_units": THICKNESS_UNITS,
        "installation_options": INSTALLATION_OPTIONS,
        "margin_types": MARGIN_TYPES,
        **context,
    }
    response = templates.TemplateResponse(
        request=request,
        name=template_name,
        context=full_context,
        status_code=status_code,
    )
    set_csrf_cookie(response, csrf_token)
    return response


def _csrf_error(request: Request, back_url: str = "/quotations") -> HTMLResponse:
    return _render(
        "error.html",
        request,
        {
            "active_nav": "quotations",
            "error_title": "Security Validation Failed (403)",
            "error_message": "Invalid or missing CSRF token. Please refresh and try again.",
            "back_url": back_url,
            "back_label": "Go Back",
        },
        status_code=status.HTTP_403_FORBIDDEN,
    )


def _not_found(request: Request, message: str, back_url: str = "/quotations") -> HTMLResponse:
    return _render(
        "error.html",
        request,
        {
            "active_nav": "quotations",
            "error_title": "Record Not Found (404)",
            "error_message": message,
            "back_url": back_url,
            "back_label": "Go Back",
        },
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _pricing_to_form_data(pricing: Any, item: Any) -> dict[str, Any]:
    if pricing is None:
        return {
            "item_description_snapshot": item.description_snapshot or "",
            "item_dimensions_snapshot": item.dimensions_snapshot or "",
            "item_material_snapshot": item.material_snapshot or "",
            "components": [],
        }
    return {
        "item_description_snapshot": item.description_snapshot or "",
        "item_dimensions_snapshot": item.dimensions_snapshot or "",
        "item_material_snapshot": item.material_snapshot or "",
        "material_cost": str(pricing.material_cost) if pricing.material_cost is not None else "",
        "dimension_length": str(pricing.dimension_length) if pricing.dimension_length is not None else "",
        "dimension_width": str(pricing.dimension_width) if pricing.dimension_width is not None else "",
        "dimension_height": str(pricing.dimension_height) if pricing.dimension_height is not None else "",
        "dimension_unit": pricing.dimension_unit or "",
        "product_dimensions": pricing.product_dimensions or "",
        "thickness_value": str(pricing.thickness_value) if pricing.thickness_value is not None else "",
        "thickness_unit": pricing.thickness_unit or "",
        "sheet_material": pricing.sheet_material or "",
        "sheet_thickness": pricing.sheet_thickness or "",
        "labour_fabrication_cost": (
            str(pricing.labour_fabrication_cost)
            if pricing.labour_fabrication_cost is not None
            else ""
        ),
        "prev_product_name": pricing.prev_product_name or "",
        "prev_quotation_number": pricing.prev_quotation_number or "",
        "prev_quotation_date": (
            pricing.prev_quotation_date.isoformat() if pricing.prev_quotation_date else ""
        ),
        "prev_selling_price": (
            str(pricing.prev_selling_price) if pricing.prev_selling_price is not None else ""
        ),
        "prev_comparison_notes": pricing.prev_comparison_notes or "",
        "previous_similar_product_reference": pricing.previous_similar_product_reference or "",
        "accessories_components_cost": (
            str(pricing.accessories_components_cost)
            if pricing.accessories_components_cost is not None
            else ""
        ),
        "transportation_requirement": pricing.transportation_requirement or "",
        "transportation_cost": (
            str(pricing.transportation_cost) if pricing.transportation_cost is not None else ""
        ),
        "transportation_included": (
            "1"
            if pricing.transportation_included is True
            else ("0" if pricing.transportation_included is False else "")
        ),
        "transportation_notes": pricing.transportation_notes or "",
        "welding_finishing_cost": (
            str(pricing.welding_finishing_cost)
            if pricing.welding_finishing_cost is not None
            else ""
        ),
        "installation_required": pricing.installation_required or "",
        "installation_cost": (
            str(pricing.installation_cost) if pricing.installation_cost is not None else ""
        ),
        "installation_included": (
            "1"
            if pricing.installation_included is True
            else ("0" if pricing.installation_included is False else "")
        ),
        "installation_notes": pricing.installation_notes or "",
        "profit_margin": str(pricing.profit_margin) if pricing.profit_margin is not None else "",
        "margin_type": pricing.margin_type or "",
        "margin_notes": pricing.margin_notes or "",
        "stainless_steel_grade": pricing.stainless_steel_grade or "",
        "ss_grade_component": pricing.ss_grade_component or "",
        "ss_grade_notes": pricing.ss_grade_notes or "",
        "manual_final_price": (
            str(pricing.manual_final_price) if pricing.manual_final_price is not None else ""
        ),
        "estimator_name": pricing.estimator_name or "",
        "estimation_date": (
            pricing.estimation_date.isoformat() if pricing.estimation_date else ""
        ),
        "estimator_notes": pricing.estimator_notes or "",
        "components": [
            {
                "component_category": c.component_category,
                "item_name": c.item_name,
                "description": c.description or "",
                "material_grade": c.material_grade or "",
                "quantity": str(c.quantity) if c.quantity is not None else "",
                "unit": c.unit or "",
                "unit_cost": str(c.unit_cost) if c.unit_cost is not None else "",
                "total_cost": str(c.total_cost) if c.total_cost is not None else "",
                "notes": c.notes or "",
            }
            for c in pricing.components
        ],
    }


async def _parse_pricing_form(request: Request) -> tuple[Optional[str], dict[str, Any]]:
    form = await request.form()
    csrf_token = str(form.get("csrf_token", "") or "")

    comp_cats = form.getlist("comp_category")
    comp_names = form.getlist("comp_name")
    comp_descs = form.getlist("comp_description")
    comp_grades = form.getlist("comp_grade")
    comp_qtys = form.getlist("comp_quantity")
    comp_units = form.getlist("comp_unit")
    comp_unit_costs = form.getlist("comp_unit_cost")
    comp_total_costs = form.getlist("comp_total_cost")
    comp_notes = form.getlist("comp_notes")

    components: list[dict[str, Any]] = []
    for i in range(len(comp_names)):
        name = str(comp_names[i]).strip()
        if not name:
            continue
        components.append(
            {
                "component_category": str(comp_cats[i]) if i < len(comp_cats) else "MATERIAL",
                "item_name": name,
                "description": str(comp_descs[i]) if i < len(comp_descs) else "",
                "material_grade": str(comp_grades[i]) if i < len(comp_grades) else "",
                "quantity": str(comp_qtys[i]) if i < len(comp_qtys) else "",
                "unit": str(comp_units[i]) if i < len(comp_units) else "",
                "unit_cost": str(comp_unit_costs[i]) if i < len(comp_unit_costs) else "",
                "total_cost": str(comp_total_costs[i]) if i < len(comp_total_costs) else "",
                "notes": str(comp_notes[i]) if i < len(comp_notes) else "",
            }
        )

    def _opt_bool(val: object) -> Optional[bool]:
        s = str(val or "").strip()
        if s == "1":
            return True
        if s == "0":
            return False
        return None

    payload: dict[str, Any] = {
        "item_description_snapshot": str(form.get("item_description_snapshot", "") or ""),
        "item_dimensions_snapshot": str(form.get("item_dimensions_snapshot", "") or ""),
        "item_material_snapshot": str(form.get("item_material_snapshot", "") or ""),
        "material_cost": str(form.get("material_cost", "") or ""),
        "dimension_length": str(form.get("dimension_length", "") or ""),
        "dimension_width": str(form.get("dimension_width", "") or ""),
        "dimension_height": str(form.get("dimension_height", "") or ""),
        "dimension_unit": str(form.get("dimension_unit", "") or ""),
        "product_dimensions": str(form.get("product_dimensions", "") or ""),
        "thickness_value": str(form.get("thickness_value", "") or ""),
        "thickness_unit": str(form.get("thickness_unit", "") or ""),
        "sheet_material": str(form.get("sheet_material", "") or ""),
        "sheet_thickness": str(form.get("sheet_thickness", "") or ""),
        "labour_fabrication_cost": str(form.get("labour_fabrication_cost", "") or ""),
        "prev_product_name": str(form.get("prev_product_name", "") or ""),
        "prev_quotation_number": str(form.get("prev_quotation_number", "") or ""),
        "prev_quotation_date": str(form.get("prev_quotation_date", "") or ""),
        "prev_selling_price": str(form.get("prev_selling_price", "") or ""),
        "prev_comparison_notes": str(form.get("prev_comparison_notes", "") or ""),
        "previous_similar_product_reference": str(
            form.get("previous_similar_product_reference", "") or ""
        ),
        "accessories_components_cost": str(form.get("accessories_components_cost", "") or ""),
        "transportation_requirement": str(form.get("transportation_requirement", "") or ""),
        "transportation_cost": str(form.get("transportation_cost", "") or ""),
        "transportation_included": _opt_bool(form.get("transportation_included")),
        "transportation_notes": str(form.get("transportation_notes", "") or ""),
        "welding_finishing_cost": str(form.get("welding_finishing_cost", "") or ""),
        "installation_required": str(form.get("installation_required", "") or ""),
        "installation_cost": str(form.get("installation_cost", "") or ""),
        "installation_included": _opt_bool(form.get("installation_included")),
        "installation_notes": str(form.get("installation_notes", "") or ""),
        "profit_margin": str(form.get("profit_margin", "") or ""),
        "margin_type": str(form.get("margin_type", "") or ""),
        "margin_notes": str(form.get("margin_notes", "") or ""),
        "stainless_steel_grade": str(form.get("stainless_steel_grade", "") or ""),
        "ss_grade_component": str(form.get("ss_grade_component", "") or ""),
        "ss_grade_notes": str(form.get("ss_grade_notes", "") or ""),
        "manual_final_price": str(form.get("manual_final_price", "") or ""),
        "estimator_name": str(form.get("estimator_name", "") or ""),
        "estimation_date": str(form.get("estimation_date", "") or ""),
        "estimator_notes": str(form.get("estimator_notes", "") or ""),
        "components": components,
    }
    return csrf_token, payload


@router.get("/quotations/{quotation_id}/items/{item_id}/pricing", response_class=HTMLResponse)
def view_pricing_form(
    request: Request,
    quotation_id: int,
    item_id: int,
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    found = CustomPricingRepository.get_quotation_item_in_quotation(db, quotation_id, item_id)
    if found is None:
        return _not_found(request, "Quotation item not found in the specified quotation.")
    quotation, revision, item = found
    pricing = item.custom_pricing_detail
    form_data = _pricing_to_form_data(pricing, item)
    return _render(
        "pricing/form.html",
        request,
        {
            "active_nav": "quotations",
            "quotation": quotation,
            "revision": revision,
            "item": item,
            "pricing": pricing,
            "form_data": form_data,
            "errors": {},
            "flash_msg": msg,
        },
    )


@router.post("/quotations/{quotation_id}/items/{item_id}/pricing", response_class=HTMLResponse)
async def save_pricing_details(
    request: Request,
    quotation_id: int,
    item_id: int,
    db: Session = Depends(get_db),
) -> Any:
    csrf_token, raw_payload = await _parse_pricing_form(request)
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error(request, f"/quotations/{quotation_id}/items/{item_id}/pricing")

    found = CustomPricingRepository.get_quotation_item_in_quotation(db, quotation_id, item_id)
    if found is None:
        return _not_found(request, "Quotation item not found in the specified quotation.")
    quotation, revision, item = found
    pricing = item.custom_pricing_detail

    try:
        validated = CustomPricingFormSchema(**raw_payload)
        CustomPricingService.save_pricing_draft(db, quotation, item, validated)
    except ValidationError as exc:
        return _render(
            "pricing/form.html",
            request,
            {
                "active_nav": "quotations",
                "quotation": quotation,
                "revision": revision,
                "item": item,
                "pricing": pricing,
                "form_data": raw_payload,
                "errors": extract_field_errors(exc),
                "flash_msg": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except ValueError as exc:
        return _render(
            "pricing/form.html",
            request,
            {
                "active_nav": "quotations",
                "quotation": quotation,
                "revision": revision,
                "item": item,
                "pricing": pricing,
                "form_data": raw_payload,
                "errors": {"__all__": str(exc)},
                "flash_msg": None,
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return RedirectResponse(
        url=f"/quotations/{quotation_id}/items/{item_id}/pricing?msg=saved",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post(
    "/quotations/{quotation_id}/items/{item_id}/pricing/submit",
    response_class=HTMLResponse,
)
def submit_pricing_for_approval(
    request: Request,
    quotation_id: int,
    item_id: int,
    csrf_token: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error(request, f"/quotations/{quotation_id}/items/{item_id}/pricing")

    found = CustomPricingRepository.get_quotation_item_in_quotation(db, quotation_id, item_id)
    if found is None:
        return _not_found(request, "Quotation item not found in the specified quotation.")
    quotation, revision, item = found

    try:
        CustomPricingService.submit_for_approval(db, quotation, item)
    except ValueError as exc:
        pricing = item.custom_pricing_detail
        return _render(
            "pricing/form.html",
            request,
            {
                "active_nav": "quotations",
                "quotation": quotation,
                "revision": revision,
                "item": item,
                "pricing": pricing,
                "form_data": _pricing_to_form_data(pricing, item),
                "errors": {"__all__": str(exc)},
                "flash_msg": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return RedirectResponse(
        url=f"/quotations/{quotation_id}/items/{item_id}/pricing?msg=submitted",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/quotations/{quotation_id}/items/{item_id}/pricing/history", response_class=HTMLResponse)
def view_pricing_history(
    request: Request,
    quotation_id: int,
    item_id: int,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    found = CustomPricingRepository.get_quotation_item_in_quotation(db, quotation_id, item_id)
    if found is None:
        return _not_found(request, "Quotation item not found in the specified quotation.")
    quotation, revision, item = found
    pricing = item.custom_pricing_detail
    history_rows = pricing.history_records if pricing else []
    return _render(
        "pricing/history.html",
        request,
        {
            "active_nav": "quotations",
            "quotation": quotation,
            "revision": revision,
            "item": item,
            "pricing": pricing,
            "history_rows": history_rows,
        },
    )


@router.get("/pricing/reviews", response_class=HTMLResponse)
def list_pending_reviews(
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    pending = CustomPricingRepository.list_pending_reviews(db)
    return _render(
        "pricing/reviews.html",
        request,
        {
            "active_nav": "pricing_reviews",
            "pending_list": pending,
        },
    )


@router.get("/pricing/reviews/{pricing_id}", response_class=HTMLResponse)
def view_pricing_review(
    request: Request,
    pricing_id: int,
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    pricing = CustomPricingRepository.get_by_id(db, pricing_id)
    if pricing is None:
        return _not_found(request, f"Pricing record #{pricing_id} not found.", "/pricing/reviews")

    item = pricing.quotation_item
    revision = item.revision
    quotation = revision.quotation
    return _render(
        "pricing/review_detail.html",
        request,
        {
            "active_nav": "pricing_reviews",
            "pricing": pricing,
            "item": item,
            "revision": revision,
            "quotation": quotation,
            "errors": {},
            "flash_msg": msg,
        },
    )


@router.post("/pricing/reviews/{pricing_id}/approve", response_class=HTMLResponse)
def approve_pricing_submission(
    request: Request,
    pricing_id: int,
    csrf_token: Optional[str] = Form(default=None),
    reviewer_name: str = Form(default=""),
    decision_notes: str = Form(default=""),
    confirm_approval: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error(request, f"/pricing/reviews/{pricing_id}")

    pricing = CustomPricingRepository.get_by_id(db, pricing_id)
    if pricing is None:
        return _not_found(request, f"Pricing record #{pricing_id} not found.", "/pricing/reviews")

    item = pricing.quotation_item
    revision = item.revision
    quotation = revision.quotation

    try:
        decision = ApprovalDecisionSchema(
            reviewer_name=reviewer_name,
            decision_notes=decision_notes,
            confirm_approval=(confirm_approval == "1"),
        )
        CustomPricingService.approve_pricing(db, pricing, decision)
    except (ValidationError, ValueError) as exc:
        err_msg = str(exc)
        return _render(
            "pricing/review_detail.html",
            request,
            {
                "active_nav": "pricing_reviews",
                "pricing": pricing,
                "item": item,
                "revision": revision,
                "quotation": quotation,
                "errors": {"__all__": err_msg},
                "flash_msg": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return RedirectResponse(
        url=f"/pricing/reviews/{pricing_id}?msg=approved",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/pricing/reviews/{pricing_id}/reject", response_class=HTMLResponse)
def reject_pricing_submission(
    request: Request,
    pricing_id: int,
    csrf_token: Optional[str] = Form(default=None),
    reviewer_name: str = Form(default=""),
    decision_notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error(request, f"/pricing/reviews/{pricing_id}")

    pricing = CustomPricingRepository.get_by_id(db, pricing_id)
    if pricing is None:
        return _not_found(request, f"Pricing record #{pricing_id} not found.", "/pricing/reviews")

    item = pricing.quotation_item
    revision = item.revision
    quotation = revision.quotation

    try:
        decision = ApprovalDecisionSchema(
            reviewer_name=reviewer_name,
            decision_notes=decision_notes,
        )
        CustomPricingService.reject_pricing(db, pricing, decision)
    except (ValidationError, ValueError) as exc:
        return _render(
            "pricing/review_detail.html",
            request,
            {
                "active_nav": "pricing_reviews",
                "pricing": pricing,
                "item": item,
                "revision": revision,
                "quotation": quotation,
                "errors": {"__all__": str(exc)},
                "flash_msg": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return RedirectResponse(
        url=f"/pricing/reviews/{pricing_id}?msg=rejected",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/pricing/reviews/{pricing_id}/return", response_class=HTMLResponse)
def return_pricing_submission(
    request: Request,
    pricing_id: int,
    csrf_token: Optional[str] = Form(default=None),
    reviewer_name: str = Form(default=""),
    decision_notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error(request, f"/pricing/reviews/{pricing_id}")

    pricing = CustomPricingRepository.get_by_id(db, pricing_id)
    if pricing is None:
        return _not_found(request, f"Pricing record #{pricing_id} not found.", "/pricing/reviews")

    item = pricing.quotation_item
    revision = item.revision
    quotation = revision.quotation

    try:
        decision = ApprovalDecisionSchema(
            reviewer_name=reviewer_name,
            decision_notes=decision_notes,
        )
        CustomPricingService.return_for_revision(db, pricing, decision)
    except (ValidationError, ValueError) as exc:
        return _render(
            "pricing/review_detail.html",
            request,
            {
                "active_nav": "pricing_reviews",
                "pricing": pricing,
                "item": item,
                "revision": revision,
                "quotation": quotation,
                "errors": {"__all__": str(exc)},
                "flash_msg": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return RedirectResponse(
        url=f"/quotations/{quotation.id}/items/{item.id}/pricing?msg=returned",
        status_code=status.HTTP_303_SEE_OTHER,
    )
