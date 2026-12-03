"""Comprehensive tests for Quotation Lifecycle, Revisions, Comparison, History & Audit Trail (Phase 8)."""

from collections.abc import Generator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import Customer, Quotation, QuotationAuditEvent, QuotationRevision
from app.schemas.calculation import CalculationItemInput, CalculationRuleConfig
from app.schemas.quotation import QuotationFormSchema, QuotationItemInputSchema
from app.services.quotation_calculation_service import QuotationCalculationService
from app.services.quotation_revision_service import QuotationRevisionService
from app.services.quotation_service import QuotationService


@pytest.fixture()
def client_and_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    test_db = tmp_path / "test_phase8.db"
    pdf_dir = tmp_path / "generated_quotations"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        "app.services.quotation_pdf_service.settings",
        replace(settings, generated_quotations_dir=pdf_dir),
    )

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


def _create_sample_quotation(SessionLocal: sessionmaker[Session], name: str = "Lifecycle Hotel") -> tuple[int, int, int]:
    with SessionLocal() as db:
        cust = Customer(customer_name=name, phone="9000000001")
        db.add(cust)
        db.flush()
        q = QuotationService.create_draft(
            db,
            QuotationFormSchema(
                customer_id=cust.id,
                quotation_date=date(2026, 12, 2),
                prepared_by="Sample Estimator",
                items=[
                    QuotationItemInputSchema(
                        product_name_snapshot="4 Seater Steel",
                        quantity=Decimal("2"),
                        unit_price=Decimal("10000.00"),
                    )
                ],
            ),
        )
        return q.id, q.revisions[0].id, cust.id


def test_applicable_financial_verification_logic() -> None:
    """Non-applicable discount/charges must not block verification when applicable rules are VERIFIED."""
    cfg = CalculationRuleConfig(
        gst_mode="EXCLUSIVE",
        gst_state="VERIFIED",
        rounding_state="VERIFIED",
        # Leave discount_state / packing_state / charge_taxability_state unverified
    )
    items = [
        CalculationItemInput(
            serial_number=1,
            product_name="Chair",
            quantity=Decimal("1"),
            unit_price=Decimal("1000.00"),
        )
    ]
    res_no_charges = QuotationCalculationService.calculate(items, config=cfg)
    assert res_no_charges.financial_verified is True
    assert res_no_charges.unresolved_rules == []


