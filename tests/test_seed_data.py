"""Idempotent sample product seed tests."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.product import Product
from app.services.seed_data import OFFICIAL_SOURCE_NOTE, SAMPLE_PRODUCTS, seed_sample_products

EXPECTED_WEBSITE_PRODUCT_NAMES = {
    "Eight Seater Dining Table",
    "2 Seater",
    "4 Seater Steel",
    "4 Seater Table",
    "Bed Side Locker",
    "Chair",
    "Dining Table With Bench",
    "MS Stand",
    "Round Chair Metal",
    "Table",
    "Bench",
    "Round Dining Table",
}


def test_seed_inserts_all_12_official_products(db_session: Session) -> None:
    result = seed_sample_products(db_session)

    assert result["inserted"] == 12
    assert result["skipped"] == 0
    assert result["total"] == len(SAMPLE_PRODUCTS) == 12

    products = db_session.scalars(select(Product)).all()
    assert len(products) == 12
    assert {p.product_name for p in products} == EXPECTED_WEBSITE_PRODUCT_NAMES
    assert all(p.is_sample_price is True for p in products)
    assert all(p.source_reference == OFFICIAL_SOURCE_NOTE for p in products)


def test_seed_is_idempotent_and_preserves_modifications(db_session: Session) -> None:
    first_run = seed_sample_products(db_session)
    assert first_run["inserted"] == 12

    # Simulate a user editing an existing seeded product
    chair = db_session.scalar(select(Product).where(Product.product_name == "Chair"))
    assert chair is not None
    chair.sample_unit_price = Decimal("2250.00")
    chair.description = "User-edited sample description"
    db_session.commit()

    second_run = seed_sample_products(db_session)
    assert second_run["inserted"] == 0
    assert second_run["skipped"] == 12

    db_session.refresh(chair)
    assert chair.sample_unit_price == Decimal("2250.00")
    assert chair.description == "User-edited sample description"
    assert len(db_session.scalars(select(Product)).all()) == 12
