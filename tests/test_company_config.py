"""Tests for environment-backed company configuration and safe missing-config handling."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.company_config import CompanyConfigError, CompanyQuotationConfig, company_config
from app.config import BASE_DIR, load_env_file
from app.database import Base, get_db
from app.main import app
from app.models.customer import Customer
from app.schemas.quotation import QuotationFormSchema, QuotationItemInputSchema
from app.services.quotation_pdf_service import QuotationPDFService
from app.services.quotation_service import QuotationService


REQUIRED_ENV_KEYS = (
    "COMPANY_ADDRESS",
    "COMPANY_PHONES",
    "COMPANY_EMAIL",
    "COMPANY_SALES_EMAIL",
    "COMPANY_SALES_MOBILE",
    "BANK_ACCOUNT_NAME",
    "BANK_ACCOUNT_NUMBER",
    "BANK_NAME",
    "BANK_IFSC_CODE",
    "COMPANY_GSTIN",
)


def test_env_example_has_required_keys_and_no_real_secrets() -> None:
    env_example = BASE_DIR / ".env.example"
    assert env_example.is_file()
    content = env_example.read_text(encoding="utf-8")

    for key in REQUIRED_ENV_KEYS:
        assert f"{key}=" in content

    # Verify placeholder markers are used in .env.example
    assert "YOUR COMPANY NAME" in content
    assert "00000000000000" in content
    assert "00AAAAA0000A1Z0" in content
    assert "info@example.com" in content

    # If a local .env exists, ensure none of its sensitive values appear in .env.example
    local_env = BASE_DIR / ".env"
    if local_env.is_file():
        for raw_line in local_env.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key in REQUIRED_ENV_KEYS and val:
                assert val not in content


def test_load_env_file_parses_values_without_overriding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\n'
        'TEST_CFG_A="Alpha Street"\n'
        "TEST_CFG_B='Beta Value'\n"
        "export TEST_CFG_C=Gamma\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("TEST_CFG_A", raising=False)
    monkeypatch.delenv("TEST_CFG_B", raising=False)
    monkeypatch.setenv("TEST_CFG_C", "Existing")

    load_env_file(env_file)

    assert os_env("TEST_CFG_A") == "Alpha Street"
    assert os_env("TEST_CFG_B") == "Beta Value"
    assert os_env("TEST_CFG_C") == "Existing"


def os_env(key: str) -> str | None:
    import os

    return os.environ.get(key)


def test_company_config_loads_from_local_env() -> None:
    assert company_config.company_name == "LAXMI KITCHEN EQUIPMENTS"
    assert company_config.missing_required_fields() == []


def test_missing_config_blocks_preview_and_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    test_db = tmp_path / "test_cfg.db"
    engine = create_engine(
        f"sqlite:///{test_db.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestingSessionLocal() as db:
            cust = Customer(customer_name="Config Test Hotel", phone="9000000001")
            db.add(cust)
            db.commit()
            quotation = QuotationService.create_draft(
                db,
                QuotationFormSchema(
                    customer_id=cust.id,
                    quotation_date=date(2026, 12, 3),
                    items=[
                        QuotationItemInputSchema(
                            product_name_snapshot="Dining Table",
                            quantity=Decimal("1"),
                            unit_price=Decimal("1000.00"),
                        )
                    ],
                ),
            )
            db.commit()
            qid = quotation.id
            rev = QuotationService.get_latest_revision(quotation)
            assert rev is not None

            incomplete_cfg = CompanyQuotationConfig(
                company_address="",
                company_phones="",
                company_email="",
                sales_email="",
                sales_mobile="",
                bank_account_name="",
                bank_account_number="",
                bank_name="",
                bank_ifsc_code="",
                company_gstin="",
            )
            assert set(incomplete_cfg.missing_required_fields()) == set(REQUIRED_ENV_KEYS)

            with pytest.raises(CompanyConfigError):
                incomplete_cfg.validate_for_quotation_output()

            # Patch company_config in routes and pdf service to simulate missing .env
            monkeypatch.setattr("app.routes.quotation_routes.company_config", incomplete_cfg)
            monkeypatch.setattr("app.services.quotation_pdf_service.company_config", incomplete_cfg)
            rev.bank_details_snapshot = incomplete_cfg.bank_details_json()
            db.commit()

            with pytest.raises(CompanyConfigError):
                QuotationPDFService.generate_pdf(quotation, rev)

        client = TestClient(app)
        preview_resp = client.get(f"/quotations/{qid}/preview")
        assert preview_resp.status_code == 503
        assert "Company Configuration Incomplete" in preview_resp.text
        assert "BANK_ACCOUNT_NUMBER" in preview_resp.text

        pdf_resp = client.get(f"/quotations/{qid}/pdf")
        assert pdf_resp.status_code == 503
        assert "Company Configuration Incomplete" in pdf_resp.text
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
