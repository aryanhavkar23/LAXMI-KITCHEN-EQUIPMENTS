"""Comprehensive tests for Customer Management (Phase 3)."""

from collections.abc import Generator
from datetime import date
from pathlib import Path
import re
import time

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Customer, Quotation, QuotationRevision
from app.services.seed_customers import seed_sample_customers


@pytest.fixture()
def client_and_db(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    """Provide a TestClient and SessionLocal backed by an isolated temp SQLite DB."""
    test_db = tmp_path / "test_customers.db"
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


def _extract_csrf_token(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None, "CSRF token hidden input not found in HTML"
    return match.group(1)


def _get_csrf(client: TestClient, path: str = "/customers/new") -> str:
    resp = client.get(path)
    assert resp.status_code == 200
    return _extract_csrf_token(resp.text)


# --- Listing & Pagination ---


def test_customer_list_empty_and_active_default(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db

    resp = client.get("/customers")
    assert resp.status_code == 200
    assert "No customers found" in resp.text

    with SessionLocal() as db:
        db.add(Customer(customer_name="Active Alpha", is_active=True))
        db.add(Customer(customer_name="Inactive Beta", is_active=False))
        db.commit()

    resp_active = client.get("/customers")
    assert resp_active.status_code == 200
    assert "Active Alpha" in resp_active.text
    assert "Inactive Beta" not in resp_active.text

    resp_inactive = client.get("/customers?status=inactive")
    assert resp_inactive.status_code == 200
    assert "Inactive Beta" in resp_inactive.text
    assert "Active Alpha" not in resp_inactive.text

    resp_all = client.get("/customers?status=all")
    assert "Active Alpha" in resp_all.text
    assert "Inactive Beta" in resp_all.text


def test_customer_pagination(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        for i in range(1, 15):
            db.add(Customer(customer_name=f"Sample Customer {i:02d}", is_active=True))
        db.commit()

    page1 = client.get("/customers?page=1&page_size=10")
    assert page1.status_code == 200
    assert "Sample Customer 01" in page1.text
    assert "Sample Customer 10" in page1.text
    assert "Sample Customer 11" not in page1.text

    page2 = client.get("/customers?page=2&page_size=10")
    assert page2.status_code == 200
    assert "Sample Customer 11" in page2.text
    assert "Sample Customer 14" in page2.text
    assert "Sample Customer 01" not in page2.text


# --- Creation & Validation ---


def test_create_valid_customer_and_optional_empty_fields(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    token = _get_csrf(client, "/customers/new")

    resp = client.post(
        "/customers",
        data={
            "csrf_token": token,
            "customer_name": "  Sunrise Kitchens  ",
            "contact_person": "",
            "phone": "9876543210",
            "email": "INFO@SUNRISE.EXAMPLE",
            "pincode": "411005",
            "gstin": "27abcde1234f1z5",
            "customer_type": "RESTAURANT",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/customers/")

    with SessionLocal() as db:
        customer = db.scalar(select(Customer))
        assert customer is not None
        assert customer.customer_name == "Sunrise Kitchens"
        assert customer.contact_person is None
        assert customer.email == "info@sunrise.example"
        assert customer.gstin == "27ABCDE1234F1Z5"
        assert customer.is_active is True

    # Minimal customer with all optional fields empty
    token2 = _get_csrf(client, "/customers/new")
    resp2 = client.post(
        "/customers",
        data={"csrf_token": token2, "customer_name": "Minimal Diner"},
        follow_redirects=False,
    )
    assert resp2.status_code == 303


def test_create_customer_validation_errors(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_db
    token = _get_csrf(client, "/customers/new")

    # Empty name
    r1 = client.post(
        "/customers",
        data={"csrf_token": token, "customer_name": "   "},
    )
    assert r1.status_code == 422
    assert "required" in r1.text.lower()

    # Invalid email, PIN code, GSTIN
    r2 = client.post(
        "/customers",
        data={
            "csrf_token": token,
            "customer_name": "Valid Name",
            "email": "not-an-email",
            "pincode": "1234",
            "gstin": "INVALIDGSTIN",
        },
    )
    assert r2.status_code == 422
    assert "valid email" in r2.text.lower()
    assert "6-digit" in r2.text.lower()
    assert "15-character" in r2.text.lower()
    assert 'value="Valid Name"' in r2.text


# --- Details & Editing ---


def test_customer_detail_and_404(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        c = Customer(customer_name="Detail Cafe", city="Pune")
        db.add(c)
        db.commit()
        cid = c.id

    ok = client.get(f"/customers/{cid}")
    assert ok.status_code == 200
    assert "Detail Cafe" in ok.text
    assert "Pune" in ok.text

    missing = client.get("/customers/99999")
    assert missing.status_code == 404


def test_edit_customer_preserves_created_at_and_updates_updated_at(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        c = Customer(customer_name="Old Name", city="Pune", phone="9111111111")
        db.add(c)
        db.commit()
        cid = c.id
        orig_created = c.created_at
        orig_updated = c.updated_at

    time.sleep(0.02)
    token = _get_csrf(client, f"/customers/{cid}/edit")
    resp = client.post(
        f"/customers/{cid}/edit",
        data={
            "csrf_token": token,
            "customer_name": "Updated Name",
            "city": "Mumbai",
            "phone": "9111111111",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303

    with SessionLocal() as db:
        updated = db.get(Customer, cid)
        assert updated is not None
        assert updated.customer_name == "Updated Name"
        assert updated.city == "Mumbai"
        assert updated.phone == "9111111111"
        assert updated.created_at == orig_created
        assert updated.updated_at >= orig_updated

    missing_edit = client.get("/customers/99999/edit")
    assert missing_edit.status_code == 404


# --- Search ---


def test_search_customers_across_fields_and_filters(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        db.add_all(
            [
                Customer(
                    customer_name="Alpha Hotel",
                    phone="9000011111",
                    email="alpha@example.invalid",
                    gstin="27AAAAA0000A1Z5",
                    is_active=True,
                ),
                Customer(
                    customer_name="Beta Bakery",
                    phone="9000022222",
                    email="beta@example.invalid",
                    is_active=False,
                ),
            ]
        )
        db.commit()

    # Case-insensitive name search
    assert "Alpha Hotel" in client.get("/customers?q=alpha").text
    # Phone search
    assert "Alpha Hotel" in client.get("/customers?q=9000011111").text
    # Email search
    assert "Alpha Hotel" in client.get("/customers?q=ALPHA@EXAMPLE").text
    # GSTIN search
    assert "Alpha Hotel" in client.get("/customers?q=27AAAAA0000A1Z5").text
    # Combined with status filter
    assert "Beta Bakery" not in client.get("/customers?q=beta&status=active").text
    assert "Beta Bakery" in client.get("/customers?q=beta&status=inactive").text


# --- Deactivation & Reactivation ---


def test_soft_deactivation_preserves_record_and_quotations(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        c = Customer(customer_name="Linked Hotel", is_active=True)
        db.add(c)
        db.flush()
        q = Quotation(quotation_number="QT-2026-999", customer_id=c.id)
        db.add(q)
        db.flush()
        db.add(
            QuotationRevision(
                quotation_id=q.id,
                revision_number=1,
                quotation_date=date(2026, 12, 2),
                customer_name_snapshot=c.customer_name,
            )
        )
        db.commit()
        cid = c.id

    token = _get_csrf(client, f"/customers/{cid}")
    deact = client.post(
        f"/customers/{cid}/deactivate",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert deact.status_code == 303

    with SessionLocal() as db:
        c_after = db.get(Customer, cid)
        assert c_after is not None
        assert c_after.is_active is False
        assert db.scalar(select(Quotation).where(Quotation.customer_id == cid)) is not None

    act = client.post(
        f"/customers/{cid}/activate",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert act.status_code == 303
    with SessionLocal() as db:
        c_reactivated = db.get(Customer, cid)
        assert c_reactivated is not None
        assert c_reactivated.is_active is True

    assert client.post(
        "/customers/99999/deactivate", data={"csrf_token": token}
    ).status_code == 404


# --- Duplicate Warnings ---


def test_duplicate_warnings_and_confirmation_override(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        db.add(
            Customer(
                customer_name="Royal Canteen",
                phone="9888877777",
                gstin="27BBBBB1111B1Z2",
            )
        )
        db.commit()

    token = _get_csrf(client, "/customers/new")
    # Trigger warning on matching GSTIN + phone + similar name
    warn_resp = client.post(
        "/customers",
        data={
            "csrf_token": token,
            "customer_name": "Royal Canteen Unit 2",
            "phone": "9888877777",
            "gstin": "27BBBBB1111B1Z2",
        },
    )
    assert warn_resp.status_code == 200
    assert "Potential Duplicate Customer Detected" in warn_resp.text

    # Proceed with confirm_duplicate=1
    save_resp = client.post(
        "/customers",
        data={
            "csrf_token": token,
            "confirm_duplicate": "1",
            "customer_name": "Royal Canteen Unit 2",
            "phone": "9888877777",
            "gstin": "27BBBBB1111B1Z2",
        },
        follow_redirects=False,
    )
    assert save_resp.status_code == 303


# --- Security & Seeding ---


def test_security_get_rejected_csrf_enforced_and_xss_escaped(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_db

    # State-changing actions reject GET
    assert client.get("/customers/1/deactivate").status_code == 405
    assert client.get("/customers/1/activate").status_code == 405

    # Missing CSRF rejected
    assert client.post("/customers", data={"customer_name": "No CSRF"}).status_code == 403

    # XSS payload escaped in HTML
    token = _get_csrf(client, "/customers/new")
    resp = client.post(
        "/customers",
        data={
            "csrf_token": token,
            "customer_name": "<script>alert('xss')</script>",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "<script>alert('xss')</script>" not in resp.text
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in resp.text


def test_seed_sample_customers_is_idempotent(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    _, SessionLocal = client_and_db
    with SessionLocal() as db:
        first = seed_sample_customers(db)
        assert first["inserted"] == 5
        assert first["skipped"] == 0

        sunrise = db.scalar(select(Customer).where(Customer.customer_name == "Sunrise Restaurant"))
        assert sunrise is not None
        sunrise.city = "Mumbai"
        db.commit()

        second = seed_sample_customers(db)
        assert second["inserted"] == 0
        assert second["skipped"] == 5

        db.refresh(sunrise)
        assert sunrise.city == "Mumbai"
