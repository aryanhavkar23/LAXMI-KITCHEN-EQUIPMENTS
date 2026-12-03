"""Centralized, configurable Decimal-only Quotation Calculation Engine.

This service is the single authoritative source of truth for all quotation
calculations across creation, draft editing, custom pricing approval, HTML
preview, and ReportLab PDF generation.
"""

from datetime import datetime, timezone
from decimal import (
    Decimal,
    ROUND_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
)
import json
from typing import Optional

from app.models.quotation_revision import QuotationRevision
from app.schemas.calculation import (
    CalculatedItemResult,
    CalculationChargeInput,
    CalculationItemInput,
    CalculationRuleConfig,
    QuotationCalculationResult,
)

HUNDRED = Decimal("100")
ZERO = Decimal("0.00")

_ROUNDING_MAP = {
    "ROUND_HALF_UP": ROUND_HALF_UP,
    "ROUND_HALF_EVEN": ROUND_HALF_EVEN,
    "ROUND_DOWN": ROUND_DOWN,
}


def _validate_finite_non_negative(
    value: Decimal,
    *,
    label: str,
    allow_zero: bool = True,
) -> Decimal:
    if not isinstance(value, Decimal):
        raise ValueError(f"{label} must be a Decimal.")
    if not value.is_finite():
        raise ValueError(f"{label} must be a finite number.")
    if allow_zero and value < Decimal("0"):
        raise ValueError(f"{label} cannot be negative.")
    if not allow_zero and value <= Decimal("0"):
        raise ValueError(f"{label} must be greater than zero.")
    return value


def _round_decimal(value: Decimal, config: CalculationRuleConfig) -> Decimal:
    rounding_mode = _ROUNDING_MAP.get(config.rounding_mode, ROUND_HALF_UP)
    return value.quantize(Decimal(config.rounding_precision), rounding=rounding_mode)


