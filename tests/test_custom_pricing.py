"""Comprehensive tests for Custom Product Pricing & Approval Workflow (Phase 6)."""

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import (
    CustomPricingDetail,
    CustomPricingHistory,
    Customer,
    Product,
    QuotationItem,
)
from app.schemas.quotation import QuotationFormSchema, QuotationItemInputSchema
from app.services.quotation_service import QuotationService


@pytest.fixture()
def client_and_db(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    test_db = tmp_path / "test_custom_pricing.db"
    engine = create_engine(
        f"sqlite:///{test_db.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None
    return match.group(1)


def _setup_quotation_with_custom_item(SessionLocal: sessionmaker[Session]) -> tuple[int, int, int]:
    with SessionLocal() as db:
        cust = Customer(customer_name="Custom Pricing Hotel")
        prod = Product(
            product_code="LKE-CP-001",
            product_name="Custom Counter Base",
            category="Prep Tables",
            product_type="CUSTOM_MANUFACTURED",
            sample_unit_price=Decimal("10000.00"),
            is_sample_price=True,
        )
        db.add_all([cust, prod])
        db.flush()

        q1 = QuotationService.create_draft(
            db,
            QuotationFormSchema(
                customer_id=cust.id,
                quotation_date=date(2026, 12, 2),
                items=[
                    QuotationItemInputSchema(
                        product_id=prod.id,
                        product_name_snapshot="Custom Counter Base",
                        quantity=Decimal("2"),
                        unit_price=Decimal("10000.00"),
                        is_custom_product=True,
                    )
                ],
            ),
        )
        # Create a second quotation to verify cross-quotation item protection
        q2 = QuotationService.create_draft(
            db,
            QuotationFormSchema(
                customer_id=cust.id,
                quotation_date=date(2026, 12, 2),
                items=[
                    QuotationItemInputSchema(
                        product_name_snapshot="Other Item",
                        quantity=Decimal("1"),
                        unit_price=Decimal("5000.00"),
                        is_custom_product=True,
                    )
                ],
            ),
        )
        db.commit()
        return q1.id, q1.revisions[0].items[0].id, q2.id


def test_pricing_form_loads_and_404_on_invalid_or_mismatched_ids(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    qid, item_id, qid2 = _setup_quotation_with_custom_item(SessionLocal)

    ok = client.get(f"/quotations/{qid}/items/{item_id}/pricing")
    assert ok.status_code == 200
    assert "Custom Product Pricing" in ok.text
    assert "11 Business Pricing Factors" in ok.text

    assert client.get(f"/quotations/99999/items/{item_id}/pricing").status_code == 404
    assert client.get(f"/quotations/{qid}/items/99999/pricing").status_code == 404
    # Item belonging to q1 cannot be opened under q2
    assert client.get(f"/quotations/{qid2}/items/{item_id}/pricing").status_code == 404


def test_factor_capture_validation_and_unknown_null_preservation(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    qid, item_id, _ = _setup_quotation_with_custom_item(SessionLocal)
    token = _extract_csrf(client.get(f"/quotations/{qid}/items/{item_id}/pricing").text)

    # Reject negative / NaN / missing dimension unit
    bad = client.post(
        f"/quotations/{qid}/items/{item_id}/pricing",
        data={
            "csrf_token": token,
            "material_cost": "-100",
            "dimension_length": "1200",
            "dimension_unit": "",
            "manual_final_price": "NaN",
        },
    )
    assert bad.status_code == 422

    # Valid save with some factors entered and others left unknown (NULL)
    ok = client.post(
        f"/quotations/{qid}/items/{item_id}/pricing",
        data={
            "csrf_token": token,
            "material_cost": "12000.00",
            "dimension_length": "1800",
            "dimension_width": "600",
            "dimension_height": "850",
            "dimension_unit": "mm",
            "thickness_value": "16",
            "thickness_unit": "gauge",
            "stainless_steel_grade": "SS 304",
            "prev_product_name": "Previous Counter",
            "prev_selling_price": "22000.00",
            "transportation_included": "0",
            "installation_required": "YES",
            "margin_type": "PERCENTAGE",
            "profit_margin": "15",
            "estimator_name": "Sample Estimator",
            "comp_category": ["MATERIAL", "ACCESSORY"],
            "comp_name": ["SS 304 Sheet", "Adjustable Bullet Feet"],
            "comp_quantity": ["2", "4"],
            "comp_unit": ["Sheets", "Nos"],
            "comp_total_cost": ["9000.00", "800.00"],
        },
        follow_redirects=False,
    )
    assert ok.status_code == 303

    with SessionLocal() as db:
        pricing = db.scalar(
            select(CustomPricingDetail).where(CustomPricingDetail.quotation_item_id == item_id)
        )
        assert pricing is not None
        assert pricing.approval_status == "IN_PROGRESS"
        assert pricing.material_cost == Decimal("12000.00")
        assert pricing.labour_fabrication_cost is None  # Unknown stays NULL, not 0
        assert pricing.manual_final_price is None  # Not auto-calculated from factors
        assert len(pricing.components) == 2

    # Cannot submit without manual_final_price
    submit_fail = client.post(
        f"/quotations/{qid}/items/{item_id}/pricing/submit",
        data={"csrf_token": token},
    )
    assert submit_fail.status_code == 422
    assert "proposed final selling price" in submit_fail.text.lower()


def test_full_approval_rejection_revision_history_and_quotation_integration(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    qid, item_id, _ = _setup_quotation_with_custom_item(SessionLocal)
    token = _extract_csrf(client.get(f"/quotations/{qid}/items/{item_id}/pricing").text)

    # 1. Save v1 with proposed price 24000.00 and submit
    client.post(
        f"/quotations/{qid}/items/{item_id}/pricing",
        data={
            "csrf_token": token,
            "material_cost": "14000.00",
            "manual_final_price": "24000.00",
            "estimator_name": "Ramesh Estimator",
            "estimator_notes": "Initial v1 estimate",
        },
        follow_redirects=False,
    )
    sub1 = client.post(
        f"/quotations/{qid}/items/{item_id}/pricing/submit",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert sub1.status_code == 303

    with SessionLocal() as db:
        pricing = db.scalar(
            select(CustomPricingDetail).where(CustomPricingDetail.quotation_item_id == item_id)
        )
        assert pricing is not None
        assert pricing.approval_status == "PENDING_APPROVAL"
        pricing_id = pricing.id

    # Cannot edit while PENDING_APPROVAL
    locked_edit = client.post(
        f"/quotations/{qid}/items/{item_id}/pricing",
        data={"csrf_token": token, "manual_final_price": "999.00"},
    )
    assert locked_edit.status_code == 400

    # Pending review appears in queue
    reviews_page = client.get("/pricing/reviews")
    assert reviews_page.status_code == 200
    assert "Custom Counter Base" in reviews_page.text

    # 2. Reject without reason fails (422)
    rej_no_reason = client.post(
        f"/pricing/reviews/{pricing_id}/reject",
        data={"csrf_token": token, "reviewer_name": "Owner", "decision_notes": ""},
    )
    assert rej_no_reason.status_code == 422

    # Reject with reason succeeds
    rej_ok = client.post(
        f"/pricing/reviews/{pricing_id}/reject",
        data={
            "csrf_token": token,
            "reviewer_name": "Owner",
            "decision_notes": "Margin too high for bulk order",
        },
        follow_redirects=False,
    )
    assert rej_ok.status_code == 303

    # 3. Revise to v2 (21500.00) and resubmit
    client.post(
        f"/quotations/{qid}/items/{item_id}/pricing",
        data={
            "csrf_token": token,
            "material_cost": "14000.00",
            "manual_final_price": "21500.00",
            "estimator_name": "Ramesh Estimator",
            "estimator_notes": "Revised v2 estimate",
        },
        follow_redirects=False,
    )
    client.post(
        f"/quotations/{qid}/items/{item_id}/pricing/submit",
        data={"csrf_token": token},
        follow_redirects=False,
    )

    # Approve without confirmation checkbox fails
    app_no_confirm = client.post(
        f"/pricing/reviews/{pricing_id}/approve",
        data={"csrf_token": token, "reviewer_name": "Owner"},
    )
    assert app_no_confirm.status_code == 422

    # Approve with confirmation succeeds and applies 21500.00 to QuotationItem
    app_ok = client.post(
        f"/pricing/reviews/{pricing_id}/approve",
        data={
            "csrf_token": token,
            "reviewer_name": "Owner",
            "decision_notes": "Approved v2",
            "confirm_approval": "1",
        },
        follow_redirects=False,
    )
    assert app_ok.status_code == 303

    with SessionLocal() as db:
        item = db.get(QuotationItem, item_id)
        assert item is not None
        assert item.unit_price == Decimal("21500.00")
        assert item.line_amount == Decimal("43000.00")  # qty 2 * 21500
        # financial_verified remains False
        assert item.revision.subtotal == Decimal("43000.00")
        assert item.revision.financial_verified is False

        # Master Product unchanged
        master_prod = db.scalar(select(Product).where(Product.product_code == "LKE-CP-001"))
        assert master_prod is not None
        assert master_prod.sample_unit_price == Decimal("10000.00")

        # History preserves both v1 REJECTED and v2 APPROVED
        history = list(
            db.scalars(
                select(CustomPricingHistory)
                .where(CustomPricingHistory.quotation_item_id == item_id)
                .order_by(CustomPricingHistory.version_number.asc())
            ).all()
        )
        assert len(history) == 2
        assert history[0].version_number == 1
        assert history[0].status == "REJECTED"
        assert history[0].proposed_price == Decimal("24000.00")
        assert history[1].version_number == 2
        assert history[1].status == "APPROVED"
        assert history[1].proposed_price == Decimal("21500.00")

    hist_page = client.get(f"/quotations/{qid}/items/{item_id}/pricing/history")
    assert hist_page.status_code == 200
    assert "v1" in hist_page.text and "v2" in hist_page.text


def test_custom_pricing_security_csrf_get_and_xss(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    qid, item_id, _ = _setup_quotation_with_custom_item(SessionLocal)

    assert client.post(f"/quotations/{qid}/items/{item_id}/pricing", data={}).status_code == 403
    assert client.post(f"/quotations/{qid}/items/{item_id}/pricing/submit", data={}).status_code == 403
    assert client.get("/pricing/reviews/1/approve").status_code == 405
    assert client.get("/pricing/reviews/1/reject").status_code == 405

    token = _extract_csrf(client.get(f"/quotations/{qid}/items/{item_id}/pricing").text)
    client.post(
        f"/quotations/{qid}/items/{item_id}/pricing",
        data={
            "csrf_token": token,
            "estimator_notes": "<script>alert('xss')</script>",
        },
        follow_redirects=False,
    )
    page = client.get(f"/quotations/{qid}/items/{item_id}/pricing")
    assert "<script>alert('xss')</script>" not in page.text
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in page.text
