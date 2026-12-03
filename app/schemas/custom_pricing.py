"""Pydantic 2.x schemas for Custom Product Pricing (11 factors + approval workflow)."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

DIMENSION_UNITS: tuple[str, ...] = ("mm", "cm", "inches", "feet")
THICKNESS_UNITS: tuple[str, ...] = ("gauge", "mm")
INSTALLATION_OPTIONS: tuple[str, ...] = ("YES", "NO", "TO_BE_CONFIRMED")
MARGIN_TYPES: tuple[str, ...] = ("PERCENTAGE", "AMOUNT", "NOT_SPECIFIED")


def _clean_opt(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _parse_opt_decimal(
    value: object,
    *,
    field_label: str,
    allow_zero: bool = True,
    max_value: Decimal = Decimal("999999999999.99"),
) -> Optional[Decimal]:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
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
    return dec.quantize(Decimal("0.01"))


class PricingComponentInputSchema(BaseModel):
    """Structured component row for Material, Labour, Accessory, or Welding/Finishing."""

    component_category: Literal["MATERIAL", "LABOUR", "ACCESSORY", "WELDING_FINISHING"]
    item_name: str = Field(..., max_length=255)
    description: Optional[str] = Field(default=None, max_length=1000)
    material_grade: Optional[str] = Field(default=None, max_length=100)
    quantity: Optional[Decimal] = None
    unit: Optional[str] = Field(default=None, max_length=30)
    unit_cost: Optional[Decimal] = None
    total_cost: Optional[Decimal] = None
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("item_name", mode="before")
    @classmethod
    def validate_item_name(cls, value: object) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("Component description/name is required.")
        return text[:255]

    @field_validator("description", "material_grade", "unit", "notes", mode="before")
    @classmethod
    def strip_opt_fields(cls, value: Optional[str]) -> Optional[str]:
        return _clean_opt(value)

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_qty(cls, value: object) -> Optional[Decimal]:
        return _parse_opt_decimal(value, field_label="Component quantity", allow_zero=True)

    @field_validator("unit_cost", mode="before")
    @classmethod
    def validate_unit_cost(cls, value: object) -> Optional[Decimal]:
        return _parse_opt_decimal(value, field_label="Component unit cost", allow_zero=True)

    @field_validator("total_cost", mode="before")
    @classmethod
    def validate_total_cost(cls, value: object) -> Optional[Decimal]:
        return _parse_opt_decimal(value, field_label="Component total cost", allow_zero=True)


class CustomPricingFormSchema(BaseModel):
    """Validated 11-factor custom pricing worksheet and manual selling price."""

    # Optional quotation-item spec updates (never modifies master Product)
    item_description_snapshot: Optional[str] = Field(default=None, max_length=2000)
    item_dimensions_snapshot: Optional[str] = Field(default=None, max_length=150)
    item_material_snapshot: Optional[str] = Field(default=None, max_length=100)

    # Factor 1: Material Cost
    material_cost: Optional[Decimal] = None
    # Factor 2: Product Dimensions
    dimension_length: Optional[Decimal] = None
    dimension_width: Optional[Decimal] = None
    dimension_height: Optional[Decimal] = None
    dimension_unit: Optional[str] = Field(default=None, max_length=20)
    product_dimensions: Optional[str] = Field(default=None, max_length=1000)
    # Factor 3: Sheet Thickness
    thickness_value: Optional[Decimal] = None
    thickness_unit: Optional[str] = Field(default=None, max_length=20)
    sheet_material: Optional[str] = Field(default=None, max_length=100)
    sheet_thickness: Optional[str] = Field(default=None, max_length=50)
    # Factor 4: Labour / Fabrication
    labour_fabrication_cost: Optional[Decimal] = None
    # Factor 5: Previous Similar Product Prices
    prev_product_name: Optional[str] = Field(default=None, max_length=255)
    prev_quotation_number: Optional[str] = Field(default=None, max_length=64)
    prev_quotation_date: Optional[date] = None
    prev_selling_price: Optional[Decimal] = None
    prev_comparison_notes: Optional[str] = Field(default=None, max_length=2000)
    previous_similar_product_reference: Optional[str] = Field(default=None, max_length=2000)
    # Factor 6: Accessories and Components
    accessories_components_cost: Optional[Decimal] = None
    # Factor 7: Transportation
    transportation_requirement: Optional[str] = Field(default=None, max_length=150)
    transportation_cost: Optional[Decimal] = None
    transportation_included: Optional[bool] = None
    transportation_notes: Optional[str] = Field(default=None, max_length=2000)
    # Factor 8: Welding and Finishing
    welding_finishing_cost: Optional[Decimal] = None
    # Factor 9: Installation
    installation_required: Optional[str] = Field(default=None, max_length=30)
    installation_cost: Optional[Decimal] = None
    installation_included: Optional[bool] = None
    installation_notes: Optional[str] = Field(default=None, max_length=2000)
    # Factor 10: Profit Margin
    profit_margin: Optional[Decimal] = None
    margin_type: Optional[str] = Field(default=None, max_length=30)
    margin_notes: Optional[str] = Field(default=None, max_length=2000)
    # Factor 11: Stainless Steel Grade
    stainless_steel_grade: Optional[str] = Field(default=None, max_length=50)
    ss_grade_component: Optional[str] = Field(default=None, max_length=150)
    ss_grade_notes: Optional[str] = Field(default=None, max_length=2000)

    # Proposed Selling Price & Estimator Metadata
    manual_final_price: Optional[Decimal] = None
    estimator_name: Optional[str] = Field(default=None, max_length=150)
    estimation_date: Optional[date] = None
    estimator_notes: Optional[str] = Field(default=None, max_length=2000)

    components: list[PricingComponentInputSchema] = Field(default_factory=list)

    @field_validator(
        "item_description_snapshot",
        "item_dimensions_snapshot",
        "item_material_snapshot",
        "dimension_unit",
        "product_dimensions",
        "thickness_unit",
        "sheet_material",
        "sheet_thickness",
        "prev_product_name",
        "prev_quotation_number",
        "prev_comparison_notes",
        "previous_similar_product_reference",
        "transportation_requirement",
        "transportation_notes",
        "installation_required",
        "installation_notes",
        "margin_type",
        "margin_notes",
        "stainless_steel_grade",
        "ss_grade_component",
        "ss_grade_notes",
        "estimator_name",
        "estimator_notes",
        mode="before",
    )
    @classmethod
    def strip_text_fields(cls, value: Optional[str]) -> Optional[str]:
        return _clean_opt(value)

    @field_validator(
        "prev_quotation_date",
        "estimation_date",
        mode="before",
    )
    @classmethod
    def parse_opt_date(cls, value: object) -> Optional[date]:
        if value is None:
            return None
        raw = str(value).strip()
        if not raw:
            return None
        return date.fromisoformat(raw)

    @field_validator(
        "material_cost",
        "labour_fabrication_cost",
        "prev_selling_price",
        "accessories_components_cost",
        "transportation_cost",
        "welding_finishing_cost",
        "installation_cost",
        "profit_margin",
        "manual_final_price",
        mode="before",
    )
    @classmethod
    def validate_money_fields(cls, value: object, info: object) -> Optional[Decimal]:
        field_name = getattr(info, "field_name", "Amount")
        return _parse_opt_decimal(value, field_label=field_name.replace("_", " ").title())

    @field_validator("dimension_length", "dimension_width", "dimension_height", mode="before")
    @classmethod
    def validate_dimensions_numeric(cls, value: object) -> Optional[Decimal]:
        return _parse_opt_decimal(value, field_label="Dimension", allow_zero=False)

    @field_validator("thickness_value", mode="before")
    @classmethod
    def validate_thickness_numeric(cls, value: object) -> Optional[Decimal]:
        return _parse_opt_decimal(value, field_label="Sheet thickness", allow_zero=False)

    @model_validator(mode="after")
    def validate_units_for_numeric_specs(self) -> "CustomPricingFormSchema":
        if any(
            v is not None
            for v in (self.dimension_length, self.dimension_width, self.dimension_height)
        ):
            if not self.dimension_unit or self.dimension_unit not in DIMENSION_UNITS:
                raise ValueError(
                    "Please select a valid dimension unit (mm, cm, inches, or feet) "
                    "when entering numeric dimensions."
                )
        if self.thickness_value is not None:
            if not self.thickness_unit or self.thickness_unit not in THICKNESS_UNITS:
                raise ValueError(
                    "Please select a valid thickness unit (gauge or mm) "
                    "when entering numeric sheet thickness."
                )
        return self


class ApprovalDecisionSchema(BaseModel):
    """Validation for Approve / Reject / Return actions."""

    reviewer_name: Optional[str] = Field(default=None, max_length=150)
    decision_notes: Optional[str] = Field(default=None, max_length=2000)
    confirm_approval: bool = False

    @field_validator("reviewer_name", "decision_notes", mode="before")
    @classmethod
    def strip_fields(cls, value: Optional[str]) -> Optional[str]:
        return _clean_opt(value)
