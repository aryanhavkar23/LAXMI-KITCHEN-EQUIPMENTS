"""Pydantic 2.x schemas for centralized quotation calculation rules and results."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

RuleVerificationState = Literal["NOT_CONFIGURED", "CONFIGURED_UNVERIFIED", "VERIFIED"]
GSTMode = Literal["NOT_CONFIGURED", "EXCLUSIVE", "INCLUSIVE"]
ChargeMode = Literal["NOT_CONFIGURED", "MANUAL_ONLY", "PERCENTAGE_OF_SUBTOTAL"]
DiscountMode = Literal["NONE", "FIXED_AMOUNT", "PERCENTAGE"]
RoundingMode = Literal["ROUND_HALF_UP", "ROUND_HALF_EVEN", "ROUND_DOWN"]


class CalculationRuleConfig(BaseModel):
    """Explicit configuration for quotation calculation rules.

    Default prototype configuration keeps all unconfirmed company rules marked
    as CONFIGURED_UNVERIFIED or NOT_CONFIGURED so financial_verified remains False.
    """

    config_version: str = "prototype-v1"

    gst_mode: GSTMode = "EXCLUSIVE"
    gst_state: RuleVerificationState = "CONFIGURED_UNVERIFIED"

    packing_mode: ChargeMode = "MANUAL_ONLY"
    packing_rate_percent: Optional[Decimal] = None
    packing_state: RuleVerificationState = "CONFIGURED_UNVERIFIED"

    transportation_mode: ChargeMode = "MANUAL_ONLY"
    transportation_state: RuleVerificationState = "CONFIGURED_UNVERIFIED"

    installation_mode: ChargeMode = "MANUAL_ONLY"
    installation_rate_percent: Optional[Decimal] = None
    installation_state: RuleVerificationState = "CONFIGURED_UNVERIFIED"

    charge_taxability_state: RuleVerificationState = "NOT_CONFIGURED"
    charges_taxable: bool = False
    charges_gst_rate: Decimal = Decimal("18.00")

    discount_mode: DiscountMode = "NONE"
    discount_value: Decimal = Decimal("0.00")
    discount_state: RuleVerificationState = "CONFIGURED_UNVERIFIED"

    rounding_mode: RoundingMode = "ROUND_HALF_UP"
    rounding_precision: str = "0.01"
    rounding_state: RuleVerificationState = "CONFIGURED_UNVERIFIED"

    @property
    def is_fully_verified(self) -> bool:
        """True only when every required business rule is explicitly VERIFIED."""
        required_states = (
            self.gst_state,
            self.packing_state,
            self.transportation_state,
            self.installation_state,
            self.charge_taxability_state,
            self.discount_state,
            self.rounding_state,
        )
        return (
            all(state == "VERIFIED" for state in required_states)
            and self.gst_mode != "NOT_CONFIGURED"
        )


class CalculationItemInput(BaseModel):
    """Normalized item input for the centralized calculation engine."""

    serial_number: int = Field(..., ge=1)
    product_name: str
    quantity: Decimal
    unit_price: Decimal
    gst_rate: Optional[Decimal] = Decimal("18.00")
    transportation_included: Optional[bool] = None
    installation_included: Optional[bool] = None


class CalculationChargeInput(BaseModel):
    """Normalized additional charge input."""

    packing_charge: Optional[Decimal] = None
    transportation_charge: Optional[Decimal] = None
    installation_charge: Optional[Decimal] = None
    other_charges: list[tuple[str, Decimal, Optional[bool]]] = Field(default_factory=list)


class CalculatedItemResult(BaseModel):
    """Calculated line-level output."""

    serial_number: int
    product_name: str
    quantity: Decimal
    unit_price: Decimal
    gst_rate: Decimal
    base_amount: Decimal
    tax_amount: Decimal
    line_total_with_tax: Decimal


class QuotationCalculationResult(BaseModel):
    """Structured output returned by QuotationCalculationService."""

    calculation_version: str
    calculated_at: datetime
    items: list[CalculatedItemResult]

    subtotal: Decimal
    discount_type: str
    discount_value: Decimal
    discount_amount: Decimal

    packing_charge: Decimal
    transportation_charge: Decimal
    installation_charge: Decimal
    other_charges_total: Decimal
    charges_total: Decimal

    taxable_amount: Decimal
    total_tax: Decimal
    grand_total: Optional[Decimal]

    financial_verified: bool
    unresolved_rules: list[str]
    warnings: list[str]
    applied_config: CalculationRuleConfig
