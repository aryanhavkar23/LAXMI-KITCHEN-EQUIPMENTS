"""Business logic service for Customer management."""

import math
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.repositories.customer_repository import CustomerRepository
from app.schemas.customer import CustomerFormSchema

ALLOWED_PAGE_SIZES = (10, 25, 50)
ALLOWED_STATUS_FILTERS = ("active", "inactive", "all")


class CustomerService:
    """Coordinates customer validation, duplicate warnings, and persistence."""

    @staticmethod
    def list_customers(
        db: Session,
        *,
        status: str = "active",
        search: str = "",
        page: int = 1,
        page_size: int = 10,
    ) -> dict[str, Any]:
        normalized_status = status if status in ALLOWED_STATUS_FILTERS else "active"
        normalized_size = page_size if page_size in ALLOWED_PAGE_SIZES else 10
        normalized_page = max(1, page)

        items, total = CustomerRepository.list_customers(
            db,
            status=normalized_status,
            search=search,
            page=normalized_page,
            page_size=normalized_size,
        )
        total_pages = max(1, math.ceil(total / normalized_size)) if total > 0 else 1
        if normalized_page > total_pages:
            normalized_page = total_pages
            items, total = CustomerRepository.list_customers(
                db,
                status=normalized_status,
                search=search,
                page=normalized_page,
                page_size=normalized_size,
            )

        return {
            "items": items,
            "total": total,
            "page": normalized_page,
            "page_size": normalized_size,
            "total_pages": total_pages,
            "status": normalized_status,
            "search": search.strip(),
        }

    @staticmethod
    def get_customer(db: Session, customer_id: int) -> Optional[Customer]:
        return CustomerRepository.get_by_id(db, customer_id)

    @staticmethod
    def get_duplicate_warnings(
        db: Session,
        data: CustomerFormSchema,
        *,
        exclude_id: Optional[int] = None,
    ) -> list[str]:
        matches = CustomerRepository.find_potential_duplicates(
            db,
            customer_name=data.customer_name,
            phone=data.phone,
            gstin=data.gstin,
            exclude_id=exclude_id,
        )
        return [
            f"Potential duplicate with '{m['customer_name']}' (ID #{m['id']}): {m['reasons']}."
            for m in matches
        ]

    @staticmethod
    def create_customer(
        db: Session,
        data: CustomerFormSchema,
        *,
        confirm_duplicate: bool = False,
    ) -> tuple[Optional[Customer], list[str]]:
        warnings = CustomerService.get_duplicate_warnings(db, data)
        if warnings and not confirm_duplicate:
            return None, warnings
        customer = CustomerRepository.create(db, data)
        return customer, []

    @staticmethod
    def update_customer(
        db: Session,
        customer: Customer,
        data: CustomerFormSchema,
        *,
        confirm_duplicate: bool = False,
    ) -> tuple[Optional[Customer], list[str]]:
        warnings = CustomerService.get_duplicate_warnings(
            db, data, exclude_id=customer.id
        )
        if warnings and not confirm_duplicate:
            return None, warnings
        updated = CustomerRepository.update(db, customer, data)
        return updated, []

    @staticmethod
    def deactivate_customer(db: Session, customer: Customer) -> Customer:
        return CustomerRepository.set_active_status(db, customer, False)

    @staticmethod
    def activate_customer(db: Session, customer: Customer) -> Customer:
        return CustomerRepository.set_active_status(db, customer, True)
