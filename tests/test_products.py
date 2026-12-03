"""Comprehensive tests for Product Management UI (Phase 4)."""

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from pathlib import Path
import re
import time

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Customer, Product, Quotation, QuotationItem, QuotationRevision
from app.services.seed_data import seed_sample_products


@pytest.fixture()
def client_and_db(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    """Provide a TestClient and SessionLocal backed by an isolated temp SQLite DB."""
    test_db = tmp_path / "test_products.db"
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


def _get_csrf(client: TestClient, path: str = "/products/new") -> str:
    resp = client.get(path)
    assert resp.status_code == 200
    return _extract_csrf_token(resp.text)


# --- A. Product Listing, Search, Filter & Pagination ---


def test_product_list_seeded_products_and_pagination(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        seed_sample_products(db)

    page1 = client.get("/products?page=1&page_size=10")
    assert page1.status_code == 200
    assert "Product Management" in page1.text
    assert "Sample Price — Prototype Only" in page1.text
    assert "12 total products" in page1.text

    page2 = client.get("/products?page=2&page_size=10")
    assert page2.status_code == 200
    assert "Showing page 2 of 2" in page2.text


def test_product_filters_and_search(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        seed_sample_products(db)
        bench = db.scalar(select(Product).where(Product.product_name == "Bench"))
        assert bench is not None
        bench.is_active = False
        db.commit()

    # Active default hides inactive Bench
    active_resp = client.get("/products?page_size=50")
    assert "LKE-DIN-011" not in active_resp.text

    # Inactive filter shows Bench
    inactive_resp = client.get("/products?status=inactive")
    assert "LKE-DIN-011" in inactive_resp.text
    assert "Eight Seater Dining Table" not in inactive_resp.text

    # All filter shows both
    all_resp = client.get("/products?status=all&page_size=50")
    assert "LKE-DIN-011" in all_resp.text
    assert "Eight Seater Dining Table" in all_resp.text

    # Search by code, name, material, and wildcard safety
    assert "MS Stand" in client.get("/products?q=LKE-DIN-008").text
    assert "MS Stand" in client.get("/products?q=Mild Steel").text
    assert "Round Chair Metal" in client.get("/products?q=round chair").text
    assert "No products found" in client.get("/products?q=100%nonexistent_").text


# --- B. Product Details ---


def test_product_detail_labels_and_404(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        seed_sample_products(db)
        table_prod = db.scalar(select(Product).where(Product.product_name == "Table"))
        chair_prod = db.scalar(select(Product).where(Product.product_name == "Chair"))
        assert table_prod is not None and chair_prod is not None
        tid, cid = table_prod.id, chair_prod.id

    # NULL price & NULL specs
    t_resp = client.get(f"/products/{tid}")
    assert t_resp.status_code == 200
    assert "Price Not Configured" in t_resp.text
    assert "Not Specified" in t_resp.text

    # Sample price
    c_resp = client.get(f"/products/{cid}")
    assert c_resp.status_code == 200
    assert "Sample Price — Prototype Only" in c_resp.text
    assert "1,800.00" in c_resp.text

    assert client.get("/products/99999").status_code == 404


# --- C. Product Creation & Duplicate Handling ---


def test_create_product_and_validation(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    token = _get_csrf(client, "/products/new")

    # Valid product with empty price -> NULL (never zero)
    resp = client.post(
        "/products",
        data={
            "csrf_token": token,
            "product_code": "LKE-NEW-001",
            "product_name": "  SS Prep Table  ",
            "category": "Prep Tables",
            "product_type": "CUSTOM_MANUFACTURED",
            "sample_unit_price": "",
            "price_classification": "sample",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303

    with SessionLocal() as db:
        created = db.scalar(select(Product).where(Product.product_code == "LKE-NEW-001"))
        assert created is not None
        assert created.product_name == "SS Prep Table"
        assert created.sample_unit_price is None
        assert created.dimensions is None

    # Validation failures: missing name, missing code, negative price, invalid decimal
    bad1 = client.post(
        "/products",
        data={"csrf_token": token, "product_code": "", "product_name": "   ", "sample_unit_price": "-50"},
    )
    assert bad1.status_code == 422
    assert "Product code is required" in bad1.text
    assert "Product name is required" in bad1.text
    assert "cannot be negative" in bad1.text

    bad2 = client.post(
        "/products",
        data={"csrf_token": token, "product_code": "LKE-BAD-DEC", "product_name": "Test", "sample_unit_price": "abc"},
    )
    assert bad2.status_code == 422
    assert "valid decimal" in bad2.text.lower()


def test_duplicate_code_blocked_and_similar_name_warned(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        seed_sample_products(db)

    token = _get_csrf(client, "/products/new")

    # Duplicate product_code rejected
    dup_code = client.post(
        "/products",
        data={
            "csrf_token": token,
            "product_code": "LKE-DIN-006",
            "product_name": "Another Chair",
        },
    )
    assert dup_code.status_code == 422
    assert "already used" in dup_code.text

    # Similar name with different code triggers warning
    sim_name = client.post(
        "/products",
        data={
            "csrf_token": token,
            "product_code": "LKE-DIN-999",
            "product_name": "Chair",
        },
    )
    assert sim_name.status_code == 200
    assert "Similar Product Name Found" in sim_name.text

    # Confirming allows saving
    confirm = client.post(
        "/products",
        data={
            "csrf_token": token,
            "confirm_duplicate_name": "1",
            "product_code": "LKE-DIN-999",
            "product_name": "Chair",
        },
        follow_redirects=False,
    )
    assert confirm.status_code == 303


# --- D. Product Editing & Price Classification Safeguard ---


def test_edit_product_and_price_classification_safeguard(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        seed_sample_products(db)
        chair = db.scalar(select(Product).where(Product.product_code == "LKE-DIN-006"))
        assert chair is not None
        cid = chair.id
        orig_created = chair.created_at
        orig_updated = chair.updated_at

    time.sleep(0.02)
    token = _get_csrf(client, f"/products/{cid}/edit")

    # Attempting to silently switch sample price -> configured price is blocked with warning
    warn_resp = client.post(
        f"/products/{cid}/edit",
        data={
            "csrf_token": token,
            "product_code": "LKE-DIN-006",
            "product_name": "Chair",
            "category": "Dining Tables & Chairs",
            "product_type": "STANDARD_MANUFACTURED",
            "default_unit": "Nos",
            "sample_unit_price": "1950.00",
            "price_classification": "configured",
        },
    )
    assert warn_resp.status_code == 200
    assert "Price Classification Change Confirmation Required" in warn_resp.text

    # Confirming price classification change (and similar-name check since 'Chair' matches 'Round Chair Metal')
    ok_resp = client.post(
        f"/products/{cid}/edit",
        data={
            "csrf_token": token,
            "confirm_price_classification_change": "1",
            "confirm_duplicate_name": "1",
            "product_code": "LKE-DIN-006",
            "product_name": "Chair",
            "category": "Dining Tables & Chairs",
            "product_type": "STANDARD_MANUFACTURED",
            "default_unit": "Nos",
            "sample_unit_price": "1950.00",
            "price_classification": "configured",
        },
        follow_redirects=False,
    )
    assert ok_resp.status_code == 303

    with SessionLocal() as db:
        updated = db.get(Product, cid)
        assert updated is not None
        assert updated.id == cid
        assert updated.sample_unit_price == Decimal("1950.00")
        assert updated.is_sample_price is False
        assert updated.created_at == orig_created
        assert updated.updated_at >= orig_updated


# --- E. Activation / Deactivation & Historical Quotations ---


def test_product_soft_deactivation_preserves_quotation_items(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = client_and_db
    with SessionLocal() as db:
        seed_sample_products(db)
        prod = db.scalar(select(Product).where(Product.product_code == "LKE-DIN-001"))
        assert prod is not None
        cust = Customer(customer_name="Sample Hotel")
        db.add(cust)
        db.flush()
        q = Quotation(quotation_number="QT-2026-PROD-1", customer_id=cust.id)
        db.add(q)
        db.flush()
        rev = QuotationRevision(
            quotation_id=q.id,
            revision_number=1,
            quotation_date=date(2026, 12, 2),
            customer_name_snapshot=cust.customer_name,
        )
        db.add(rev)
        db.flush()
        db.add(
            QuotationItem(
                revision_id=rev.id,
                product_id=prod.id,
                serial_number=1,
                product_name_snapshot=prod.product_name,
                quantity=Decimal("1.00"),
                unit="Nos",
                unit_price=Decimal("18500.00"),
                line_amount=Decimal("18500.00"),
            )
        )
        db.commit()
        pid = prod.id

    token = _get_csrf(client, f"/products/{pid}")
    assert client.post(
        f"/products/{pid}/deactivate", data={"csrf_token": token}, follow_redirects=False
    ).status_code == 303

    with SessionLocal() as db:
        p = db.get(Product, pid)
        assert p is not None and p.is_active is False
        assert db.scalar(select(QuotationItem).where(QuotationItem.product_id == pid)) is not None

    assert client.post(
        f"/products/{pid}/activate", data={"csrf_token": token}, follow_redirects=False
    ).status_code == 303

    with SessionLocal() as db:
        p2 = db.get(Product, pid)
        assert p2 is not None and p2.is_active is True


# --- F. Security ---


def test_product_security_csrf_get_and_xss(
    client_and_db: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_db

    assert client.get("/products/1/deactivate").status_code == 405
    assert client.get("/products/1/activate").status_code == 405
    assert client.post("/products", data={"product_code": "X", "product_name": "Y"}).status_code == 403

    token = _get_csrf(client, "/products/new")
    resp = client.post(
        "/products",
        data={
            "csrf_token": token,
            "product_code": "LKE-XSS-1",
            "product_name": "<script>alert('xss')</script>",
            "description": "<img src=x onerror=alert(1)>",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "<script>alert('xss')</script>" not in resp.text
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in resp.text
