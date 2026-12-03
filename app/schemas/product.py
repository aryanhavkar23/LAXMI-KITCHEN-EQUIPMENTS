"""Pydantic 2.x schemas for Product validation."""

from decimal import Decimal, InvalidOperation
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.models.product import PRODUCT_TYPES


def _clean_optional_str(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


class ProductFormSchema(BaseModel):
    """Validated product creation/update payload."""

    product_code: str = Field(..., max_length=64)
    product_name: str = Field(..., max_length=255)
    category: str = Field(default="Uncategorized", max_length=100)
    product_type: str = Field(default="STANDARD_MANUFACTURED", max_length=50)
    description: Optional[str] = Field(default=None, max_length=2000)
    material: Optional[str] = Field(default=None, max_length=100)
    stainless_steel_grade: Optional[str] = Field(default=None, max_length=50)
    dimensions: Optional[str] = Field(default=None, max_length=150)
    sheet_thickness: Optional[str] = Field(default=None, max_length=50)
    default_unit: str = Field(default="Nos", max_length=30)
    sample_unit_price: Optional[Decimal] = Field(default=None)
    price_classification: Literal["sample", "configured"] = Field(default="sample")
    warranty_description: Optional[str] = Field(default=None, max_length=1000)
    source_reference: Optional[str] = Field(default=None, max_length=255)

    @field_validator("product_code", mode="before")
    @classmethod
    def validate_product_code(cls, value: object) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("Product code is required.")
        if len(text) > 64:
            raise ValueError("Product code must be at most 64 characters.")
        return text

    @field_validator("product_name", mode="before")
    @classmethod
    def validate_product_name(cls, value: object) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("Product name is required.")
        if len(text) > 255:
            raise ValueError("Product name must be at most 255 characters.")
        return text

    @field_validator("category", mode="before")
    @classmethod
    def validate_category(cls, value: Optional[str]) -> str:
        cleaned = _clean_optional_str(value)
        return cleaned if cleaned else "Uncategorized"

    @field_validator("product_type", mode="before")
    @classmethod
    def validate_product_type(cls, value: Optional[str]) -> str:
        cleaned = _clean_optional_str(value) or "STANDARD_MANUFACTURED"
        if cleaned not in PRODUCT_TYPES:
            raise ValueError("Please select a valid product type.")
        return cleaned

    @field_validator("default_unit", mode="before")
    @classmethod
    def validate_default_unit(cls, value: Optional[str]) -> str:
        cleaned = _clean_optional_str(value)
        return cleaned if cleaned else "Nos"

    @field_validator(
        "description",
        "material",
        "stainless_steel_grade",
        "dimensions",
        "sheet_thickness",
        "warranty_description",
        "source_reference",
        mode="before",
    )
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_str(value)

    @field_validator("sample_unit_price", mode="before")
    @classmethod
    def validate_sample_unit_price(cls, value: object) -> Optional[Decimal]:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            raw = stripped
        elif isinstance(value, Decimal):
            raw = str(value)
        else:
            raw = str(value).strip()
            if not raw:
                return None

        try:
            amount = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError("Unit price must be a valid decimal number.") from exc

        if not amount.is_finite():
            raise ValueError("Unit price must be a finite number.")
        if amount < Decimal("0"):
            raise ValueError("Unit price cannot be negative.")
        if amount > Decimal("999999999999.99"):
            raise ValueError("Unit price exceeds maximum allowed value.")

        return amount.quantize(Decimal("0.01"))

    @field_validator("price_classification", mode="before")
    @classmethod
    def validate_price_classification(cls, value: Optional[str]) -> str:
        cleaned = (_clean_optional_str(value) or "sample").lower()
        if cleaned not in ("sample", "configured"):
            raise ValueError("Price classification must be 'sample' or 'configured'.")
        return cleaned

    @property
    def is_sample_price(self) -> bool:
        return self.price_classification == "sample"
