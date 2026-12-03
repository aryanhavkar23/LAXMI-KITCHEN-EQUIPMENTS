"""Pydantic 2.x schemas for Customer validation."""

import re
from typing import Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

CUSTOMER_TYPES: tuple[str, ...] = (
    "HOTEL",
    "RESTAURANT",
    "HOSPITAL",
    "CANTEEN",
    "EDUCATIONAL_INSTITUTION",
    "SWEET_SHOP",
    "BAKERY",
    "FOOD_CART",
    "OTHER",
)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
_PHONE_ALLOWED_RE = re.compile(r"^[0-9+\-\s()]+$")


def _clean_optional_str(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


class CustomerFormSchema(BaseModel):
    """Validated customer creation/update payload."""

    customer_name: str = Field(..., max_length=255)
    contact_person: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=50)
    email: Optional[str] = Field(default=None, max_length=255)
    address: Optional[str] = Field(default=None, max_length=1000)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    pincode: Optional[str] = Field(default=None, max_length=20)
    gstin: Optional[str] = Field(default=None, max_length=20)
    customer_type: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("customer_name", mode="before")
    @classmethod
    def validate_customer_name(cls, value: object) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("Customer / organization name is required.")
        return text

    @field_validator(
        "contact_person",
        "address",
        "city",
        "state",
        "customer_type",
        "notes",
        mode="before",
    )
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_str(value)

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        if not _PHONE_ALLOWED_RE.match(cleaned):
            raise ValueError("Phone number may contain only digits, spaces, +, -, and parentheses.")
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) < 7 or len(digits) > 15:
            raise ValueError("Phone number must contain between 7 and 15 digits.")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def validate_email(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned.lower()

    @field_validator("pincode", mode="before")
    @classmethod
    def validate_pincode(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        if not _PINCODE_RE.match(cleaned):
            raise ValueError("PIN code must be a valid 6-digit Indian postal code.")
        return cleaned

    @field_validator("gstin", mode="before")
    @classmethod
    def validate_gstin(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        normalized = cleaned.upper()
        if not _GSTIN_RE.match(normalized):
            raise ValueError(
                "GSTIN must be a valid 15-character format (e.g., 27ABCDE1234F1Z5)."
            )
        return normalized


def extract_field_errors(exc: ValidationError) -> dict[str, str]:
    """Convert a Pydantic ValidationError into a field-name -> message dict."""
    errors: dict[str, str] = {}
    for err in exc.errors():
        loc = err.get("loc", ())
        field_name = str(loc[0]) if loc else "__all__"
        if field_name not in errors:
            msg = str(err.get("msg", "Invalid value."))
            if msg.startswith("Value error, "):
                msg = msg[len("Value error, "):]
            errors[field_name] = msg
    return errors
