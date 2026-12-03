"""Comprehensive tests for Centralized Quotation Calculation Engine (Phase 7)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base
from app.models import Customer, CustomPricingDetail, QuotationItem
from app.schemas.calculation import (
    CalculationChargeInput,
    CalculationItemInput,
    CalculationRuleConfig,
)
from app.schemas.custom_pricing import ApprovalDecisionSchema, CustomPricingFormSchema
from app.schemas.quotation import QuotationFormSchema, QuotationItemInputSchema
from app.services.custom_pricing_service import CustomPricingService
from app.services.quotation_calculation_service import QuotationCalculationService
from app.services.quotation_service import QuotationService


def _verified_config(**overrides: object) -> CalculationRuleConfig:
    defaults: dict[str, object] = {
        "config_version": "verified-test-v1",
        "gst_mode": "EXCLUSIVE",
        "gst_state": "VERIFIED",
        "packing_mode": "MANUAL_ONLY",
        "packing_state": "VERIFIED",
        "transportation_mode": "MANUAL_ONLY",
        "transportation_state": "VERIFIED",
        "installation_mode": "MANUAL_ONLY",
        "installation_state": "VERIFIED",
        "charge_taxability_state": "VERIFIED",
        "charges_taxable": False,
        "discount_mode": "NONE",
        "discount_state": "VERIFIED",
        "rounding_mode": "ROUND_HALF_UP",
        "rounding_state": "VERIFIED",
    }
    defaults.update(overrides)
    return CalculationRuleConfig(**defaults)  # type: ignore[arg-type]


# --- A. Basic Arithmetic & Input Validation ---


def test_basic_decimal_arithmetic_and_precision() -> None:
    items = [
        CalculationItemInput(
            serial_number=1,
            product_name="Item A",
            quantity=Decimal("3"),
            unit_price=Decimal("0.10"),
            gst_rate=Decimal("18.00"),
        ),
        CalculationItemInput(
            serial_number=2,
            product_name="Item B",
            quantity=Decimal("1"),
            unit_price=Decimal("0.20"),
            gst_rate=Decimal("18.00"),
        ),
    ]
    res = QuotationCalculationService.calculate(items)
    assert res.subtotal == Decimal("0.50")  # Exact Decimal, no float 0.5000000000000001
    assert res.financial_verified is False
    assert len(res.unresolved_rules) > 0


@pytest.mark.parametrize(
    "qty,rate",
    [
        (Decimal("0"), Decimal("100")),
        (Decimal("-1"), Decimal("100")),
        (Decimal("1"), Decimal("-10")),
        (Decimal("NaN"), Decimal("100")),
        (Decimal("Infinity"), Decimal("100")),
    ],
)
def test_invalid_quantity_and_rate_rejected(qty: Decimal, rate: Decimal) -> None:
    with pytest.raises(ValueError):
        items = [
            CalculationItemInput(
                serial_number=1,
                product_name="Invalid Item",
                quantity=qty,
                unit_price=rate,
            )
        ]
        QuotationCalculationService.calculate(items)


# --- B. GST Modes ---


def test_gst_exclusive_inclusive_mixed_and_unconfigured() -> None:
    items = [
        CalculationItemInput(
            serial_number=1,
            product_name="Item 18%",
            quantity=Decimal("1"),
            unit_price=Decimal("1000.00"),
            gst_rate=Decimal("18.00"),
        ),
        CalculationItemInput(
            serial_number=2,
            product_name="Item 12%",
            quantity=Decimal("1"),
            unit_price=Decimal("1000.00"),
            gst_rate=Decimal("12.00"),
        ),
    ]
    excl = QuotationCalculationService.calculate(
        items, config=_verified_config(gst_mode="EXCLUSIVE")
    )
    assert excl.subtotal == Decimal("2000.00")
    assert excl.total_tax == Decimal("300.00")
    assert excl.grand_total == Decimal("2300.00")
    assert excl.financial_verified is True

    incl = QuotationCalculationService.calculate(
        [
            CalculationItemInput(
                serial_number=1,
                product_name="Inclusive Item",
                quantity=Decimal("1"),
                unit_price=Decimal("1180.00"),
                gst_rate=Decimal("18.00"),
            )
        ],
        config=_verified_config(gst_mode="INCLUSIVE"),
    )
    assert incl.subtotal == Decimal("1000.00")
    assert incl.total_tax == Decimal("180.00")
    assert incl.grand_total == Decimal("1180.00")

    unconf = QuotationCalculationService.calculate(
        items, config=_verified_config(gst_mode="NOT_CONFIGURED")
    )
    assert unconf.grand_total is None
    assert unconf.financial_verified is False


# --- C. Additional Charges & Double-Counting Prevention ---


def test_charges_taxability_and_double_counting_warnings() -> None:
    items = [
        CalculationItemInput(
            serial_number=1,
            product_name="Custom Table",
            quantity=Decimal("1"),
            unit_price=Decimal("10000.00"),
            gst_rate=Decimal("18.00"),
            transportation_included=True,
            installation_included=True,
        )
    ]
    charges = CalculationChargeInput(
        packing_charge=Decimal("500.00"),
        transportation_charge=Decimal("1000.00"),
        installation_charge=Decimal("500.00"),
    )
    res = QuotationCalculationService.calculate(
        items,
        charges=charges,
        config=_verified_config(charges_taxable=True, charges_gst_rate=Decimal("18.00")),
    )
    assert res.charges_total == Decimal("2000.00")
    assert res.taxable_amount == Decimal("12000.00")
    # 18% of 10000 (1800) + 18% of 2000 (360) = 2160.00
    assert res.total_tax == Decimal("2160.00")
    assert res.grand_total == Decimal("14160.00")
    assert len(res.warnings) == 2  # Both transport and installation double-count warnings


# --- D. Discounts ---


def test_discount_fixed_percentage_and_validation() -> None:
    items = [
        CalculationItemInput(
            serial_number=1,
            product_name="Table",
            quantity=Decimal("1"),
            unit_price=Decimal("1000.00"),
            gst_rate=Decimal("18.00"),
        )
    ]
    fixed = QuotationCalculationService.calculate(
        items,
        config=_verified_config(discount_mode="FIXED_AMOUNT", discount_value=Decimal("200.00")),
    )
    assert fixed.discount_amount == Decimal("200.00")
    assert fixed.taxable_amount == Decimal("800.00")
    assert fixed.total_tax == Decimal("144.00")
    assert fixed.grand_total == Decimal("944.00")

    pct = QuotationCalculationService.calculate(
        items,
        config=_verified_config(discount_mode="PERCENTAGE", discount_value=Decimal("10.00")),
    )
    assert pct.discount_amount == Decimal("100.00")
    assert pct.taxable_amount == Decimal("900.00")
    assert pct.total_tax == Decimal("162.00")
    assert pct.grand_total == Decimal("1062.00")

    with pytest.raises(ValueError):
        QuotationCalculationService.calculate(
            items,
            config=_verified_config(discount_mode="FIXED_AMOUNT", discount_value=Decimal("1500.00")),
        )


# --- E. Rounding Modes ---


def test_configurable_rounding_modes() -> None:
    items = [
        CalculationItemInput(
            serial_number=1,
            product_name="Boundary Item",
            quantity=Decimal("1"),
            unit_price=Decimal("10.025"),
            gst_rate=Decimal("0.00"),
        )
    ]
    up = QuotationCalculationService.calculate(
        items, config=_verified_config(rounding_mode="ROUND_HALF_UP")
    )
    even = QuotationCalculationService.calculate(
        items, config=_verified_config(rounding_mode="ROUND_HALF_EVEN")
    )
    down = QuotationCalculationService.calculate(
        items, config=_verified_config(rounding_mode="ROUND_DOWN")
    )
    assert up.subtotal == Decimal("10.03")
    assert even.subtotal == Decimal("10.02")
    assert down.subtotal == Decimal("10.02")


# --- F, G, H. Snapshots, Custom Pricing Integration & Transaction Rollback ---


def test_calculation_snapshot_and_custom_pricing_integration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    test_db = tmp_path / "test_calc_int.db"
    engine = create_engine(
        f"sqlite:///{test_db.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    try:
        with TestingSession() as db:
            cust = Customer(customer_name="Calc Integration Hotel")
            db.add(cust)
            db.flush()

            quotation = QuotationService.create_draft(
                db,
                QuotationFormSchema(
                    customer_id=cust.id,
                    quotation_date=date(2026, 12, 2),
                    items=[
                        QuotationItemInputSchema(
                            product_name_snapshot="Custom Table",
                            quantity=Decimal("2"),
                            unit_price=Decimal("1000.00"),
                            is_custom_product=True,
                        )
                    ],
                ),
            )
            rev = quotation.revisions[0]
            assert rev.calculation_snapshot_json is not None
            snap = QuotationCalculationService.parse_snapshot(rev)
            assert snap is not None
            assert snap.subtotal == Decimal("2000.00")
            assert snap.financial_verified is False

            item = rev.items[0]
            CustomPricingService.save_pricing_draft(
                db,
                quotation,
                item,
                CustomPricingFormSchema(
                    manual_final_price=Decimal("1500.00"),
                    estimator_name="Sample Estimator",
                ),
            )
            pricing = CustomPricingService.submit_for_approval(db, quotation, item)
            CustomPricingService.approve_pricing(
                db,
                pricing,
                ApprovalDecisionSchema(
                    reviewer_name="Owner",
                    confirm_approval=True,
                ),
            )

            db.refresh(rev)
            assert rev.subtotal == Decimal("3000.00")
            assert rev.financial_verified is False
            snap2 = QuotationCalculationService.parse_snapshot(rev)
            assert snap2 is not None and snap2.subtotal == Decimal("3000.00")

            # Verify transaction rollback if calculation fails during approval
            item2_id = item.id
            CustomPricingService.save_pricing_draft(
                db,
                quotation,
                item,
                CustomPricingFormSchema(manual_final_price=Decimal("2500.00")),
            )
            pricing2 = CustomPricingService.submit_for_approval(db, quotation, item)

            def _fail_calc(*_args: object, **_kwargs: object) -> None:
                raise RuntimeError("Simulated calculation engine failure")

            monkeypatch.setattr(QuotationCalculationService, "calculate_from_revision", _fail_calc)
            with pytest.raises(RuntimeError):
                try:
                    CustomPricingService.approve_pricing(
                        db,
                        pricing2,
                        ApprovalDecisionSchema(reviewer_name="Owner", confirm_approval=True),
                    )
                except RuntimeError:
                    db.rollback()
                    raise

            db.expire_all()
            item_after = db.get(QuotationItem, item2_id)
            pricing_after = db.get(CustomPricingDetail, pricing2.id)
            assert item_after is not None and item_after.unit_price == Decimal("1500.00")
            assert pricing_after is not None and pricing_after.approval_status == "PENDING_APPROVAL"
    finally:
        engine.dispose()
