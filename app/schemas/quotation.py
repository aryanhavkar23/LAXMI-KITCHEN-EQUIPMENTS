"""Pydantic 2.x schemas for Quotation and QuotationItem validation."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Optional

from pydantic import BaseModel, Field, field_validator


def _clean_optional_str(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _parse_decimal(
    value: object,
    *,
    field_label: str,
    allow_zero: bool = True,
    max_value: Decimal = Decimal("999999999999.99"),
    places: str = "0.01",
) -> Decimal:
    raw = str(value if value is not None else "").strip()
    if not raw:
        raise ValueError(f"{field_label} is required.")
    try:
        dec = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{field_label} must be a valid decimal number.") from exc
    if not dec.is_finite():
        raise ValueError(f"{field_label} must be a finite number.")
    if allow_zero and dec < Decimal("0"):
        raise ValueError(f"{field_label} cannot be negative.")
    if not allow_zero and dec <= Decimal("0"):
        raise ValueError(f"{field_label} must be greater than zero.")
    if dec > max_value:
        raise ValueError(f"{field_label} exceeds maximum allowed value.")
    return dec.quantize(Decimal(places))


class QuotationItemInputSchema(BaseModel):
    """Validated line item submitted in a quotation form."""

    product_id: Optional[int] = None
    product_name_snapshot: str = Field(..., max_length=255)
    description_snapshot: Optional[str] = Field(default=None, max_length=2000)
    dimensions_snapshot: Optional[str] = Field(default=None, max_length=150)
    material_snapshot: Optional[str] = Field(default=None, max_length=100)
    quantity: Decimal
    unit: str = Field(default="Nos", max_length=30)
    gst_rate: Decimal = Field(default=Decimal("18.00"))
    unit_price: Decimal
    is_custom_product: bool = False

    @field_validator("product_name_snapshot", mode="before")
    @classmethod
    def validate_item_name(cls, value: object) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("Item name is required.")
        return text[:255]

    @field_validator(
        "description_snapshot",
        "dimensions_snapshot",
        "material_snapshot",
        mode="before",
    )
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_str(value)

    @field_validator("unit", mode="before")
    @classmethod
    def validate_unit(cls, value: Optional[str]) -> str:
        cleaned = _clean_optional_str(value)
        return cleaned if cleaned else "Nos"

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_quantity(cls, value: object) -> Decimal:
        return _parse_decimal(value, field_label="Quantity", allow_zero=False)

    @field_validator("unit_price", mode="before")
    @classmethod
    def validate_unit_price(cls, value: object) -> Decimal:
        return _parse_decimal(value, field_label="Rate", allow_zero=True)

    @field_validator("gst_rate", mode="before")
    @classmethod
    def validate_gst_rate(cls, value: object) -> Decimal:
        raw = str(value if value is not None else "").strip()
        if not raw:
            return Decimal("18.00")
        return _parse_decimal(
            raw,
            field_label="GST %",
            allow_zero=True,
            max_value=Decimal("100.00"),
        )


class QuotationFormSchema(BaseModel):
    """Validated quotation header, charges, terms, and line items."""

    customer_id: int
    quotation_date: date
    validity_days: int = Field(default=10, ge=1, le=365)
    prepared_by: Optional[str] = Field(default=None, max_length=150)
    subject: str = Field(default="QUOTATION FOR KITCHEN EQUIPMENT", max_length=255)

    customer_contact_person_snapshot: Optional[str] = Field(default=None, max_length=255)
    customer_phone_snapshot: Optional[str] = Field(default=None, max_length=50)
    customer_email_snapshot: Optional[str] = Field(default=None, max_length=255)
    customer_address_snapshot: Optional[str] = Field(default=None, max_length=1000)

    packing_charge: Optional[Decimal] = None
    transportation_charge: Optional[Decimal] = None
    installation_charge: Optional[Decimal] = None

    terms_and_conditions_text: Optional[str] = Field(default=None, max_length=5000)
    material_specifications_text: Optional[str] = Field(default=None, max_length=5000)
    warranty_text: Optional[str] = Field(default=None, max_length=5000)

    items: list[QuotationItemInputSchema] = Field(..., min_length=1)

    @field_validator("subject", mode="before")
    @classmethod
    def validate_subject(cls, value: Optional[str]) -> str:
        cleaned = _clean_optional_str(value)
        return cleaned if cleaned else "QUOTATION FOR KITCHEN EQUIPMENT"

    @field_validator(
        "prepared_by",
        "customer_contact_person_snapshot",
        "customer_phone_snapshot",
        "customer_email_snapshot",
        "customer_address_snapshot",
        "terms_and_conditions_text",
        "material_specifications_text",
        "warranty_text",
        mode="before",
    )
    @classmethod
    def strip_optional_fields(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_str(value)

    @field_validator(
        "packing_charge",
        "transportation_charge",
        "installation_charge",
        mode="before",
    )
    @classmethod
    def validate_optional_charge(cls, value: object) -> Optional[Decimal]:
        raw = str(value if value is not None else "").strip()
        if not raw:
            return None
        return _parse_decimal(raw, field_label="Charge amount", allow_zero=True)
