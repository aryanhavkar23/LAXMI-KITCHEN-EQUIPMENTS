"""Database constraint and delete-restriction tests."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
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


def _create_base_revision(db_session: Session) -> tuple[Customer, Product, Quotation, QuotationRevision]:
    customer = Customer(customer_name="Sample Customer")
    product = Product(
        product_code="LKE-CON-001",
        product_name="Bench",
        category="Dining Tables & Chairs",
        product_type="STANDARD_MANUFACTURED",
        default_unit="Nos",
    )
    db_session.add_all([customer, product])
    db_session.flush()

    quotation = Quotation(
        quotation_number="QT-2026-CON-1",
        customer_id=customer.id,
    )
    db_session.add(quotation)
    db_session.flush()

    revision = QuotationRevision(
        quotation_id=quotation.id,
        revision_number=1,
        quotation_date=date(2026, 12, 2),
        customer_name_snapshot=customer.customer_name,
    )
    db_session.add(revision)
    db_session.commit()
    return customer, product, quotation, revision


def test_duplicate_product_code_rejected(db_session: Session) -> None:
    db_session.add(
        Product(
            product_code="DUP-001",
            product_name="Chair",
            category="Dining",
            product_type="STANDARD_MANUFACTURED",
        )
    )
    db_session.commit()

    db_session.add(
        Product(
            product_code="DUP-001",
            product_name="Bench",
            category="Dining",
            product_type="STANDARD_MANUFACTURED",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_quotation_number_rejected(db_session: Session) -> None:
    customer = Customer(customer_name="Sample Canteen")
    db_session.add(customer)
    db_session.flush()

    db_session.add(Quotation(quotation_number="QT-DUP-1", customer_id=customer.id))
    db_session.commit()

    db_session.add(Quotation(quotation_number="QT-DUP-1", customer_id=customer.id))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_revision_number_within_quotation_rejected(db_session: Session) -> None:
    customer, _, quotation, _ = _create_base_revision(db_session)
    db_session.add(
        QuotationRevision(
            quotation_id=quotation.id,
            revision_number=1,
            quotation_date=date(2026, 12, 2),
            customer_name_snapshot=customer.customer_name,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_invalid_foreign_key_rejected(db_session: Session) -> None:
    db_session.add(Quotation(quotation_number="QT-BAD-FK", customer_id=99999))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_negative_monetary_values_rejected(db_session: Session) -> None:
    _, product, _, revision = _create_base_revision(db_session)

    # Negative product sample price
    db_session.add(
        Product(
            product_code="NEG-PROD",
            product_name="Table",
            category="Dining",
            product_type="STANDARD_MANUFACTURED",
            sample_unit_price=Decimal("-10.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Negative unit price on quotation item
    db_session.add(
        QuotationItem(
            revision_id=revision.id,
            product_id=product.id,
            serial_number=1,
            product_name_snapshot="Bench",
            quantity=Decimal("1.00"),
            unit="Nos",
            unit_price=Decimal("-5.00"),
            line_amount=Decimal("0.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Negative charge amount
    db_session.add(
        QuotationCharge(
            revision_id=revision.id,
            charge_name="PACKING",
            amount=Decimal("-1.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Negative custom manual_final_price
    valid_item = QuotationItem(
        revision_id=revision.id,
        product_id=product.id,
        serial_number=1,
        product_name_snapshot="Bench",
        quantity=Decimal("1.00"),
        unit="Nos",
        unit_price=Decimal("100.00"),
        line_amount=Decimal("100.00"),
    )
    db_session.add(valid_item)
    db_session.flush()
    db_session.add(
        CustomPricingDetail(
            quotation_item_id=valid_item.id,
            manual_final_price=Decimal("-100.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_invalid_quantity_and_serial_number_rejected(db_session: Session) -> None:
    _, product, _, revision = _create_base_revision(db_session)

    # Zero quantity
    db_session.add(
        QuotationItem(
            revision_id=revision.id,
            product_id=product.id,
            serial_number=1,
            product_name_snapshot="Bench",
            quantity=Decimal("0.00"),
            unit="Nos",
            unit_price=Decimal("100.00"),
            line_amount=Decimal("0.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Zero serial number
    db_session.add(
        QuotationItem(
            revision_id=revision.id,
            product_id=product.id,
            serial_number=0,
            product_name_snapshot="Bench",
            quantity=Decimal("1.00"),
            unit="Nos",
            unit_price=Decimal("100.00"),
            line_amount=Decimal("100.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_empty_customer_name_rejected(db_session: Session) -> None:
    db_session.add(Customer(customer_name="   "))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_delete_customer_with_quotation_restricted(db_session: Session) -> None:
    customer, _, _, _ = _create_base_revision(db_session)
    db_session.delete(customer)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
