"""Business logic service for Product Management."""

import math
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.product import PRODUCT_TYPES, Product
from app.repositories.product_repository import ProductRepository
from app.schemas.product import ProductFormSchema

ALLOWED_PAGE_SIZES = (10, 25, 50)
ALLOWED_STATUS_FILTERS = ("active", "inactive", "all")


class ProductService:
    """Coordinates product validation, duplicate checks, price safeguards, and persistence."""

    @staticmethod
    def list_products(
        db: Session,
        *,
        status: str = "active",
        category: str = "",
        product_type: str = "",
        search: str = "",
        page: int = 1,
        page_size: int = 10,
    ) -> dict[str, Any]:
        normalized_status = status if status in ALLOWED_STATUS_FILTERS else "active"
        normalized_size = page_size if page_size in ALLOWED_PAGE_SIZES else 10
        normalized_page = max(1, page)
        normalized_type = product_type if product_type in PRODUCT_TYPES else ""

        items, total = ProductRepository.list_products(
            db,
            status=normalized_status,
            category=category,
            product_type=normalized_type,
            search=search,
            page=normalized_page,
            page_size=normalized_size,
        )
        total_pages = max(1, math.ceil(total / normalized_size)) if total > 0 else 1
        if normalized_page > total_pages:
            normalized_page = total_pages
            items, total = ProductRepository.list_products(
                db,
                status=normalized_status,
                category=category,
                product_type=normalized_type,
                search=search,
                page=normalized_page,
                page_size=normalized_size,
            )

        categories = ProductRepository.get_distinct_categories(db)
        return {
            "items": items,
            "total": total,
            "page": normalized_page,
            "page_size": normalized_size,
            "total_pages": total_pages,
            "status": normalized_status,
            "category": category.strip(),
            "product_type": normalized_type,
            "search": search.strip(),
            "categories": categories,
        }

    @staticmethod
    def get_product(db: Session, product_id: int) -> Optional[Product]:
        return ProductRepository.get_by_id(db, product_id)

    @staticmethod
    def create_product(
        db: Session,
        data: ProductFormSchema,
        *,
        confirm_duplicate_name: bool = False,
    ) -> tuple[Optional[Product], dict[str, str], list[dict[str, Any]]]:
        """Create a product, blocking duplicate codes and warning on similar names."""
        existing_code = ProductRepository.get_by_code(db, data.product_code)
        if existing_code is not None:
            return (
                None,
                {
                    "product_code": (
                        f"Product code '{existing_code.product_code}' is already used by "
                        f"'{existing_code.product_name}' (ID #{existing_code.id})."
                    )
                },
                [],
            )

        similar_products = ProductRepository.find_similar_names(
            db, product_name=data.product_name
        )
        if similar_products and not confirm_duplicate_name:
            warnings = [
                {
                    "id": p.id,
                    "product_code": p.product_code,
                    "product_name": p.product_name,
                }
                for p in similar_products
            ]
            return None, {}, warnings

        product = ProductRepository.create(db, data)
        return product, {}, []

    @staticmethod
    def update_product(
        db: Session,
        product: Product,
        data: ProductFormSchema,
        *,
        confirm_duplicate_name: bool = False,
        confirm_price_classification_change: bool = False,
    ) -> tuple[Optional[Product], dict[str, str], list[dict[str, Any]], Optional[str]]:
        """Update a product with duplicate-code block, name warning, and price-type safeguard."""
        existing_code = ProductRepository.get_by_code(
            db, data.product_code, exclude_id=product.id
        )
        if existing_code is not None:
            return (
                None,
                {
                    "product_code": (
                        f"Product code '{existing_code.product_code}' is already used by "
                        f"'{existing_code.product_name}' (ID #{existing_code.id})."
                    )
                },
                [],
                None,
            )

        # Safeguard: sample price cannot silently become a configured price
        was_sample_with_price = (
            product.sample_unit_price is not None and product.is_sample_price is True
        )
        changing_to_configured = (
            data.sample_unit_price is not None and data.is_sample_price is False
        )
        price_warning: Optional[str] = None
        if (
            was_sample_with_price
            and changing_to_configured
            and not confirm_price_classification_change
        ):
            price_warning = (
                "You are changing this product's price classification from "
                "'Sample Price — Prototype Only' to 'Configured Price'. "
                "Company owner approval is still required before commercial use. "
                "Please confirm this classification change below."
            )

        similar_products = ProductRepository.find_similar_names(
            db, product_name=data.product_name, exclude_id=product.id
        )
        name_warnings: list[dict[str, Any]] = []
        if similar_products and not confirm_duplicate_name:
            name_warnings = [
                {
                    "id": p.id,
                    "product_code": p.product_code,
                    "product_name": p.product_name,
                }
                for p in similar_products
            ]

        if price_warning or name_warnings:
            return None, {}, name_warnings, price_warning

        updated = ProductRepository.update(db, product, data)
        return updated, {}, [], None

    @staticmethod
    def deactivate_product(db: Session, product: Product) -> Product:
        return ProductRepository.set_active_status(db, product, False)

    @staticmethod
    def activate_product(db: Session, product: Product) -> Product:
        return ProductRepository.set_active_status(db, product, True)
