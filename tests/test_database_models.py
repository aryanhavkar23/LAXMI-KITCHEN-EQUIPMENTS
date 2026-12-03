"""Model creation tests for all seven database entities."""

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import (
    CustomPricingDetail,
    Customer,
    Product,
    Quotation,
    QuotationCharge,
    QuotationItem,
    QuotationRevision,
)


def test_create_all_seven_models(db_session: Session) -> None:
    """Verify all seven entities can be persisted and retrieved with Decimal precision."""
    customer = Customer(
        customer_name="Sample Annapurna Canteen",
        contact_person="Ramesh Kulkarni",
        phone="9876543210",
        email="sample@example.com",
        city="Pune",
        state="Maharashtra",
        is_active=True,
    )
    db_session.add(customer)
    db_session.flush()

    product = Product(
        product_code="LKE-TEST-001",
        product_name="4 Seater Steel",
        category="Dining Tables & Chairs",
        product_type="STANDARD_MANUFACTURED",
        material="Steel",
        default_unit="Nos",
        sample_unit_price=Decimal("12500.00"),
        is_sample_price=True,
    )
    db_session.add(product)
    db_session.flush()

    quotation = Quotation(
        quotation_number="QT-2026-001",
        customer_id=customer.id,
        current_revision_number=1,
        status="DRAFT",
    )
    db_session.add(quotation)
    db_session.flush()

    revision = QuotationRevision(
        quotation_id=quotation.id,
        revision_number=1,
        quotation_date=date(2026, 12, 2),
        subtotal=Decimal("25000.00"),
        grand_total=Decimal("25000.00"),
        company_name_snapshot="Laxmi Kitchen Equipments",
        customer_name_snapshot=customer.customer_name,
        is_latest=True,
    )
    db_session.add(revision)
    db_session.flush()

    item = QuotationItem(
        revision_id=revision.id,
        product_id=product.id,
        serial_number=1,
        product_name_snapshot=product.product_name,
        quantity=Decimal("2.00"),
        unit="Nos",
        unit_price=Decimal("12500.00"),
        line_amount=Decimal("25000.00"),
        is_custom_product=True,
    )
    db_session.add(item)
    db_session.flush()

    charge = QuotationCharge(
        revision_id=revision.id,
        charge_name="PACKING",
        description="Sample wooden crate packing",
        amount=Decimal("750.00"),
        is_taxable=True,
    )
    db_session.add(charge)

    custom_pricing = CustomPricingDetail(
        quotation_item_id=item.id,
        material_cost=Decimal("8000.00"),
        product_dimensions="1200 x 600 x 750 mm (Sample)",
        sheet_thickness="1.2 mm (Sample)",
        labour_fabrication_cost=Decimal("2000.00"),
        previous_similar_product_reference="QT-2025-099 (Sample)",
        accessories_components_cost=Decimal("500.00"),
        transportation_cost=Decimal("400.00"),
        welding_finishing_cost=Decimal("600.00"),
        installation_cost=Decimal("300.00"),
        profit_margin=Decimal("15.00"),
        stainless_steel_grade="SS 304 (Sample)",
        manual_final_price=Decimal("12500.00"),
        estimator_name="Sample Estimator",
        approval_status="PENDING",
    )
    db_session.add(custom_pricing)
    db_session.commit()

    assert customer.id is not None
    assert product.sample_unit_price == Decimal("12500.00")
    assert quotation.status == "DRAFT"
    assert revision.grand_total == Decimal("25000.00")
    assert item.line_amount == Decimal("25000.00")
    assert charge.amount == Decimal("750.00")
    assert custom_pricing.manual_final_price == Decimal("12500.00")