def test_lifecycle_transitions_validation_and_audit_trail(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    qid, _, _ = _create_sample_quotation(SessionLocal)
    token = _extract_csrf(client.get(f"/quotations/{qid}").text)

    # Invalid transition DRAFT -> ACCEPTED
    bad_trans = client.post(
        f"/quotations/{qid}/record-acceptance",
        data={
            "csrf_token": token,
            "acceptance_source": "Email",
            "reason": "Confirmed",
        },
    )
    assert bad_trans.status_code == 400

    # Valid: DRAFT -> PENDING_APPROVAL
    assert client.post(
        f"/quotations/{qid}/submit",
        data={"csrf_token": token, "actor_name": "Estimator A"},
        follow_redirects=False,
    ).status_code == 303

    # Locked: cannot edit while PENDING_APPROVAL
    assert client.get(f"/quotations/{qid}/edit").status_code == 400

    # Valid: PENDING_APPROVAL -> APPROVED -> SENT -> ACCEPTED
    assert client.post(
        f"/quotations/{qid}/approve",
        data={"csrf_token": token, "actor_name": "Manager B"},
        follow_redirects=False,
    ).status_code == 303

    # SENT requires actor_name
    assert client.post(
        f"/quotations/{qid}/mark-sent",
        data={"csrf_token": token, "actor_name": ""},
    ).status_code == 400

    assert client.post(
        f"/quotations/{qid}/mark-sent",
        data={"csrf_token": token, "actor_name": "Sales C", "reason": "Hand delivered"},
        follow_redirects=False,
    ).status_code == 303

    # ACCEPTED requires acceptance_source and reason
    assert client.post(
        f"/quotations/{qid}/record-acceptance",
        data={"csrf_token": token, "acceptance_source": "", "reason": ""},
    ).status_code == 400

    assert client.post(
        f"/quotations/{qid}/record-acceptance",
        data={
            "csrf_token": token,
            "actor_name": "Sales C",
            "acceptance_source": "Signed PO #123",
            "reason": "Customer accepted manually",
        },
        follow_redirects=False,
    ).status_code == 303

    with SessionLocal() as db:
        q = db.get(Quotation, qid)
        assert q is not None
        assert q.status == "ACCEPTED"
        events = list(
            db.scalars(
                select(QuotationAuditEvent)
                .where(QuotationAuditEvent.quotation_id == qid)
                .order_by(QuotationAuditEvent.id.asc())
            ).all()
        )
        assert [e.action_type for e in events] == [
            "QUOTATION_CREATED",
            "SUBMITTED_FOR_APPROVAL",
            "APPROVED",
            "SENT",
            "ACCEPTED",
        ]


def test_revision_workflow_comparison_and_historical_pdf(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    qid, rev1_id, cust_id = _create_sample_quotation(SessionLocal, "Original Hotel")
    qid_other, _, _ = _create_sample_quotation(SessionLocal, "Other Hotel")
    token = _extract_csrf(client.get(f"/quotations/{qid}").text)

    # Submit and reject Rev 1 (requires reason)
    client.post(f"/quotations/{qid}/submit", data={"csrf_token": token, "actor_name": "Est"})
    assert client.post(
        f"/quotations/{qid}/reject",
        data={"csrf_token": token, "actor_name": "Mgr", "reason": ""},
    ).status_code == 400
    assert client.post(
        f"/quotations/{qid}/reject",
        data={"csrf_token": token, "actor_name": "Mgr", "reason": "Update price"},
        follow_redirects=False,
    ).status_code == 303

    # Update master customer name AFTER Rev 1
    with SessionLocal() as db:
        cust = db.get(Customer, cust_id)
        assert cust is not None
        cust.customer_name = "Renamed Hotel"
        db.commit()

    # Create Revision 2 from Rev 1
    rev2_resp = client.post(
        f"/quotations/{qid}/revisions",
        data={
            "csrf_token": token,
            "source_revision_id": str(rev1_id),
            "actor_name": "Est",
            "revision_notes": "Adjusted rate per feedback",
        },
        follow_redirects=False,
    )
    assert rev2_resp.status_code == 303

    # Edit Revision 2 draft (change qty/rate, add item)
    assert client.post(
        f"/quotations/{qid}/edit",
        data={
            "csrf_token": token,
            "customer_id": str(cust_id),
            "quotation_date": "2026-12-02",
            "prepared_by": "Est",
            "item_name": ["4 Seater Steel", "Chair"],
            "item_quantity": ["3", "4"],
            "item_rate": ["9500.00", "1800.00"],
            "packing_charge": "500.00",
        },
        follow_redirects=False,
    ).status_code == 303

    # History page & Revision 1 snapshot remain intact
    hist_page = client.get(f"/quotations/{qid}/history")
    assert hist_page.status_code == 200
    assert "Revision 1" in hist_page.text and "Revision 2" in hist_page.text

    rev1_page = client.get(f"/quotations/{qid}/revisions/{rev1_id}")
    assert rev1_page.status_code == 200
    assert "Original Hotel" in rev1_page.text
    assert "20,000.00" in rev1_page.text

    # Historical PDF for Rev 1 succeeds
    rev1_pdf = client.get(f"/quotations/{qid}/revisions/{rev1_id}/pdf")
    assert rev1_pdf.status_code == 200
    assert rev1_pdf.content.startswith(b"%PDF")

    # Compare Rev 1 vs Rev 2
    comp_page = client.get(f"/quotations/{qid}/compare?from_revision=1&to_revision=2")
    assert comp_page.status_code == 200
    assert "MODIFIED" in comp_page.text
    assert "ADDED" in comp_page.text
    assert "Packing Charge" in comp_page.text

    # Cross-quotation revision access blocked (404)
    assert client.get(f"/quotations/{qid_other}/revisions/{rev1_id}").status_code == 404
    assert client.get(f"/quotations/{qid_other}/revisions/{rev1_id}/pdf").status_code == 404

    # Missing historical snapshot shows explicit message
    with SessionLocal() as db:
        rev1_obj = db.get(QuotationRevision, rev1_id)
        assert rev1_obj is not None
        rev1_obj.calculation_snapshot_json = None
        db.commit()
    comp_missing = client.get(f"/quotations/{qid}/compare?from_revision=1&to_revision=2")
    assert "Historical calculation snapshot unavailable" in comp_missing.text


def test_quotation_list_date_and_revision_filters_and_security(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    qid, _, _ = _create_sample_quotation(SessionLocal, "Filter Hotel")

    assert client.get("/quotations?q=Filter&date_from=2026-12-01&date_to=2026-12-05&revision_number=1").status_code == 200
    assert "Filter Hotel" in client.get("/quotations?q=Filter").text
    assert "No quotations found" in client.get("/quotations?date_from=2025-01-01&date_to=2025-01-02").text

    # CSRF & GET rejection on lifecycle endpoints
    assert client.post(f"/quotations/{qid}/submit", data={}).status_code == 403
    assert client.get(f"/quotations/{qid}/submit").status_code == 405
    assert client.get(f"/quotations/{qid}/revisions").status_code == 405
