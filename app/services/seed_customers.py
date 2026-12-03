"""Idempotent fictional sample customer seeder for UI and workflow testing.

NOTE: All organizations, contact names, phone numbers, and emails in this file
are 100% fictional prototype data.
"""

from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.customer import Customer


class SampleCustomerSpec(TypedDict):
    customer_name: str
    contact_person: str
    phone: str
    email: str
    address: str
    city: str
    state: str
    pincode: str
    gstin: str | None
    customer_type: str
    notes: str


SAMPLE_CUSTOMERS: list[SampleCustomerSpec] = [
    {
        "customer_name": "Sunrise Restaurant",
        "contact_person": "Aarav Deshmukh (Sample)",
        "phone": "9000000001",
        "email": "sunrise.sample@example.invalid",
        "address": "Plot 12, Sample Commercial Road, Shivajinagar",
        "city": "Pune",
        "state": "Maharashtra",
        "pincode": "411005",
        "gstin": None,
        "customer_type": "RESTAURANT",
        "notes": "FICTIONAL PROTOTYPE CUSTOMER — For UI testing only.",
    },
    {
        "customer_name": "Green Leaf Hotel",
        "contact_person": "Meera Nair (Sample)",
        "phone": "9000000002",
        "email": "greenleaf.sample@example.invalid",
        "address": "Suite 4, Sample Link Avenue, Andheri East",
        "city": "Mumbai",
        "state": "Maharashtra",
        "pincode": "400069",
        "gstin": None,
        "customer_type": "HOTEL",
        "notes": "FICTIONAL PROTOTYPE CUSTOMER — For UI testing only.",
    },
    {
        "customer_name": "CityCare Hospital",
        "contact_person": "Dr. Vikram Joshi (Sample)",
        "phone": "9000000003",
        "email": "citycare.sample@example.invalid",
        "address": "Sector 7, Sample Medical Campus",
        "city": "Nashik",
        "state": "Maharashtra",
        "pincode": "422001",
        "gstin": None,
        "customer_type": "HOSPITAL",
        "notes": "FICTIONAL PROTOTYPE CUSTOMER — For UI testing only.",
    },
    {
        "customer_name": "Royal Bakery",
        "contact_person": "Sana Shaikh (Sample)",
        "phone": "9000000004",
        "email": "royalbakery.sample@example.invalid",
        "address": "Shop 8, Sample Market Lane, Camp",
        "city": "Pune",
        "state": "Maharashtra",
        "pincode": "411001",
        "gstin": None,
        "customer_type": "BAKERY",
        "notes": "FICTIONAL PROTOTYPE CUSTOMER — For UI testing only.",
    },
    {
        "customer_name": "Food Junction Canteen",
        "contact_person": "Rohan Patil (Sample)",
        "phone": "9000000005",
        "email": "foodjunction.sample@example.invalid",
        "address": "MIDC Block B, Sample Industrial Estate",
        "city": "Pimpri-Chinchwad",
        "state": "Maharashtra",
        "pincode": "411018",
        "gstin": None,
        "customer_type": "CANTEEN",
        "notes": "FICTIONAL PROTOTYPE CUSTOMER — For UI testing only.",
    },
]


def seed_sample_customers(db: Session) -> dict[str, int]:
    """Insert missing fictional sample customers without overwriting existing ones."""
    existing_names = {
        name.strip().lower() for name in db.scalars(select(Customer.customer_name)).all()
    }

    inserted = 0
    skipped = 0

    for item in SAMPLE_CUSTOMERS:
        normalized_name = item["customer_name"].strip().lower()
        if normalized_name in existing_names:
            skipped += 1
            continue

        db.add(Customer(**item, is_active=True))
        existing_names.add(normalized_name)
        inserted += 1

    if inserted > 0:
        db.commit()

    return {
        "inserted": inserted,
        "skipped": skipped,
        "total": len(SAMPLE_CUSTOMERS),
    }


def main() -> None:
    """CLI entry point for seeding fictional sample customers."""
    db = SessionLocal()
    try:
        result = seed_sample_customers(db)
        print(
            f"Sample customer seed complete: "
            f"inserted={result['inserted']}, "
            f"skipped={result['skipped']}, "
            f"total_defined={result['total']}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
