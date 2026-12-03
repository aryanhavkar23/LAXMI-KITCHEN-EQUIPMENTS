"""Quotation Creation, Draft Management, Preview, and PDF routes."""

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.company_config import CompanyConfigError, company_config
from app.database import get_db
from app.models.quotation import QUOTATION_STATUSES
from app.schemas.customer import extract_field_errors
from app.schemas.quotation import QuotationFormSchema
from app.services.csrf import get_or_create_csrf_token, set_csrf_cookie, verify_csrf_token
from app.services.quotation_calculation_service import QuotationCalculationService
from app.services.quotation_lifecycle_service import (
    ALLOWED_TRANSITIONS,
    QuotationLifecycleService,
)
from app.services.quotation_pdf_service import QuotationPDFService
from app.services.quotation_revision_service import QuotationRevisionService
from app.services.quotation_service import QuotationService

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _format_inr(value: Optional[Decimal]) -> str:
    if value is None:
        return "Not Configured"
    return f"₹{value:,.2f}"


templates.env.filters["inr"] = _format_inr

router = APIRouter(prefix="/quotations", tags=["Quotations"])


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
        "active_nav": "quotations",
        "company": company_config,
        "quotation_statuses": QUOTATION_STATUSES,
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


def _csrf_error_response(request: Request) -> HTMLResponse:
    return _render(
        "error.html",
        request,
        {
            "error_title": "Security Validation Failed (403)",
            "error_message": "Invalid or missing CSRF token. Please refresh the form and try again.",
            "back_url": "/quotations",
            "back_label": "Back to Quotations",
        },
        status_code=status.HTTP_403_FORBIDDEN,
    )


