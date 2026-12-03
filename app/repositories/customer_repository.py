"""Database operations for Customer records."""

from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.schemas.customer import CustomerFormSchema


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcard characters for safe parameterized matching."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class CustomerRepository:
    """Encapsulates all SQLAlchemy queries for Customer."""

    @staticmethod
    def get_by_id(db: Session, customer_id: int) -> Optional[Customer]:
        return db.get(Customer, customer_id)

    @staticmethod
    def list_customers(
        db: Session,
        *,
        status: str = "active",
        search: str = "",
        page: int = 1,
        page_size: int = 10,
    ) -> tuple[list[Customer], int]:
        stmt = select(Customer)

        if status == "active":
            stmt = stmt.where(Customer.is_active.is_(True))
        elif status == "inactive":
            stmt = stmt.where(Customer.is_active.is_(False))

        trimmed_search = search.strip()
        if trimmed_search:
            pattern = f"%{_escape_like(trimmed_search)}%"
            stmt = stmt.where(
                or_(
                    Customer.customer_name.ilike(pattern, escape="\\"),
                    Customer.contact_person.ilike(pattern, escape="\\"),
                    Customer.phone.ilike(pattern, escape="\\"),
                    Customer.email.ilike(pattern, escape="\\"),
                    Customer.gstin.ilike(pattern, escape="\\"),
                )
            )

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int(db.scalar(count_stmt) or 0)

        offset = (page - 1) * page_size
        items_stmt = (
            stmt.order_by(Customer.customer_name.asc(), Customer.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

    @staticmethod
    def find_potential_duplicates(
        db: Session,
        *,
        customer_name: str,
        phone: Optional[str],
        gstin: Optional[str],
        exclude_id: Optional[int] = None,
    ) -> list[dict[str, object]]:
        """Find existing customers matching GSTIN, phone, or similar name."""
        conditions = []
        if gstin:
            conditions.append(func.upper(Customer.gstin) == gstin.upper())
        if phone:
            conditions.append(Customer.phone == phone)
        if customer_name:
            name_pattern = f"%{_escape_like(customer_name.strip())}%"
            conditions.append(Customer.customer_name.ilike(name_pattern, escape="\\"))

        if not conditions:
            return []

        stmt = select(Customer).where(or_(*conditions))
        if exclude_id is not None:
            stmt = stmt.where(Customer.id != exclude_id)

        matches = list(db.scalars(stmt.limit(10)).all())
        results: list[dict[str, object]] = []
        for match in matches:
            reasons: list[str] = []
            if gstin and match.gstin and match.gstin.upper() == gstin.upper():
                reasons.append(f"matching GSTIN ({match.gstin})")
            if phone and match.phone and match.phone == phone:
                reasons.append(f"matching phone ({match.phone})")
            if customer_name and customer_name.strip().lower() in match.customer_name.lower():
                reasons.append("similar customer name")
            if reasons:
                results.append(
                    {
                        "id": match.id,
                        "customer_name": match.customer_name,
                        "reasons": ", ".join(reasons),
                    }
                )
        return results

    @staticmethod
    def create(db: Session, data: CustomerFormSchema) -> Customer:
        customer = Customer(**data.model_dump(), is_active=True)
        db.add(customer)
        db.commit()
        db.refresh(customer)
        return customer

    @staticmethod
    def update(db: Session, customer: Customer, data: CustomerFormSchema) -> Customer:
        for field_name, value in data.model_dump().items():
            setattr(customer, field_name, value)
        db.commit()
        db.refresh(customer)
        return customer

    @staticmethod
    def set_active_status(db: Session, customer: Customer, is_active: bool) -> Customer:
        customer.is_active = is_active
        db.commit()
        db.refresh(customer)
        return customer