class QuotationCalculationService:
    """Single authoritative calculation engine for quotations."""

    @staticmethod
    def default_prototype_config() -> CalculationRuleConfig:
        """Return explicit prototype default rules (marked unverified)."""
        return CalculationRuleConfig()

    @staticmethod
    def collect_unresolved_rules(
        config: CalculationRuleConfig,
        *,
        has_discount: bool = True,
        has_packing: bool = True,
        has_transport: bool = True,
        has_installation: bool = True,
        has_any_charges: bool = True,
    ) -> tuple[bool, list[str]]:
        """Evaluate applicable rules and return (financial_verified, unresolved_rules)."""
        unresolved: list[str] = []

        # Always applicable: GST and Rounding
        if config.gst_mode == "NOT_CONFIGURED":
            unresolved.append("GST mode is NOT_CONFIGURED; grand total cannot be finalized.")
        elif config.gst_state != "VERIFIED":
            unresolved.append(
                "GST inclusive/exclusive treatment and item-level tax order not confirmed."
            )

        if config.rounding_state != "VERIFIED":
            unresolved.append(
                f"Rounding policy ({config.rounding_mode} to {config.rounding_precision}) not confirmed."
            )

        # Applicable when packing is used or percentage-configured
        if (has_packing or config.packing_mode == "PERCENTAGE_OF_SUBTOTAL") and config.packing_state != "VERIFIED":
            unresolved.append("Packing @1% calculation basis not confirmed (manual entry used).")

        if has_transport and config.transportation_state != "VERIFIED":
            unresolved.append("Transportation charge policy not confirmed (manual entry used).")

        if (
            has_installation or config.installation_mode == "PERCENTAGE_OF_SUBTOTAL"
        ) and config.installation_state != "VERIFIED":
            unresolved.append(
                "Installation (3% Pune / 6% outside Pune) calculation basis not confirmed."
            )

        if has_any_charges and config.charge_taxability_state != "VERIFIED":
            unresolved.append("Taxability of Packing, Transportation, and Installation not confirmed.")

        if (has_discount or config.discount_mode != "NONE") and config.discount_state != "VERIFIED":
            unresolved.append("Company discount policy and tax order not confirmed.")

        return (len(unresolved) == 0), unresolved

    @staticmethod
    def calculate(
        items: list[CalculationItemInput],
        charges: Optional[CalculationChargeInput] = None,
        config: Optional[CalculationRuleConfig] = None,
    ) -> QuotationCalculationResult:
        """Execute staged Decimal calculation and return structured result."""
        cfg = config or QuotationCalculationService.default_prototype_config()
        charge_input = charges or CalculationChargeInput()
        warnings: list[str] = []

        # Stage 1: Item Amounts
        calculated_items: list[CalculatedItemResult] = []
        subtotal = ZERO
        items_tax_total = ZERO
        any_transport_included = False
        any_install_included = False

        for item in items:
            qty = _validate_finite_non_negative(
                item.quantity, label=f"Quantity for '{item.product_name}'", allow_zero=False
            )
            rate = _validate_finite_non_negative(
                item.unit_price, label=f"Rate for '{item.product_name}'", allow_zero=True
            )
            gst_rate = _validate_finite_non_negative(
                item.gst_rate if item.gst_rate is not None else ZERO,
                label=f"GST % for '{item.product_name}'",
                allow_zero=True,
            )
            if gst_rate > HUNDRED:
                raise ValueError(f"GST % for '{item.product_name}' cannot exceed 100.")

            if item.transportation_included is True:
                any_transport_included = True
            if item.installation_included is True:
                any_install_included = True

            raw_amount = qty * rate
            if cfg.gst_mode == "INCLUSIVE":
                gross = _round_decimal(raw_amount, cfg)
                base_amount = _round_decimal(
                    (gross * HUNDRED) / (HUNDRED + gst_rate), cfg
                )
                tax_amount = gross - base_amount
                line_total = gross
            elif cfg.gst_mode == "EXCLUSIVE":
                base_amount = _round_decimal(raw_amount, cfg)
                tax_amount = _round_decimal((base_amount * gst_rate) / HUNDRED, cfg)
                line_total = base_amount + tax_amount
            else:
                # NOT_CONFIGURED: do not invent tax
                base_amount = _round_decimal(raw_amount, cfg)
                tax_amount = ZERO
                line_total = base_amount

            subtotal += base_amount
            items_tax_total += tax_amount
            calculated_items.append(
                CalculatedItemResult(
                    serial_number=item.serial_number,
                    product_name=item.product_name,
                    quantity=qty,
                    unit_price=rate,
                    gst_rate=gst_rate,
                    base_amount=base_amount,
                    tax_amount=tax_amount,
                    line_total_with_tax=line_total,
                )
            )

        subtotal = _round_decimal(subtotal, cfg)

        # Stage 2 & 5: Discount (only if explicitly configured)
        discount_amount = ZERO
        if cfg.discount_mode == "FIXED_AMOUNT":
            disc_val = _validate_finite_non_negative(
                cfg.discount_value, label="Discount amount", allow_zero=True
            )
            if disc_val > subtotal:
                raise ValueError("Discount amount cannot exceed item subtotal.")
            discount_amount = _round_decimal(disc_val, cfg)
        elif cfg.discount_mode == "PERCENTAGE":
            disc_pct = _validate_finite_non_negative(
                cfg.discount_value, label="Discount percentage", allow_zero=True
            )
            if disc_pct > HUNDRED:
                raise ValueError("Discount percentage cannot exceed 100%.")
            discount_amount = _round_decimal((subtotal * disc_pct) / HUNDRED, cfg)

        discounted_subtotal = _round_decimal(subtotal - discount_amount, cfg)

        # Stage 3: Additional Charges (never apply unconfirmed percentages; prevent double counting)
        packing = _validate_finite_non_negative(
            charge_input.packing_charge if charge_input.packing_charge is not None else ZERO,
            label="Packing charge",
        )
        if (
            cfg.packing_mode == "PERCENTAGE_OF_SUBTOTAL"
            and cfg.packing_rate_percent is not None
            and charge_input.packing_charge is None
        ):
            packing = _round_decimal((subtotal * cfg.packing_rate_percent) / HUNDRED, cfg)

        transport = _validate_finite_non_negative(
            charge_input.transportation_charge
            if charge_input.transportation_charge is not None
            else ZERO,
            label="Transportation charge",
        )
        if any_transport_included and transport > ZERO:
            warnings.append(
                "One or more custom items already include transportation in their rate; "
                "verify separate quotation transportation charge to avoid double counting."
            )

        installation = _validate_finite_non_negative(
            charge_input.installation_charge
            if charge_input.installation_charge is not None
            else ZERO,
            label="Installation charge",
        )
        if (
            cfg.installation_mode == "PERCENTAGE_OF_SUBTOTAL"
            and cfg.installation_rate_percent is not None
            and charge_input.installation_charge is None
        ):
            installation = _round_decimal(
                (subtotal * cfg.installation_rate_percent) / HUNDRED, cfg
            )
        if any_install_included and installation > ZERO:
            warnings.append(
                "One or more custom items already include installation in their rate; "
                "verify separate quotation installation charge to avoid double counting."
            )

        other_total = ZERO
        for name, amount, _is_taxable in charge_input.other_charges:
            other_total += _validate_finite_non_negative(amount, label=f"Charge '{name}'")
        other_total = _round_decimal(other_total, cfg)

        charges_total = _round_decimal(packing + transport + installation + other_total, cfg)
        taxable_amount = _round_decimal(discounted_subtotal + charges_total, cfg)

        # Stage 4: Tax
        if cfg.gst_mode == "NOT_CONFIGURED":
            total_tax = ZERO
            grand_total: Optional[Decimal] = None
        else:
            # If discount applied on subtotal, adjust item tax proportionally when exclusive
            if discount_amount > ZERO and subtotal > ZERO and cfg.gst_mode == "EXCLUSIVE":
                ratio = discounted_subtotal / subtotal
                items_tax_total = _round_decimal(items_tax_total * ratio, cfg)

            charges_tax = ZERO
            if cfg.charges_taxable and cfg.charge_taxability_state != "NOT_CONFIGURED":
                charges_tax = _round_decimal((charges_total * cfg.charges_gst_rate) / HUNDRED, cfg)

            total_tax = _round_decimal(items_tax_total + charges_tax, cfg)
            grand_total = _round_decimal(taxable_amount + total_tax, cfg)

        financial_verified, unresolved_rules = QuotationCalculationService.collect_unresolved_rules(
            cfg,
            has_discount=(discount_amount > ZERO),
            has_packing=(packing > ZERO),
            has_transport=(transport > ZERO),
            has_installation=(installation > ZERO),
            has_any_charges=(charges_total > ZERO),
        )

        return QuotationCalculationResult(
            calculation_version=cfg.config_version,
            calculated_at=datetime.now(timezone.utc),
            items=calculated_items,
            subtotal=subtotal,
            discount_type=cfg.discount_mode,
            discount_value=cfg.discount_value,
            discount_amount=discount_amount,
            packing_charge=_round_decimal(packing, cfg),
            transportation_charge=_round_decimal(transport, cfg),
            installation_charge=_round_decimal(installation, cfg),
            other_charges_total=other_total,
            charges_total=charges_total,
            taxable_amount=taxable_amount,
            total_tax=total_tax,
            grand_total=grand_total,
            financial_verified=financial_verified,
            unresolved_rules=unresolved_rules,
            warnings=warnings,
            applied_config=cfg,
        )

    @staticmethod
    def calculate_from_revision(
        revision: QuotationRevision,
        config: Optional[CalculationRuleConfig] = None,
    ) -> QuotationCalculationResult:
        """Build CalculationInput from a QuotationRevision ORM object and calculate."""
        item_inputs: list[CalculationItemInput] = []
        for item in revision.items:
            cp = item.custom_pricing_detail
            item_inputs.append(
                CalculationItemInput(
                    serial_number=item.serial_number,
                    product_name=item.product_name_snapshot,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    gst_rate=item.gst_rate,
                    transportation_included=cp.transportation_included if cp else None,
                    installation_included=cp.installation_included if cp else None,
                )
            )

        charge_input = CalculationChargeInput(
            packing_charge=revision.packing_charge,
            transportation_charge=revision.transportation_charge,
            installation_charge=revision.installation_charge,
        )
        return QuotationCalculationService.calculate(
            item_inputs, charges=charge_input, config=config
        )

    @staticmethod
    def apply_to_revision(
        revision: QuotationRevision,
        result: QuotationCalculationResult,
    ) -> None:
        """Persist calculated Decimal totals and immutable calculation snapshot onto revision."""
        item_by_sr = {res.serial_number: res for res in result.items}
        for item in revision.items:
            calc_item = item_by_sr.get(item.serial_number)
            if calc_item is not None:
                item.line_amount = calc_item.base_amount

        revision.subtotal = result.subtotal
        revision.discount_type = result.discount_type
        revision.discount_value = result.discount_value
        revision.discount_amount = result.discount_amount
        revision.packing_charge = result.packing_charge
        revision.transportation_charge = result.transportation_charge
        revision.installation_charge = result.installation_charge
        revision.taxable_amount = result.taxable_amount
        revision.total_tax = result.total_tax
        revision.grand_total = result.grand_total if result.grand_total is not None else ZERO
        revision.financial_verified = result.financial_verified
        revision.calculation_snapshot_json = result.model_dump_json()

    @staticmethod
    def parse_snapshot(revision: QuotationRevision) -> Optional[QuotationCalculationResult]:
        """Parse stored calculation snapshot from revision if present."""
        if not revision.calculation_snapshot_json:
            return None
        try:
            data = json.loads(revision.calculation_snapshot_json)
            return QuotationCalculationResult.model_validate(data)
        except Exception:
            return None
