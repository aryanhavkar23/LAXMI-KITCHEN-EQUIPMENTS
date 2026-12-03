"""ORM relationship navigation tests."""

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


def test_orm_relationships_navigate_correctly(db_session: Session) -> None:
    """Verify all one-to-many and one-to-one ORM relationships."""
    customer = Customer(customer_name="Sample Hotel Sahyadri")
    product = Product(
        product_code="LKE-REL-001",
        product_name="Chair",
        category="Dining Tables & Chairs",
        product_type="STANDARD_MANUFACTURED",
        default_unit="Nos",
    )
    db_session.add_all([customer, product])
    db_session.flush()

    quotation = Quotation(
        quotation_number="QT-2026-REL-1",
        customer_id=customer.id,
        current_revision_number=2,
        status="DRAFT",
    )
    db_session.add(quotation)
    db_session.flush()

    rev1 = QuotationRevision(
        quotation_id=quotation.id,
        revision_number=1,
        quotation_date=date(2026, 12, 1),
        customer_name_snapshot=customer.customer_name,
        is_latest=False,
    )
    rev2 = QuotationRevision(
        quotation_id=quotation.id,
        revision_number=2,
        quotation_date=date(2026, 12, 2),
        customer_name_snapshot=customer.customer_name,
        is_latest=True,
    )
    db_session.add_all([rev1, rev2])
    db_session.flush()

    item_catalog = QuotationItem(
        revision_id=rev2.id,
        product_id=product.id,
        serial_number=1,
        product_name_snapshot="Chair",
        quantity=Decimal("10.00"),
        unit="Nos",
        unit_price=Decimal("1800.00"),
        line_amount=Decimal("18000.00"),
    )
    item_custom = QuotationItem(
        revision_id=rev2.id,
        product_id=None,  # Fully custom product without catalogue reference
        serial_number=2,
        product_name_snapshot="Custom Fabrication Counter",
        quantity=Decimal("1.00"),
        unit="Nos",
        unit_price=Decimal("15000.00"),
        line_amount=Decimal("15000.00"),
        is_custom_product=True,
    )
    db_session.add_all([item_catalog, item_custom])
    db_session.flush()

    charge = QuotationCharge(
        revision_id=rev2.id,
        charge_name="TRANSPORTATION",
        amount=Decimal("1200.00"),
        is_taxable=False,
    )
    custom_detail = CustomPricingDetail(
        quotation_item_id=item_custom.id,
        manual_final_price=Decimal("15000.00"),
    )
    db_session.add_all([charge, custom_detail])
    db_session.commit()

    db_session.refresh(customer)
    db_session.refresh(quotation)
    db_session.refresh(rev2)
    db_session.refresh(product)
    db_session.refresh(item_custom)

    assert len(customer.quotations) == 1
    assert [r.revision_number for r in quotation.revisions] == [1, 2]
    assert len(rev2.items) == 2
    assert len(rev2.charges) == 1
    assert len(product.quotation_items) == 1
    assert item_custom.product is None
    assert item_custom.custom_pricing_detail is not None
    assert item_custom.custom_pricing_detail.manual_final_price == Decimal("15000.00")
