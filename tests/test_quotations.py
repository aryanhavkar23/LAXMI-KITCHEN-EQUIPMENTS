"""Comprehensive tests for Quotation Creation, Draft Management, Revisions, and PDFs (Phase 5)."""

import base64
from collections.abc import Generator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
import re
import zlib

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import Customer, Product, Quotation
from app.schemas.quotation import QuotationFormSchema, QuotationItemInputSchema
from app.services.quotation_service import QuotationService
from app.services.seed_data import seed_sample_products


@pytest.fixture()
def client_and_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    """Provide a TestClient, SessionLocal, and isolated generated_quotations folder."""
    test_db = tmp_path / "test_quotations.db"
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


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Decode ASCII85/FlateDecode streams in a ReportLab PDF to inspect text content."""
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.DOTALL):
        raw_stream = match.group(1)
        data = raw_stream
        if data.rstrip().endswith(b"~>"):
            try:
                data = base64.a85decode(data, adobe=True)
            except ValueError:
                pass
        try:
            chunks.append(zlib.decompress(data).decode("latin-1", errors="ignore"))
        except zlib.error:
            chunks.append(data.decode("latin-1", errors="ignore"))
    # Also include uncompressed PDF text if any
    if not chunks:
        chunks.append(pdf_bytes.decode("latin-1", errors="ignore"))
    # Extract literal text strings inside PDF content operators for wrap-agnostic matching
    text_runs = re.findall(r"\(((?:[^()\\]|\\.)*)\)", "\n".join(chunks))
    cleaned = [t.replace(r"\(", "(").replace(r"\)", ")") for t in text_runs]
    return " ".join(cleaned) if cleaned else "\n".join(chunks)


def test_quotation_creation_unique_numbers_and_validation(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        active_cust = Customer(customer_name="Active Hotel", city="Pune", is_active=True)
        inactive_cust = Customer(customer_name="Inactive Cafe", is_active=False)
        db.add_all([active_cust, inactive_cust])
        seed_sample_products(db)
        db.commit()
        cid = active_cust.id
        chair = db.scalar(select(Product).where(Product.product_code == "LKE-DIN-006"))
        assert chair is not None
        pid = chair.id

    new_page = client.get("/quotations/new")
    assert new_page.status_code == 200
    assert "Active Hotel" in new_page.text
    assert "Inactive Cafe" not in new_page.text
    token = _extract_csrf(new_page.text)

    # Create first draft quotation
    resp1 = client.post(
        "/quotations",
        data={
            "csrf_token": token,
            "customer_id": str(cid),
            "quotation_date": "2026-12-02",
            "validity_days": "10",
            "prepared_by": "Sample Estimator",
            "subject": "QUOTATION FOR KITCHEN EQUIPMENT",
            "item_product_id": [str(pid), ""],
            "item_name": ["Chair", "Custom SS Counter"],
            "item_description": ["Standard dining chair", "Custom 6ft prep counter"],
            "item_dimensions": ["Not Specified", "1800x600x850 mm"],
            "item_material": ["", "SS 304"],
            "item_gst_rate": ["18.00", "18.00"],
            "item_quantity": ["4", "1"],
            "item_unit": ["Nos", "Nos"],
            "item_rate": ["1800.00", "25000.00"],
            "item_is_custom": ["0", "1"],
            "packing_charge": "500.00",
            "transportation_charge": "",
            "installation_charge": "1000.00",
        },
        follow_redirects=False,
    )
    assert resp1.status_code == 303

    # Create second draft quotation -> unique number
    resp2 = client.post(
        "/quotations",
        data={
            "csrf_token": token,
            "customer_id": str(cid),
            "quotation_date": "2026-12-02",
            "item_product_id": [""],
            "item_name": ["Custom Sink"],
            "item_quantity": ["2"],
            "item_rate": ["10000.00"],
            "item_is_custom": ["1"],
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303

    with SessionLocal() as db:
        quotations = list(db.scalars(select(Quotation).order_by(Quotation.id.asc())).all())
        assert len(quotations) == 2
        assert quotations[0].quotation_number != quotations[1].quotation_number
        assert quotations[0].quotation_number == "QT-2026-001"
        assert quotations[1].quotation_number == "QT-2026-002"

        rev1 = quotations[0].revisions[0]
        # 4 * 1800 + 1 * 25000 = 32200.00
        assert rev1.subtotal == Decimal("32200.00")
        # 32200 + 500 + 1000 = 33700.00
        assert rev1.taxable_amount == Decimal("33700.00")
        # 18% of 32200 = 5796.00
        assert rev1.total_tax == Decimal("5796.00")
        assert rev1.grand_total == Decimal("39496.00")
        assert rev1.financial_verified is False

        # Master product was not modified
        chair_after = db.get(Product, pid)
        assert chair_after is not None
        assert chair_after.description == "Sample prototype entry. Specifications not confirmed by company."

    # Invalid customer ID & negative quantity/rate rejected
    bad_resp = client.post(
        "/quotations",
        data={
            "csrf_token": token,
            "customer_id": "99999",
            "quotation_date": "2026-12-02",
            "item_name": ["Chair"],
            "item_quantity": ["-2"],
            "item_rate": ["-100"],
        },
    )
    assert bad_resp.status_code == 422


def test_draft_editing_and_issued_quotation_protection(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        cust = Customer(customer_name="Draft Customer")
        db.add(cust)
        db.commit()
        cid = cust.id

    token = _extract_csrf(client.get("/quotations/new").text)
    create_resp = client.post(
        "/quotations",
        data={
            "csrf_token": token,
            "customer_id": str(cid),
            "quotation_date": "2026-12-02",
            "item_name": ["Item A"],
            "item_quantity": ["1"],
            "item_rate": ["1000.00"],
        },
        follow_redirects=False,
    )
    qid = int(create_resp.headers["location"].split("/")[-1].split("?")[0])

    # Edit draft
    edit_page = client.get(f"/quotations/{qid}/edit")
    assert edit_page.status_code == 200
    edit_resp = client.post(
        f"/quotations/{qid}/edit",
        data={
            "csrf_token": token,
            "customer_id": str(cid),
            "quotation_date": "2026-12-02",
            "item_name": ["Item A Updated"],
            "item_quantity": ["3"],
            "item_rate": ["1000.00"],
        },
        follow_redirects=False,
    )
    assert edit_resp.status_code == 303

    with SessionLocal() as db:
        q = db.get(Quotation, qid)
        assert q is not None
        assert q.revisions[0].subtotal == Decimal("3000.00")
        assert q.revisions[0].items[0].product_name_snapshot == "Item A Updated"
        # Mark quotation as SENT (issued)
        q.status = "SENT"
        db.commit()

    # Issued quotation cannot be edited via draft route
    blocked_get = client.get(f"/quotations/{qid}/edit")
    assert blocked_get.status_code == 400
    blocked_post = client.post(
        f"/quotations/{qid}/edit",
        data={
            "csrf_token": token,
            "customer_id": str(cid),
            "quotation_date": "2026-12-02",
            "item_name": ["Tamper"],
            "item_quantity": ["1"],
            "item_rate": ["1.00"],
        },
    )
    assert blocked_post.status_code == 400


def test_revision_creation_preserves_previous_snapshot(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    _, SessionLocal = client_and_db
    with SessionLocal() as db:
        cust = Customer(customer_name="Revision Hotel", phone="9000000001")
        db.add(cust)
        db.commit()

        v1_data = QuotationFormSchema(
            customer_id=cust.id,
            quotation_date=date(2026, 12, 2),
            items=[
                QuotationItemInputSchema(
                    product_name_snapshot="Dining Table",
                    quantity=Decimal("2"),
                    unit_price=Decimal("5000.00"),
                )
            ],
        )
        quotation = QuotationService.create_draft(db, v1_data)
        quotation.status = "SENT"
        db.commit()

        # Customer master record changes later
        cust.customer_name = "Revision Hotel Renamed"
        db.commit()

        v2_data = QuotationFormSchema(
            customer_id=cust.id,
            quotation_date=date(2026, 12, 3),
            items=[
                QuotationItemInputSchema(
                    product_name_snapshot="Dining Table",
                    quantity=Decimal("3"),
                    unit_price=Decimal("5500.00"),
                )
            ],
        )
        QuotationService.create_revision(db, quotation, v2_data)
        db.refresh(quotation)

        assert quotation.current_revision_number == 2
        assert len(quotation.revisions) == 2
        rev1, rev2 = quotation.revisions[0], quotation.revisions[1]
        assert rev1.is_latest is False
        assert rev1.customer_name_snapshot == "Revision Hotel"
        assert rev1.subtotal == Decimal("10000.00")
        assert rev2.is_latest is True
        assert rev2.customer_name_snapshot == "Revision Hotel Renamed"
        assert rev2.subtotal == Decimal("16500.00")


def test_preview_and_pdf_generation_with_multipage_long_descriptions(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        cust = Customer(
            customer_name="Sunrise PDF Hotel",
            contact_person="Aarav Sample",
            phone="9000000001",
            email="pdf@example.invalid",
            address="Pune",
        )
        db.add(cust)
        db.commit()
        cid = cust.id

    token = _extract_csrf(client.get("/quotations/new").text)
    # 18 items with long descriptions to force multi-page PDF rendering
    item_names = [f"Kitchen Equipment Item {i}" for i in range(1, 19)]
    item_descs = [
        f"Long specification description line {i}: SS 304 grade heavy duty fabrication with adjustable legs and reinforced undershelf."
        for i in range(1, 19)
    ]
    create_resp = client.post(
        "/quotations",
        data={
            "csrf_token": token,
            "customer_id": str(cid),
            "quotation_date": "2026-12-02",
            "prepared_by": "Falguna Sample",
            "item_product_id": [""] * 18,
            "item_name": item_names,
            "item_description": item_descs,
            "item_dimensions": ["1200x600x850 mm"] * 18,
            "item_material": ["SS 304"] * 18,
            "item_gst_rate": ["18.00"] * 18,
            "item_quantity": ["1"] * 18,
            "item_unit": ["Nos"] * 18,
            "item_rate": ["5000.00"] * 18,
            "item_is_custom": ["1"] * 18,
        },
        follow_redirects=False,
    )
    assert create_resp.status_code == 303
    qid = int(create_resp.headers["location"].split("/")[-1].split("?")[0])

    preview = client.get(f"/quotations/{qid}/preview")
    assert preview.status_code == 200
    assert "LAXMI KITCHEN EQUIPMENTS" in preview.text
    assert "Sunrise PDF Hotel" in preview.text
    assert "Terms and Condition" in preview.text
    assert "Material Specifications" in preview.text
    assert "Warranty" in preview.text
    assert "Bank Details" in preview.text
    assert "CUSTOMER SIGNATURE" in preview.text

    pdf_resp = client.get(f"/quotations/{qid}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")
    assert len(pdf_resp.content) > 2000

    pdf_text = _extract_pdf_text(pdf_resp.content)
    assert "QT-2026-001" in pdf_text
    assert "Sunrise PDF Hotel" in pdf_text
    assert "Kitchen Equipment" in pdf_text
    assert "Item 18" in pdf_text
    assert "Terms and Condition" in pdf_text
    assert "Material Specifications" in pdf_text
    assert "Warranty" in pdf_text
    assert "Bank Details" in pdf_text


def test_quotation_list_search_security_and_404(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        cust = Customer(customer_name="Searchable Diner")
        db.add(cust)
        db.commit()
        cid = cust.id

    # CSRF enforced
    assert client.post("/quotations", data={"customer_id": str(cid)}).status_code == 403
    # 404 on missing quotation
    assert client.get("/quotations/99999").status_code == 404
    assert client.get("/quotations/99999/preview").status_code == 404
    assert client.get("/quotations/99999/pdf").status_code == 404

    token = _extract_csrf(client.get("/quotations/new").text)
    client.post(
        "/quotations",
        data={
            "csrf_token": token,
            "customer_id": str(cid),
            "quotation_date": "2026-12-02",
            "item_name": ["<script>alert(1)</script>"],
            "item_quantity": ["1"],
            "item_rate": ["500.00"],
        },
        follow_redirects=False,
    )

    list_resp = client.get("/quotations?q=Searchable")
    assert list_resp.status_code == 200
    assert "QT-2026-001" in list_resp.text

    detail_resp = client.get("/quotations/1")
    assert detail_resp.status_code == 200
    assert "<script>alert(1)</script>" not in detail_resp.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in detail_resp.text
