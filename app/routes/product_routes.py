"""Product Management HTML routes."""

from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.product import PRODUCT_TYPES
from app.schemas.customer import extract_field_errors
from app.schemas.product import ProductFormSchema
from app.services.csrf import get_or_create_csrf_token, set_csrf_cookie, verify_csrf_token
from app.services.product_service import ProductService

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _format_inr(value: Optional[Decimal]) -> str:
    """Format a Decimal amount in standard INR display format."""
    if value is None:
        return "Price Not Configured"
    return f"₹{value:,.2f}"


templates.env.filters["inr"] = _format_inr

router = APIRouter(prefix="/products", tags=["Products"])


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
        "active_nav": "products",
        "product_types": PRODUCT_TYPES,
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
            "back_url": "/products",
            "back_label": "Back to Products",
        },
        status_code=status.HTTP_403_FORBIDDEN,
    )


def _not_found_response(request: Request, product_id: int) -> HTMLResponse:
    return _render(
        "error.html",
        request,
        {
            "error_title": "Product Not Found (404)",
            "error_message": f"No product record exists with ID #{product_id}.",
            "back_url": "/products",
            "back_label": "Back to Products",
        },
        status_code=status.HTTP_404_NOT_FOUND,
    )


@router.get("", response_class=HTMLResponse)
def list_products(
    request: Request,
    q: str = Query(default=""),
    status_filter: str = Query(default="active", alias="status"),
    category: str = Query(default=""),
    product_type: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10),
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    result = ProductService.list_products(
        db,
        status=status_filter,
        category=category,
        product_type=product_type,
        search=q,
        page=page,
        page_size=page_size,
    )
    return _render(
        "products/list.html",
        request,
        {
            "products": result["items"],
            "total": result["total"],
            "page": result["page"],
            "page_size": result["page_size"],
            "total_pages": result["total_pages"],
            "status_filter": result["status"],
            "category_filter": result["category"],
            "product_type_filter": result["product_type"],
            "search_query": result["search"],
            "categories": result["categories"],
            "flash_msg": msg,
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_product_form(request: Request) -> HTMLResponse:
    return _render(
        "products/create.html",
        request,
        {
            "form_data": {
                "default_unit": "Nos",
                "product_type": "STANDARD_MANUFACTURED",
                "price_classification": "sample",
            },
            "errors": {},
            "name_warnings": [],
            "price_warning": None,
        },
    )


@router.post("", response_class=HTMLResponse)
def create_product(
    request: Request,
    csrf_token: Optional[str] = Form(default=None),
    confirm_duplicate_name: Optional[str] = Form(default=None),
    product_code: str = Form(default=""),
    product_name: str = Form(default=""),
    category: str = Form(default=""),
    product_type: str = Form(default="STANDARD_MANUFACTURED"),
    description: str = Form(default=""),
    material: str = Form(default=""),
    stainless_steel_grade: str = Form(default=""),
    dimensions: str = Form(default=""),
    sheet_thickness: str = Form(default=""),
    default_unit: str = Form(default="Nos"),
    sample_unit_price: str = Form(default=""),
    price_classification: str = Form(default="sample"),
    warranty_description: str = Form(default=""),
    source_reference: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    raw_form = {
        "product_code": product_code,
        "product_name": product_name,
        "category": category,
        "product_type": product_type,
        "description": description,
        "material": material,
        "stainless_steel_grade": stainless_steel_grade,
        "dimensions": dimensions,
        "sheet_thickness": sheet_thickness,
        "default_unit": default_unit,
        "sample_unit_price": sample_unit_price,
        "price_classification": price_classification,
        "warranty_description": warranty_description,
        "source_reference": source_reference,
    }

    try:
        validated = ProductFormSchema(**raw_form)
    except ValidationError as exc:
        return _render(
            "products/create.html",
            request,
            {
                "form_data": raw_form,
                "errors": extract_field_errors(exc),
                "name_warnings": [],
                "price_warning": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    product, code_errors, name_warnings = ProductService.create_product(
        db,
        validated,
        confirm_duplicate_name=(confirm_duplicate_name == "1"),
    )
    if code_errors:
        return _render(
            "products/create.html",
            request,
            {
                "form_data": raw_form,
                "errors": code_errors,
                "name_warnings": [],
                "price_warning": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if name_warnings:
        return _render(
            "products/create.html",
            request,
            {
                "form_data": raw_form,
                "errors": {},
                "name_warnings": name_warnings,
                "price_warning": None,
            },
            status_code=status.HTTP_200_OK,
        )

    assert product is not None
    return RedirectResponse(
        url=f"/products/{product.id}?msg=created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/{product_id}", response_class=HTMLResponse)
def product_detail(
    request: Request,
    product_id: int,
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    product = ProductService.get_product(db, product_id)
    if product is None:
        return _not_found_response(request, product_id)

    return _render(
        "products/detail.html",
        request,
        {
            "product": product,
            "flash_msg": msg,
        },
    )


@router.get("/{product_id}/edit", response_class=HTMLResponse)
def edit_product_form(
    request: Request,
    product_id: int,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    product = ProductService.get_product(db, product_id)
    if product is None:
        return _not_found_response(request, product_id)

    form_data = {
        "product_code": product.product_code,
        "product_name": product.product_name,
        "category": product.category,
        "product_type": product.product_type,
        "description": product.description or "",
        "material": product.material or "",
        "stainless_steel_grade": product.stainless_steel_grade or "",
        "dimensions": product.dimensions or "",
        "sheet_thickness": product.sheet_thickness or "",
        "default_unit": product.default_unit,
        "sample_unit_price": str(product.sample_unit_price) if product.sample_unit_price is not None else "",
        "price_classification": "sample" if product.is_sample_price else "configured",
        "warranty_description": product.warranty_description or "",
        "source_reference": product.source_reference or "",
    }
    return _render(
        "products/edit.html",
        request,
        {
            "product": product,
            "form_data": form_data,
            "errors": {},
            "name_warnings": [],
            "price_warning": None,
        },
    )


@router.post("/{product_id}/edit", response_class=HTMLResponse)
def update_product(
    request: Request,
    product_id: int,
    csrf_token: Optional[str] = Form(default=None),
    confirm_duplicate_name: Optional[str] = Form(default=None),
    confirm_price_classification_change: Optional[str] = Form(default=None),
    product_code: str = Form(default=""),
    product_name: str = Form(default=""),
    category: str = Form(default=""),
    product_type: str = Form(default="STANDARD_MANUFACTURED"),
    description: str = Form(default=""),
    material: str = Form(default=""),
    stainless_steel_grade: str = Form(default=""),
    dimensions: str = Form(default=""),
    sheet_thickness: str = Form(default=""),
    default_unit: str = Form(default="Nos"),
    sample_unit_price: str = Form(default=""),
    price_classification: str = Form(default="sample"),
    warranty_description: str = Form(default=""),
    source_reference: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    product = ProductService.get_product(db, product_id)
    if product is None:
        return _not_found_response(request, product_id)

    raw_form = {
        "product_code": product_code,
        "product_name": product_name,
        "category": category,
        "product_type": product_type,
        "description": description,
        "material": material,
        "stainless_steel_grade": stainless_steel_grade,
        "dimensions": dimensions,
        "sheet_thickness": sheet_thickness,
        "default_unit": default_unit,
        "sample_unit_price": sample_unit_price,
        "price_classification": price_classification,
        "warranty_description": warranty_description,
        "source_reference": source_reference,
    }

    try:
        validated = ProductFormSchema(**raw_form)
    except ValidationError as exc:
        return _render(
            "products/edit.html",
            request,
            {
                "product": product,
                "form_data": raw_form,
                "errors": extract_field_errors(exc),
                "name_warnings": [],
                "price_warning": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    updated, code_errors, name_warnings, price_warning = ProductService.update_product(
        db,
        product,
        validated,
        confirm_duplicate_name=(confirm_duplicate_name == "1"),
        confirm_price_classification_change=(confirm_price_classification_change == "1"),
    )
    if code_errors:
        return _render(
            "products/edit.html",
            request,
            {
                "product": product,
                "form_data": raw_form,
                "errors": code_errors,
                "name_warnings": [],
                "price_warning": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if price_warning or name_warnings:
        return _render(
            "products/edit.html",
            request,
            {
                "product": product,
                "form_data": raw_form,
                "errors": {},
                "name_warnings": name_warnings,
                "price_warning": price_warning,
            },
            status_code=status.HTTP_200_OK,
        )

    assert updated is not None
    return RedirectResponse(
        url=f"/products/{updated.id}?msg=updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{product_id}/deactivate", response_class=HTMLResponse)
def deactivate_product(
    request: Request,
    product_id: int,
    csrf_token: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    product = ProductService.get_product(db, product_id)
    if product is None:
        return _not_found_response(request, product_id)

    ProductService.deactivate_product(db, product)
    return RedirectResponse(
        url=f"/products/{product.id}?msg=deactivated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{product_id}/activate", response_class=HTMLResponse)
def activate_product(
    request: Request,
    product_id: int,
    csrf_token: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
) -> Any:
    if not verify_csrf_token(request, csrf_token):
        return _csrf_error_response(request)

    product = ProductService.get_product(db, product_id)
    if product is None:
        return _not_found_response(request, product_id)

    ProductService.activate_product(db, product)
    return RedirectResponse(
        url=f"/products/{product.id}?msg=activated",
        status_code=status.HTTP_303_SEE_OTHER,
    )
