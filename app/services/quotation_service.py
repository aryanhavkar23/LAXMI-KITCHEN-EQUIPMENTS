"""Business logic service for Quotation creation, draft editing, and revisions."""

from datetime import date, timedelta
from decimal import Decimal
import math
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.company_config import company_config
from app.models.customer import Customer
from app.models.product import Product
from app.models.quotation import QUOTATION_STATUSES, Quotation
from app.models.quotation_charge import QuotationCharge
from app.models.quotation_item import QuotationItem
from app.models.quotation_revision import QuotationRevision
from app.repositories.quotation_repository import QuotationRepository
from app.schemas.calculation import CalculationChargeInput, CalculationItemInput
from app.schemas.quotation import QuotationFormSchema
from app.services.quotation_calculation_service import QuotationCalculationService
from app.services.quotation_lifecycle_service import QuotationLifecycleService

ALLOWED_PAGE_SIZES = (10, 25, 50)


class QuotationService:
    """Coordinates quotation lifecycle, snapshots, numbering, and prototype totals."""

    @staticmethod
    def list_quotations(
        db: Session,
        *,
        search: str = "",
        status_filter: str = "all",
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        revision_number: Optional[int] = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict[str, Any]:
        normalized_status = (
            status_filter if status_filter in (*QUOTATION_STATUSES, "all") else "all"
        )
        normalized_size = page_size if page_size in ALLOWED_PAGE_SIZES else 10
        normalized_page = max(1, page)

        items, total = QuotationRepository.list_quotations(
            db,
            search=search,
            status_filter=normalized_status,
            date_from=date_from,
            date_to=date_to,
            revision_number=revision_number,
            page=normalized_page,
            page_size=normalized_size,
        )
        total_pages = max(1, math.ceil(total / normalized_size)) if total > 0 else 1
        if normalized_page > total_pages:
            normalized_page = total_pages
            items, total = QuotationRepository.list_quotations(
                db,
                search=search,
                status_filter=normalized_status,
                date_from=date_from,
                date_to=date_to,
                revision_number=revision_number,
                page=normalized_page,
                page_size=normalized_size,
            )

        return {
            "items": items,
            "total": total,
            "page": normalized_page,
            "page_size": normalized_size,
            "total_pages": total_pages,
            "status_filter": normalized_status,
            "search": search.strip(),
            "date_from": date_from,
            "date_to": date_to,
            "revision_number": revision_number,
        }

    @staticmethod
    def get_quotation(db: Session, quotation_id: int) -> Optional[Quotation]:
        return QuotationRepository.get_by_id(db, quotation_id)

    @staticmethod
    def get_latest_revision(quotation: Quotation) -> Optional[QuotationRevision]:
        for rev in quotation.revisions:
            if rev.is_latest:
                return rev
        return quotation.revisions[-1] if quotation.revisions else None

    @staticmethod
    def get_active_customers(db: Session) -> list[Customer]:
        return list(
            db.scalars(
                select(Customer)
                .where(Customer.is_active.is_(True))
                .order_by(Customer.customer_name.asc())
            ).all()
        )

    @staticmethod
    def get_active_products(db: Session) -> list[Product]:
        return list(
            db.scalars(
                select(Product)
                .where(Product.is_active.is_(True))
                .order_by(Product.product_name.asc())
            ).all()
        )

    @staticmethod
    def generate_quotation_number(db: Session, quotation_date_year: int) -> str:
        prefix = company_config.quotation_number_prefix
        counter_key = f"{prefix}-{quotation_date_year}"
        seq = QuotationRepository.next_sequence_number(db, counter_key)
        return f"{prefix}-{quotation_date_year}-{seq:03d}"

    @staticmethod
    def _populate_revision(
        db: Session,
        revision: QuotationRevision,
        customer: Customer,
        data: QuotationFormSchema,
    ) -> None:
        item_inputs = [
            CalculationItemInput(
                serial_number=idx,
                product_name=item.product_name_snapshot,
                quantity=item.quantity,
                unit_price=item.unit_price,
                gst_rate=item.gst_rate,
            )
            for idx, item in enumerate(data.items, start=1)
        ]
        charge_input = CalculationChargeInput(
            packing_charge=data.packing_charge,
            transportation_charge=data.transportation_charge,
            installation_charge=data.installation_charge,
        )
        calc_result = QuotationCalculationService.calculate(item_inputs, charges=charge_input)
        valid_until = data.quotation_date + timedelta(days=data.validity_days)

        revision.quotation_date = data.quotation_date
        revision.validity_days = data.validity_days
        revision.valid_until = valid_until
        revision.subject = data.subject
        revision.prepared_by = data.prepared_by

        revision.terms_and_conditions_text = (
            data.terms_and_conditions_text or company_config.default_terms_text()
        )
        revision.material_specifications_text = (
            data.material_specifications_text
            or company_config.default_material_specifications_text()
        )
        revision.warranty_text = data.warranty_text or company_config.default_warranty_text()

        revision.company_name_snapshot = company_config.company_name
        revision.customer_name_snapshot = customer.customer_name
        revision.customer_contact_person_snapshot = (
            data.customer_contact_person_snapshot
            if data.customer_contact_person_snapshot is not None
            else customer.contact_person
        )
        revision.customer_phone_snapshot = (
            data.customer_phone_snapshot
            if data.customer_phone_snapshot is not None
            else customer.phone
        )
        revision.customer_email_snapshot = (
            data.customer_email_snapshot
            if data.customer_email_snapshot is not None
            else customer.email
        )
        revision.customer_address_snapshot = (
            data.customer_address_snapshot
            if data.customer_address_snapshot is not None
            else customer.address
        )
        revision.bank_details_snapshot = company_config.bank_details_json()
        revision.financial_verified = False

        # Replace items and charges on this draft revision
        for existing_item in list(revision.items):
            db.delete(existing_item)
        for existing_charge in list(revision.charges):
            db.delete(existing_charge)
        db.flush()

        calc_by_sr = {res.serial_number: res for res in calc_result.items}
        for idx, item_schema in enumerate(data.items, start=1):
            product_id = item_schema.product_id
            if product_id is not None:
                product_exists = db.get(Product, product_id)
                if product_exists is None:
                    raise ValueError(f"Selected product ID #{product_id} does not exist.")
            db.add(
                QuotationItem(
                    revision_id=revision.id,
                    product_id=product_id,
                    serial_number=idx,
                    product_name_snapshot=item_schema.product_name_snapshot,
                    description_snapshot=item_schema.description_snapshot,
                    dimensions_snapshot=item_schema.dimensions_snapshot,
                    material_snapshot=item_schema.material_snapshot,
                    quantity=item_schema.quantity,
                    unit=item_schema.unit,
                    gst_rate=item_schema.gst_rate,
                    unit_price=item_schema.unit_price,
                    line_amount=calc_by_sr[idx].base_amount,
                    is_custom_product=item_schema.is_custom_product or (product_id is None),
                )
            )

        for charge_name, amount in (
            ("PACKING", calc_result.packing_charge),
            ("TRANSPORTATION", calc_result.transportation_charge),
            ("INSTALLATION", calc_result.installation_charge),
        ):
            if amount > Decimal("0.00"):
                db.add(
                    QuotationCharge(
                        revision_id=revision.id,
                        charge_name=charge_name,
                        amount=amount,
                        is_taxable=False,
                    )
                )

        db.flush()
        QuotationCalculationService.apply_to_revision(revision, calc_result)

    @staticmethod
    def create_draft(db: Session, data: QuotationFormSchema) -> Quotation:
        customer = db.get(Customer, data.customer_id)
        if customer is None:
            raise ValueError(f"Customer ID #{data.customer_id} does not exist.")

        quotation_number = QuotationService.generate_quotation_number(
            db, data.quotation_date.year
        )
        quotation = Quotation(
            quotation_number=quotation_number,
            customer_id=customer.id,
            current_revision_number=1,
            status="DRAFT",
        )
        db.add(quotation)
        db.flush()

        revision = QuotationRevision(
            quotation_id=quotation.id,
            revision_number=1,
            revision_status="DRAFT",
            created_by=data.prepared_by,
            quotation_date=data.quotation_date,
            customer_name_snapshot=customer.customer_name,
            is_latest=True,
        )
        db.add(revision)
        db.flush()

        QuotationService._populate_revision(db, revision, customer, data)
        QuotationLifecycleService.record_audit_event(
            db,
            quotation_id=quotation.id,
            revision_id=revision.id,
            action_type="QUOTATION_CREATED",
            previous_status=None,
            new_status="DRAFT",
            actor_name=data.prepared_by,
            metadata={"revision_number": 1},
        )
        db.commit()
        db.refresh(quotation)
        return quotation

    @staticmethod
    def update_draft(
        db: Session,
        quotation: Quotation,
        data: QuotationFormSchema,
    ) -> Quotation:
        if quotation.status != "DRAFT":
            raise ValueError(
                "Issued or non-draft quotations cannot be overwritten. Create a new revision instead."
            )

        customer = db.get(Customer, data.customer_id)
        if customer is None:
            raise ValueError(f"Customer ID #{data.customer_id} does not exist.")

        quotation.customer_id = customer.id
        revision = QuotationService.get_latest_revision(quotation)
        if revision is None or revision.revision_status != "DRAFT" or not revision.is_latest:
            raise ValueError("Selected revision is locked and cannot be edited.")

        QuotationService._populate_revision(db, revision, customer, data)
        QuotationLifecycleService.record_audit_event(
            db,
            quotation_id=quotation.id,
            revision_id=revision.id,
            action_type="REVISION_EDITED",
            previous_status="DRAFT",
            new_status="DRAFT",
            actor_name=data.prepared_by,
            metadata={"revision_number": revision.revision_number},
        )
        db.commit()
        db.refresh(quotation)
        return quotation

    @staticmethod
    def create_revision(
        db: Session,
        quotation: Quotation,
        data: QuotationFormSchema,
    ) -> QuotationRevision:
        """Create a new immutable-by-convention revision, preserving earlier revisions."""
        customer = db.get(Customer, data.customer_id)
        if customer is None:
            raise ValueError(f"Customer ID #{data.customer_id} does not exist.")

        for rev in quotation.revisions:
            rev.is_latest = False

        next_rev_num = quotation.current_revision_number + 1
        quotation.current_revision_number = next_rev_num
        quotation.customer_id = customer.id
        quotation.status = "DRAFT"

        new_rev = QuotationRevision(
            quotation_id=quotation.id,
            revision_number=next_rev_num,
            quotation_date=data.quotation_date,
            customer_name_snapshot=customer.customer_name,
            is_latest=True,
        )
        db.add(new_rev)
        db.flush()

        QuotationService._populate_revision(db, new_rev, customer, data)
        db.commit()
        db.refresh(new_rev)
        return new_rev
