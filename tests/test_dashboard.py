"""Comprehensive tests for Operational Dashboard & Application Integration (Phase 9)."""

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Customer, Product
from app.schemas.custom_pricing import CustomPricingFormSchema
from app.schemas.quotation import QuotationFormSchema, QuotationItemInputSchema
from app.services.custom_pricing_service import CustomPricingService
from app.services.dashboard_service import DashboardService
from app.services.quotation_lifecycle_service import QuotationLifecycleService
from app.services.quotation_revision_service import QuotationRevisionService
from app.services.quotation_service import QuotationService


@pytest.fixture()
def client_and_db(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    test_db = tmp_path / "test_dashboard.db"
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


def test_dashboard_empty_database(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_db
    resp = client.get("/dashboard")
    assert resp.status_code == 200
    assert "Operational Dashboard" in resp.text
    assert "No quotations created yet." in resp.text
    assert "No quotations are currently pending internal approval." in resp.text
    assert "No quotation audit events recorded yet." in resp.text
    # Ensure no fabricated financial KPIs appear
    assert "Total Revenue" not in resp.text
    assert "Monthly Revenue" not in resp.text


def test_dashboard_counts_revisions_statuses_and_navigation(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        cust = Customer(customer_name="Dashboard Hotel", is_active=True)
        prod = Product(
            product_code="LKE-DASH-1",
            product_name="4 Seater Steel",
            category="Dining",
            product_type="STANDARD_MANUFACTURED",
            is_active=True,
        )
        db.add_all([cust, prod])
        db.flush()

        # Quotation 1 with 2 revisions -> Pending Approval
        q1 = QuotationService.create_draft(
            db,
            QuotationFormSchema(
                customer_id=cust.id,
                quotation_date=date(2026, 12, 2),
                prepared_by="Est 1",
                items=[
                    QuotationItemInputSchema(
                        product_id=prod.id,
                        product_name_snapshot="4 Seater Steel",
                        quantity=Decimal("1"),
                        unit_price=Decimal("12500.00"),
                    )
                ],
            ),
        )
        QuotationRevisionService.create_new_revision(
            db, q1, q1.revisions[0], actor_name="Est 1", revision_notes="Rev 2"
        )
        latest_q1 = QuotationService.get_latest_revision(q1)
        assert latest_q1 is not None
        QuotationLifecycleService.transition_status(
            db, q1, latest_q1, target_status="PENDING_APPROVAL", actor_name="Est 1"
        )

        # Quotation 2 in DRAFT with a pending custom pricing review
        q2 = QuotationService.create_draft(
            db,
            QuotationFormSchema(
                customer_id=cust.id,
                quotation_date=date(2026, 12, 2),
                prepared_by="Est 2",
                items=[
                    QuotationItemInputSchema(
                        product_name_snapshot="Custom Sink",
                        quantity=Decimal("1"),
                        unit_price=Decimal("8000.00"),
                        is_custom_product=True,
                    )
                ],
            ),
        )
        item_q2 = q2.revisions[0].items[0]
        CustomPricingService.save_pricing_draft(
            db,
            q2,
            item_q2,
            CustomPricingFormSchema(
                manual_final_price=Decimal("8500.00"),
                estimator_name="Est 2",
            ),
        )
        CustomPricingService.submit_for_approval(db, q2, item_q2)

        data = DashboardService.get_dashboard_data(db)
        # 2 parent quotations, 3 total revisions (2 on q1 + 1 on q2)
        assert data["quotation_stats"]["total"] == 2
        assert data["quotation_stats"]["total_revisions"] == 3
        assert data["quotation_stats"]["DRAFT"] == 1
        assert data["quotation_stats"]["PENDING_APPROVAL"] == 1
        assert data["customer_stats"]["active"] == 1
        assert data["product_stats"]["active"] == 1
        assert data["custom_pricing_stats"]["PENDING_APPROVAL"] == 1
        assert len(data["pending_quotations"]) == 1
        assert len(data["recent_activity"]) > 0

    # Verify rendered dashboard and all main navigation routes
    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert "QT-2026-001" in dash.text
    assert "QT-2026-002" in dash.text
    assert "Custom Sink" in dash.text

    for route in ("/", "/health", "/dashboard", "/customers", "/products", "/quotations", "/pricing/reviews"):
        assert client.get(route).status_code == 200
