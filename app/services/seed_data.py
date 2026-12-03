"""Idempotent sample product catalogue seeder for Laxmi Kitchen Equipments prototype.

NOTE: All prices and unverified specifications in this seed dataset are
fictional prototype sample data. Product names are taken from:
https://www.laxmigroupindia.in/dining.php
"""

from decimal import Decimal
from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.product import Product

OFFICIAL_SOURCE_NOTE = (
    "PROTOTYPE SAMPLE DATA | Official name reference: "
    "https://www.laxmigroupindia.in/dining.php"
)


class SampleProductSpec(TypedDict):
    product_code: str
    product_name: str
    category: str
    product_type: str
    material: str | None
    default_unit: str
    sample_unit_price: Decimal | None
    description: str


# Only the 12 product names listed on https://www.laxmigroupindia.in/dining.php
SAMPLE_PRODUCTS: list[SampleProductSpec] = [
    {
        "product_code": "LKE-DIN-001",
        "product_name": "Eight Seater Dining Table",
        "category": "Dining Tables & Chairs",
        "product_type": "CONFIGURABLE_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("18500.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-002",
        "product_name": "2 Seater",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("7500.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-003",
        "product_name": "4 Seater Steel",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": "Steel",
        "default_unit": "Nos",
        "sample_unit_price": Decimal("12500.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-004",
        "product_name": "4 Seater Table",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("11000.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-005",
        "product_name": "Bed Side Locker",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("4500.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-006",
        "product_name": "Chair",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("1800.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-007",
        "product_name": "Dining Table With Bench",
        "category": "Dining Tables & Chairs",
        "product_type": "CONFIGURABLE_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("14500.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-008",
        "product_name": "MS Stand",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": "Mild Steel",
        "default_unit": "Nos",
        "sample_unit_price": Decimal("3200.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-009",
        "product_name": "Round Chair Metal",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": "Metal",
        "default_unit": "Nos",
        "sample_unit_price": Decimal("1650.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-010",
        "product_name": "Table",
        "category": "Dining Tables & Chairs",
        "product_type": "CUSTOM_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": None,
        "description": "Sample prototype entry. Custom-priced or configurable; no default price.",
    },
    {
        "product_code": "LKE-DIN-011",
        "product_name": "Bench",
        "category": "Dining Tables & Chairs",
        "product_type": "STANDARD_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("4200.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
    {
        "product_code": "LKE-DIN-012",
        "product_name": "Round Dining Table",
        "category": "Dining Tables & Chairs",
        "product_type": "CONFIGURABLE_MANUFACTURED",
        "material": None,
        "default_unit": "Nos",
        "sample_unit_price": Decimal("13500.00"),
        "description": "Sample prototype entry. Specifications not confirmed by company.",
    },
]


def seed_sample_products(db: Session) -> dict[str, int]:
    """Insert missing sample products without overwriting existing records.

    Returns counts of inserted, skipped, and total catalogue entries processed.
    """
    existing_codes = set(db.scalars(select(Product.product_code)).all())
    existing_names = set(db.scalars(select(Product.product_name)).all())

    inserted = 0
    skipped = 0

    for item in SAMPLE_PRODUCTS:
        if item["product_code"] in existing_codes or item["product_name"] in existing_names:
            skipped += 1
            continue

        product = Product(
            product_code=item["product_code"],
            product_name=item["product_name"],
            category=item["category"],
            description=item["description"],
            product_type=item["product_type"],
            material=item["material"],
            stainless_steel_grade=None,
            dimensions=None,
            sheet_thickness=None,
            default_unit=item["default_unit"],
            sample_unit_price=item["sample_unit_price"],
            is_sample_price=True,
            warranty_description=None,
            source_reference=OFFICIAL_SOURCE_NOTE,
            is_active=True,
        )
        db.add(product)
        existing_codes.add(item["product_code"])
        existing_names.add(item["product_name"])
        inserted += 1

    if inserted > 0:
        db.commit()

    return {
        "inserted": inserted,
        "skipped": skipped,
        "total": len(SAMPLE_PRODUCTS),
    }


def main() -> None:
    """CLI entry point for seeding sample products."""
    db = SessionLocal()
    try:
        result = seed_sample_products(db)
        print(
            f"Sample product seed complete: "
            f"inserted={result['inserted']}, "
            f"skipped={result['skipped']}, "
            f"total_defined={result['total']}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