def _config_error_response(request: Request, error_message: str, back_url: str) -> HTMLResponse:
    return _render(
        "error.html",
        request,
        {
            "error_title": "Company Configuration Incomplete (503)",
            "error_message": error_message,
            "back_url": back_url,
            "back_label": "Back to Quotation",
        },
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


def _not_found_response(request: Request, quotation_id: int) -> HTMLResponse:
    return _render(
        "error.html",
        request,
        {
            "error_title": "Quotation Not Found (404)",
            "error_message": f"No quotation record exists with ID #{quotation_id}.",
            "back_url": "/quotations",
            "back_label": "Back to Quotations",
        },
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _serialize_customers_and_products(
    db: Session,
) -> tuple[list[Any], list[Any], str, str]:
    customers = QuotationService.get_active_customers(db)
    products = QuotationService.get_active_products(db)
    customers_json = json.dumps(
        [
            {
                "id": c.id,
                "customer_name": c.customer_name,
                "contact_person": c.contact_person or "",
                "phone": c.phone or "",
                "email": c.email or "",
                "address": ", ".join(
                    part for part in (c.address, c.city, c.state, c.pincode) if part
                ),
            }
            for c in customers
        ]
    )
    products_json = json.dumps(
        [
            {
                "id": p.id,
                "product_code": p.product_code,
                "product_name": p.product_name,
                "description": p.description or "",
                "dimensions": p.dimensions or "",
                "material": p.material or "",
                "default_unit": p.default_unit,
                "sample_unit_price": (
                    str(p.sample_unit_price) if p.sample_unit_price is not None else ""
                ),
                "is_sample_price": p.is_sample_price,
            }
            for p in products
        ]
    )
    return customers, products, customers_json, products_json


async def _parse_quotation_form(request: Request) -> tuple[Optional[str], dict[str, Any]]:
    """Parse multi-row quotation form arrays from multipart/urlencoded POST."""
    form = await request.form()
    csrf_token = str(form.get("csrf_token", "") or "")

    product_ids = form.getlist("item_product_id")
    names = form.getlist("item_name")
    descriptions = form.getlist("item_description")
    dimensions = form.getlist("item_dimensions")
    materials = form.getlist("item_material")
    gst_rates = form.getlist("item_gst_rate")
    quantities = form.getlist("item_quantity")
    units = form.getlist("item_unit")
    rates = form.getlist("item_rate")
    is_custom_flags = form.getlist("item_is_custom")

    row_count = max(len(names), len(quantities), len(rates), 0)
    items: list[dict[str, Any]] = []
    for i in range(row_count):
        raw_pid = str(product_ids[i]).strip() if i < len(product_ids) else ""
        pid = int(raw_pid) if raw_pid.isdigit() else None
        raw_name = str(names[i]) if i < len(names) else ""
        raw_qty = str(quantities[i]) if i < len(quantities) else ""
        raw_rate = str(rates[i]) if i < len(rates) else ""
        # Skip completely blank trailing template rows
        if not raw_name.strip() and not raw_qty.strip() and not raw_rate.strip() and pid is None:
            continue
        items.append(
            {
                "product_id": pid,
                "product_name_snapshot": raw_name,
                "description_snapshot": str(descriptions[i]) if i < len(descriptions) else "",
                "dimensions_snapshot": str(dimensions[i]) if i < len(dimensions) else "",
                "material_snapshot": str(materials[i]) if i < len(materials) else "",
                "gst_rate": str(gst_rates[i]) if i < len(gst_rates) else "18.00",
                "quantity": raw_qty,
                "unit": str(units[i]) if i < len(units) else "Nos",
                "unit_price": raw_rate,
                "is_custom_product": (
                    (str(is_custom_flags[i]) == "1") if i < len(is_custom_flags) else (pid is None)
                ),
            }
        )

    raw_payload: dict[str, Any] = {
        "customer_id": str(form.get("customer_id", "") or ""),
        "quotation_date": str(form.get("quotation_date", "") or ""),
        "validity_days": str(form.get("validity_days", str(company_config.default_validity_days))),
        "prepared_by": str(form.get("prepared_by", "") or ""),
        "subject": str(form.get("subject", company_config.default_subject) or ""),
        "customer_contact_person_snapshot": str(
            form.get("customer_contact_person_snapshot", "") or ""
        ),
        "customer_phone_snapshot": str(form.get("customer_phone_snapshot", "") or ""),
        "customer_email_snapshot": str(form.get("customer_email_snapshot", "") or ""),
        "customer_address_snapshot": str(form.get("customer_address_snapshot", "") or ""),
        "packing_charge": str(form.get("packing_charge", "") or ""),
        "transportation_charge": str(form.get("transportation_charge", "") or ""),
        "installation_charge": str(form.get("installation_charge", "") or ""),
        "terms_and_conditions_text": str(form.get("terms_and_conditions_text", "") or ""),
        "material_specifications_text": str(
            form.get("material_specifications_text", "") or ""
        ),
        "warranty_text": str(form.get("warranty_text", "") or ""),
        "items": items,
    }
    return csrf_token, raw_payload


@router.get("", response_class=HTMLResponse)
def list_quotations(
    request: Request,
    q: str = Query(default=""),
    status_filter: str = Query(default="all", alias="status"),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    revision_number: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    parsed_from: Optional[date] = None
    parsed_to: Optional[date] = None
    parsed_rev: Optional[int] = None
    try:
        if date_from.strip():
            parsed_from = date.fromisoformat(date_from.strip())
    except ValueError:
        parsed_from = None
    try:
        if date_to.strip():
            parsed_to = date.fromisoformat(date_to.strip())
    except ValueError:
        parsed_to = None
    if revision_number.strip().isdigit() and int(revision_number.strip()) >= 1:
        parsed_rev = int(revision_number.strip())

    result = QuotationService.list_quotations(
        db,
        search=q,
        status_filter=status_filter,
        date_from=parsed_from,
        date_to=parsed_to,
        revision_number=parsed_rev,
        page=page,
        page_size=page_size,
    )
    rows = []
    for quotation in result["items"]:
        latest = QuotationService.get_latest_revision(quotation)
        rows.append({"quotation": quotation, "latest": latest})

    return _render(
        "quotations/list.html",
        request,
        {
            "rows": rows,
            "total": result["total"],
            "page": result["page"],
            "page_size": result["page_size"],
            "total_pages": result["total_pages"],
            "status_filter": result["status_filter"],
            "search_query": result["search"],
            "date_from": date_from.strip(),
            "date_to": date_to.strip(),
            "revision_number": revision_number.strip(),
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_quotation_form(
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    customers, products, customers_json, products_json = _serialize_customers_and_products(db)
    form_data = {
        "quotation_date": date.today().isoformat(),
        "validity_days": str(company_config.default_validity_days),
        "subject": company_config.default_subject,
        "terms_and_conditions_text": company_config.default_terms_text(),
        "material_specifications_text": company_config.default_material_specifications_text(),
        "warranty_text": company_config.default_warranty_text(),
        "items": [
            {
                "product_id": "",
                "product_name_snapshot": "",
                "description_snapshot": "",
                "dimensions_snapshot": "",
                "material_snapshot": "",
                "gst_rate": company_config.default_gst_rate,
                "quantity": "1",
                "unit": "Nos",
                "unit_price": "",
                "is_custom_product": False,
            }
        ],
    }
    return _render(
        "quotations/create.html",
        request,
        {
            "customers": customers,
            "products": products,
            "customers_json": customers_json,
            "products_json": products_json,
            "form_data": form_data,
            "errors": {},
        },
    )


@router.post("", response_class=HTMLResponse)
async def create_quotation(
    request: Request,
    db: Session = Depends(get_db),
) -> Any:
    csrf_token, raw_payload = await _parse_quotation_form(request)
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    customers, products, customers_json, products_json = _serialize_customers_and_products(db)

    try:
        validated = QuotationFormSchema(**raw_payload)
        quotation = QuotationService.create_draft(db, validated)
    except ValidationError as exc:
        errors = extract_field_errors(exc)
        if not raw_payload["items"]:
            errors["items"] = "At least one quotation item is required."
        return _render(
            "quotations/create.html",
            request,
            {
                "customers": customers,
                "products": products,
                "customers_json": customers_json,
                "products_json": products_json,
                "form_data": raw_payload,
                "errors": errors,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except ValueError as exc:
        return _render(
            "quotations/create.html",
            request,
            {
                "customers": customers,
                "products": products,
                "customers_json": customers_json,
                "products_json": products_json,
                "form_data": raw_payload,
                "errors": {"__all__": str(exc)},
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return RedirectResponse(
        url=f"/quotations/{quotation.id}?msg=created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/{quotation_id}", response_class=HTMLResponse)
def quotation_detail(
    request: Request,
    quotation_id: int,
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    revision = QuotationService.get_latest_revision(quotation)
    bank_details = company_config.bank_details_dict()
    if revision and revision.bank_details_snapshot:
        try:
            bank_details = json.loads(revision.bank_details_snapshot)
        except json.JSONDecodeError:
            pass

    calc_result = None
    if revision is not None:
        calc_result = QuotationCalculationService.parse_snapshot(revision)
        if calc_result is None:
            calc_result = QuotationCalculationService.calculate_from_revision(revision)

    return _render(
        "quotations/detail.html",
        request,
        {
            "quotation": quotation,
            "revision": revision,
            "bank_details": bank_details,
            "calc_result": calc_result,
            "allowed_transitions": ALLOWED_TRANSITIONS.get(quotation.status, ()),
            "flash_msg": msg,
        },
    )


@router.get("/{quotation_id}/edit", response_class=HTMLResponse)
def edit_quotation_form(
    request: Request,
    quotation_id: int,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    if quotation.status != "DRAFT":
        return _render(
            "error.html",
            request,
            {
                "error_title": "Issued Quotation Cannot Be Overwritten",
                "error_message": (
                    f"Quotation {quotation.quotation_number} has status '{quotation.status}' "
                    "and cannot be edited directly. Create a new revision instead."
                ),
                "back_url": f"/quotations/{quotation.id}",
                "back_label": "Back to Quotation",
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    revision = QuotationService.get_latest_revision(quotation)
    assert revision is not None
    customers, products, customers_json, products_json = _serialize_customers_and_products(db)

    form_data = {
        "customer_id": str(quotation.customer_id),
        "quotation_date": revision.quotation_date.isoformat(),
        "validity_days": str(revision.validity_days),
        "prepared_by": revision.prepared_by or "",
        "subject": revision.subject,
        "customer_contact_person_snapshot": revision.customer_contact_person_snapshot or "",
        "customer_phone_snapshot": revision.customer_phone_snapshot or "",
        "customer_email_snapshot": revision.customer_email_snapshot or "",
        "customer_address_snapshot": revision.customer_address_snapshot or "",
        "packing_charge": (
            str(revision.packing_charge) if revision.packing_charge > Decimal("0.00") else ""
        ),
        "transportation_charge": (
            str(revision.transportation_charge)
            if revision.transportation_charge > Decimal("0.00")
            else ""
        ),
        "installation_charge": (
            str(revision.installation_charge)
            if revision.installation_charge > Decimal("0.00")
            else ""
        ),
        "terms_and_conditions_text": revision.terms_and_conditions_text or "",
        "material_specifications_text": revision.material_specifications_text or "",
        "warranty_text": revision.warranty_text or "",
        "items": [
            {
                "product_id": item.product_id or "",
                "product_name_snapshot": item.product_name_snapshot,
                "description_snapshot": item.description_snapshot or "",
                "dimensions_snapshot": item.dimensions_snapshot or "",
                "material_snapshot": item.material_snapshot or "",
                "gst_rate": str(item.gst_rate),
                "quantity": str(item.quantity),
                "unit": item.unit,
                "unit_price": str(item.unit_price),
                "is_custom_product": item.is_custom_product,
            }
            for item in revision.items
        ],
    }

    return _render(
        "quotations/edit.html",
        request,
        {
            "quotation": quotation,
            "revision": revision,
            "customers": customers,
            "products": products,
            "customers_json": customers_json,
            "products_json": products_json,
            "form_data": form_data,
            "errors": {},
        },
    )


@router.post("/{quotation_id}/edit", response_class=HTMLResponse)
async def update_quotation_draft(
    request: Request,
    quotation_id: int,
    db: Session = Depends(get_db),
) -> Any:
    csrf_token, raw_payload = await _parse_quotation_form(request)
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    if quotation.status != "DRAFT":
        return _render(
            "error.html",
            request,
            {
                "error_title": "Issued Quotation Cannot Be Overwritten (400)",
                "error_message": (
                    f"Quotation {quotation.quotation_number} has status '{quotation.status}' "
                    "and cannot be overwritten."
                ),
                "back_url": f"/quotations/{quotation.id}",
                "back_label": "Back to Quotation",
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    customers, products, customers_json, products_json = _serialize_customers_and_products(db)
    revision = QuotationService.get_latest_revision(quotation)

    try:
        validated = QuotationFormSchema(**raw_payload)
        QuotationService.update_draft(db, quotation, validated)
    except ValidationError as exc:
        errors = extract_field_errors(exc)
        if not raw_payload["items"]:
            errors["items"] = "At least one quotation item is required."
        return _render(
            "quotations/edit.html",
            request,
            {
                "quotation": quotation,
                "revision": revision,
                "customers": customers,
                "products": products,
                "customers_json": customers_json,
                "products_json": products_json,
                "form_data": raw_payload,
                "errors": errors,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except ValueError as exc:
        return _render(
            "quotations/edit.html",
            request,
            {
                "quotation": quotation,
                "revision": revision,
                "customers": customers,
                "products": products,
                "customers_json": customers_json,
                "products_json": products_json,
                "form_data": raw_payload,
                "errors": {"__all__": str(exc)},
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return RedirectResponse(
        url=f"/quotations/{quotation.id}?msg=updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/{quotation_id}/preview", response_class=HTMLResponse)
def preview_quotation(
    request: Request,
    quotation_id: int,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    revision = QuotationService.get_latest_revision(quotation)
    bank_details = company_config.bank_details_dict()
    if revision and revision.bank_details_snapshot:
        try:
            bank_details = json.loads(revision.bank_details_snapshot)
        except json.JSONDecodeError:
            pass

    try:
        company_config.validate_for_quotation_output(bank_data=bank_details)
    except CompanyConfigError as exc:
        return _config_error_response(request, str(exc), f"/quotations/{quotation_id}")

    calc_result = None
    if revision is not None:
        calc_result = QuotationCalculationService.parse_snapshot(revision)
        if calc_result is None:
            calc_result = QuotationCalculationService.calculate_from_revision(revision)

    return _render(
        "quotations/preview.html",
        request,
        {
            "quotation": quotation,
            "revision": revision,
            "bank_details": bank_details,
            "calc_result": calc_result,
        },
    )


@router.get("/{quotation_id}/pdf")
def download_quotation_pdf(
    request: Request,
    quotation_id: int,
    db: Session = Depends(get_db),
) -> Any:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    revision = QuotationService.get_latest_revision(quotation)
    if revision is None:
        return _not_found_response(request, quotation_id)

    try:
        pdf_path = QuotationPDFService.generate_pdf(quotation, revision)
    except CompanyConfigError as exc:
        return _config_error_response(request, str(exc), f"/quotations/{quotation_id}")
    db.commit()

    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=pdf_path.name,
    )


@router.get("/{quotation_id}/history", response_class=HTMLResponse)
def quotation_history(
    request: Request,
    quotation_id: int,
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    return _render(
        "quotations/history.html",
        request,
        {
            "quotation": quotation,
            "revisions": list(reversed(quotation.revisions)),
            "audit_events": list(reversed(quotation.audit_events)),
            "flash_msg": msg,
        },
    )


@router.get("/{quotation_id}/revisions/{revision_id}", response_class=HTMLResponse)
def view_revision_detail(
    request: Request,
    quotation_id: int,
    revision_id: int,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    revision = QuotationRevisionService.get_revision_in_quotation(db, quotation, revision_id)
    if revision is None:
        return _not_found_response(request, quotation_id)

    calc_result = QuotationCalculationService.parse_snapshot(revision)
    return _render(
        "quotations/revision_detail.html",
        request,
        {
            "quotation": quotation,
            "revision": revision,
            "calc_result": calc_result,
            "snapshot_unavailable": calc_result is None,
        },
    )


@router.get("/{quotation_id}/revisions/{revision_id}/pdf")
def download_revision_pdf(
    request: Request,
    quotation_id: int,
    revision_id: int,
    db: Session = Depends(get_db),
) -> Any:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    revision = QuotationRevisionService.get_revision_in_quotation(db, quotation, revision_id)
    if revision is None:
        return _not_found_response(request, quotation_id)

    try:
        pdf_path = QuotationPDFService.generate_pdf(quotation, revision)
    except CompanyConfigError as exc:
        return _config_error_response(request, str(exc), f"/quotations/{quotation_id}")
    db.commit()
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=pdf_path.name,
    )


@router.get("/{quotation_id}/compare", response_class=HTMLResponse)
def compare_quotation_revisions(
    request: Request,
    quotation_id: int,
    from_revision: int = Query(..., ge=1),
    to_revision: int = Query(..., ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    rev_a = QuotationRevisionService.get_revision_by_number(quotation, from_revision)
    rev_b = QuotationRevisionService.get_revision_by_number(quotation, to_revision)
    if rev_a is None or rev_b is None:
        return _not_found_response(request, quotation_id)

    comparison = QuotationRevisionService.compare_revisions(rev_a, rev_b)
    return _render(
        "quotations/compare.html",
        request,
        {
            "quotation": quotation,
            **comparison,
        },
    )


@router.post("/{quotation_id}/revisions", response_class=HTMLResponse)
def create_quotation_revision(
    request: Request,
    quotation_id: int,
    csrf_token: Optional[str] = Form(default=None),
    source_revision_id: Optional[int] = Form(default=None),
    actor_name: str = Form(default=""),
    revision_notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    source_rev = (
        QuotationRevisionService.get_revision_in_quotation(db, quotation, source_revision_id)
        if source_revision_id is not None
        else QuotationService.get_latest_revision(quotation)
    )
    if source_rev is None:
        return _not_found_response(request, quotation_id)

    try:
        QuotationRevisionService.create_new_revision(
            db,
            quotation,
            source_rev,
            actor_name=actor_name,
            revision_notes=revision_notes,
        )
    except ValueError as exc:
        return _render(
            "error.html",
            request,
            {
                "error_title": "Cannot Create Revision (400)",
                "error_message": str(exc),
                "back_url": f"/quotations/{quotation.id}/history",
                "back_label": "Back to History",
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return RedirectResponse(
        url=f"/quotations/{quotation.id}?msg=revision_created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


def _handle_lifecycle_transition(
    request: Request,
    db: Session,
    quotation_id: int,
    *,
    csrf_token: Optional[str],
    target_status: str,
    actor_name: str = "",
    reason: str = "",
    acceptance_source: str = "",
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    quotation = QuotationService.get_quotation(db, quotation_id)
    if quotation is None:
        return _not_found_response(request, quotation_id)

    revision = QuotationService.get_latest_revision(quotation)
    if revision is None:
        return _not_found_response(request, quotation_id)

    try:
        QuotationLifecycleService.transition_status(
            db,
            quotation,
            revision,
            target_status=target_status,
            actor_name=actor_name,
            reason=reason,
            acceptance_source=acceptance_source,
        )
    except ValueError as exc:
        return _render(
            "error.html",
            request,
            {
                "error_title": "Invalid Status Transition (400)",
                "error_message": str(exc),
                "back_url": f"/quotations/{quotation.id}",
                "back_label": "Back to Quotation",
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return RedirectResponse(
        url=f"/quotations/{quotation.id}?msg=status_{target_status.lower()}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{quotation_id}/submit", response_class=HTMLResponse)
def submit_quotation(
    request: Request,
    quotation_id: int,
    csrf_token: Optional[str] = Form(default=None),
    actor_name: str = Form(default=""),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    return _handle_lifecycle_transition(
        request,
        db,
        quotation_id,
        csrf_token=csrf_token,
        target_status="PENDING_APPROVAL",
        actor_name=actor_name,
        reason=reason,
    )


@router.post("/{quotation_id}/approve", response_class=HTMLResponse)
def approve_quotation(
    request: Request,
    quotation_id: int,
    csrf_token: Optional[str] = Form(default=None),
    actor_name: str = Form(default=""),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    return _handle_lifecycle_transition(
        request,
        db,
        quotation_id,
        csrf_token=csrf_token,
        target_status="APPROVED",
        actor_name=actor_name,
        reason=reason,
    )


@router.post("/{quotation_id}/reject", response_class=HTMLResponse)
def reject_quotation(
    request: Request,
    quotation_id: int,
    csrf_token: Optional[str] = Form(default=None),
    actor_name: str = Form(default=""),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    return _handle_lifecycle_transition(
        request,
        db,
        quotation_id,
        csrf_token=csrf_token,
        target_status="REJECTED",
        actor_name=actor_name,
        reason=reason,
    )


@router.post("/{quotation_id}/mark-sent", response_class=HTMLResponse)
def mark_quotation_sent(
    request: Request,
    quotation_id: int,
    csrf_token: Optional[str] = Form(default=None),
    actor_name: str = Form(default=""),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    return _handle_lifecycle_transition(
        request,
        db,
        quotation_id,
        csrf_token=csrf_token,
        target_status="SENT",
        actor_name=actor_name,
        reason=reason,
    )


@router.post("/{quotation_id}/record-acceptance", response_class=HTMLResponse)
def record_quotation_acceptance(
    request: Request,
    quotation_id: int,
    csrf_token: Optional[str] = Form(default=None),
    actor_name: str = Form(default=""),
    acceptance_source: str = Form(default=""),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    return _handle_lifecycle_transition(
        request,
        db,
        quotation_id,
        csrf_token=csrf_token,
        target_status="ACCEPTED",
        actor_name=actor_name,
        reason=reason,
        acceptance_source=acceptance_source,
    )


@router.post("/{quotation_id}/cancel", response_class=HTMLResponse)
def cancel_quotation(
    request: Request,
    quotation_id: int,
    csrf_token: Optional[str] = Form(default=None),
    actor_name: str = Form(default=""),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    return _handle_lifecycle_transition(
        request,
        db,
        quotation_id,
        csrf_token=csrf_token,
        target_status="CANCELLED",
        actor_name=actor_name,
        reason=reason,
    )
