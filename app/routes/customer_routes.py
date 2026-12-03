"""Customer Management HTML routes."""

from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.customer import CUSTOMER_TYPES, CustomerFormSchema, extract_field_errors
from app.services.csrf import get_or_create_csrf_token, set_csrf_cookie, verify_csrf_token
from app.services.customer_service import CustomerService

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(prefix="/customers", tags=["Customers"])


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
        "active_nav": "customers",
        "customer_types": CUSTOMER_TYPES,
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
        },
        status_code=status.HTTP_403_FORBIDDEN,
    )


def _not_found_response(request: Request, customer_id: int) -> HTMLResponse:
    return _render(
        "error.html",
        request,
        {
            "error_title": "Customer Not Found (404)",
            "error_message": f"No customer record exists with ID #{customer_id}.",
        },
        status_code=status.HTTP_404_NOT_FOUND,
    )


@router.get("", response_class=HTMLResponse)
def list_customers(
    request: Request,
    q: str = Query(default=""),
    status_filter: str = Query(default="active", alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10),
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    result = CustomerService.list_customers(
        db,
        status=status_filter,
        search=q,
        page=page,
        page_size=page_size,
    )
    return _render(
        "customers/list.html",
        request,
        {
            "customers": result["items"],
            "total": result["total"],
            "page": result["page"],
            "page_size": result["page_size"],
            "total_pages": result["total_pages"],
            "status_filter": result["status"],
            "search_query": result["search"],
            "flash_msg": msg,
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_customer_form(request: Request) -> HTMLResponse:
    return _render(
        "customers/create.html",
        request,
        {
            "form_data": {},
            "errors": {},
            "duplicate_warnings": [],
        },
    )


@router.post("", response_class=HTMLResponse)
def create_customer(
    request: Request,
    csrf_token: Optional[str] = Form(default=None),
    confirm_duplicate: Optional[str] = Form(default=None),
    customer_name: str = Form(default=""),
    contact_person: str = Form(default=""),
    phone: str = Form(default=""),
    email: str = Form(default=""),
    address: str = Form(default=""),
    city: str = Form(default=""),
    state: str = Form(default=""),
    pincode: str = Form(default=""),
    gstin: str = Form(default=""),
    customer_type: str = Form(default=""),
    notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    raw_form = {
        "customer_name": customer_name,
        "contact_person": contact_person,
        "phone": phone,
        "email": email,
        "address": address,
        "city": city,
        "state": state,
        "pincode": pincode,
        "gstin": gstin,
        "customer_type": customer_type,
        "notes": notes,
    }

    try:
        validated = CustomerFormSchema(**raw_form)
    except ValidationError as exc:
        return _render(
            "customers/create.html",
            request,
            {
                "form_data": raw_form,
                "errors": extract_field_errors(exc),
                "duplicate_warnings": [],
            },
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    customer, warnings = CustomerService.create_customer(
        db,
        validated,
        confirm_duplicate=(confirm_duplicate == "1"),
    )
    if warnings:
        return _render(
            "customers/create.html",
            request,
            {
                "form_data": raw_form,
                "errors": {},
                "duplicate_warnings": warnings,
            },
            status_code=status.HTTP_200_OK,
        )

    assert customer is not None
    return RedirectResponse(
        url=f"/customers/{customer.id}?msg=created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/{customer_id}", response_class=HTMLResponse)
def customer_detail(
    request: Request,
    customer_id: int,
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    customer = CustomerService.get_customer(db, customer_id)
    if customer is None:
        return _not_found_response(request, customer_id)

    return _render(
        "customers/detail.html",
        request,
        {
            "customer": customer,
            "flash_msg": msg,
        },
    )


@router.get("/{customer_id}/edit", response_class=HTMLResponse)
def edit_customer_form(
    request: Request,
    customer_id: int,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    customer = CustomerService.get_customer(db, customer_id)
    if customer is None:
        return _not_found_response(request, customer_id)

    form_data = {
        "customer_name": customer.customer_name,
        "contact_person": customer.contact_person or "",
        "phone": customer.phone or "",
        "email": customer.email or "",
        "address": customer.address or "",
        "city": customer.city or "",
        "state": customer.state or "",
        "pincode": customer.pincode or "",
        "gstin": customer.gstin or "",
        "customer_type": customer.customer_type or "",
        "notes": customer.notes or "",
    }
    return _render(
        "customers/edit.html",
        request,
        {
            "customer": customer,
            "form_data": form_data,
            "errors": {},
            "duplicate_warnings": [],
        },
    )


@router.post("/{customer_id}/edit", response_class=HTMLResponse)
def update_customer(
    request: Request,
    customer_id: int,
    csrf_token: Optional[str] = Form(default=None),
    confirm_duplicate: Optional[str] = Form(default=None),
    customer_name: str = Form(default=""),
    contact_person: str = Form(default=""),
    phone: str = Form(default=""),
    email: str = Form(default=""),
    address: str = Form(default=""),
    city: str = Form(default=""),
    state: str = Form(default=""),
    pincode: str = Form(default=""),
    gstin: str = Form(default=""),
    customer_type: str = Form(default=""),
    notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    customer = CustomerService.get_customer(db, customer_id)
    if customer is None:
        return _not_found_response(request, customer_id)

    raw_form = {
        "customer_name": customer_name,
        "contact_person": contact_person,
        "phone": phone,
        "email": email,
        "address": address,
        "city": city,
        "state": state,
        "pincode": pincode,
        "gstin": gstin,
        "customer_type": customer_type,
        "notes": notes,
    }

    try:
        validated = CustomerFormSchema(**raw_form)
    except ValidationError as exc:
        return _render(
            "customers/edit.html",
            request,
            {
                "customer": customer,
                "form_data": raw_form,
                "errors": extract_field_errors(exc),
                "duplicate_warnings": [],
            },
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    updated, warnings = CustomerService.update_customer(
        db,
        customer,
        validated,
        confirm_duplicate=(confirm_duplicate == "1"),
    )
    if warnings:
        return _render(
            "customers/edit.html",
            request,
            {
                "customer": customer,
                "form_data": raw_form,
                "errors": {},
                "duplicate_warnings": warnings,
            },
            status_code=status.HTTP_200_OK,
        )

    assert updated is not None
    return RedirectResponse(
        url=f"/customers/{updated.id}?msg=updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{customer_id}/deactivate", response_class=HTMLResponse)
def deactivate_customer(
    request: Request,
    customer_id: int,
    csrf_token: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    customer = CustomerService.get_customer(db, customer_id)
    if customer is None:
        return _not_found_response(request, customer_id)

    CustomerService.deactivate_customer(db, customer)
    return RedirectResponse(
        url=f"/customers/{customer.id}?msg=deactivated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{customer_id}/activate", response_class=HTMLResponse)
def activate_customer(
    request: Request,
    customer_id: int,
    csrf_token: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    customer = CustomerService.get_customer(db, customer_id)
    if customer is None:
        return _not_found_response(request, customer_id)

    CustomerService.activate_customer(db, customer)
    return RedirectResponse(
        url=f"/customers/{customer.id}?msg=activated",
        status_code=status.HTTP_303_SEE_OTHER,
    )
