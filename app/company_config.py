"""Centralized company quotation template configuration.

Non-sensitive display defaults remain in code, while sensitive company contact,
bank, and tax details are loaded from environment variables (or a local .env file).
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path

from app.config import BASE_DIR, load_env_file

# Ensure .env is loaded before instantiating company_config.
load_env_file()


class CompanyConfigError(ValueError):
    """Raised when required company contact, bank, or tax configuration is missing."""


@dataclass(frozen=True)
class CompanyQuotationConfig:
    """Company branding, contact, bank, and default template text."""

    company_name: str = "LAXMI KITCHEN EQUIPMENTS"
    company_address: str = field(
        default_factory=lambda: os.getenv("COMPANY_ADDRESS", "").strip()
    )
    company_phones: str = field(
        default_factory=lambda: os.getenv("COMPANY_PHONES", "").strip()
    )
    company_website: str = field(
        default_factory=lambda: os.getenv("COMPANY_WEBSITE", "www.laxmigroupindia.in").strip()
    )
    company_email: str = field(
        default_factory=lambda: os.getenv("COMPANY_EMAIL", "").strip()
    )
    sales_email: str = field(
        default_factory=lambda: os.getenv("COMPANY_SALES_EMAIL", "").strip()
    )
    sales_mobile: str = field(
        default_factory=lambda: os.getenv("COMPANY_SALES_MOBILE", "").strip()
    )

    # Optional branding image paths (if original assets are placed in app/static/images/)
    left_logo_path: Path = BASE_DIR / "app" / "static" / "images" / "laxmi_logo.png"
    iso_logo_path: Path = BASE_DIR / "app" / "static" / "images" / "iso_logo.png"

    # Quotation defaults
    default_subject: str = "QUOTATION FOR KITCHEN EQUIPMENT"
    default_validity_days: int = field(
        default_factory=lambda: int(os.getenv("QUOTATION_VALIDITY_DAYS", "10"))
    )
    default_gst_rate: str = field(
        default_factory=lambda: os.getenv("DEFAULT_GST_RATE", "18.00")
    )
    quotation_number_prefix: str = field(
        default_factory=lambda: os.getenv("QUOTATION_NUMBER_PREFIX", "QT")
    )

    # Configurable commercial parameters
    customized_delivery_days: int = field(
        default_factory=lambda: int(os.getenv("CUSTOMIZED_DELIVERY_DAYS", "15"))
    )
    bought_out_delivery_days: int = field(
        default_factory=lambda: int(os.getenv("BOUGHT_OUT_DELIVERY_DAYS", "15"))
    )
    cancellation_fee_percent: int = field(
        default_factory=lambda: int(os.getenv("CANCELLATION_FEE_PERCENT", "20"))
    )

    # Bank and tax details loaded from environment variables
    bank_account_name: str = field(
        default_factory=lambda: os.getenv("BANK_ACCOUNT_NAME", "").strip()
    )
    bank_account_number: str = field(
        default_factory=lambda: os.getenv("BANK_ACCOUNT_NUMBER", "").strip()
    )
    bank_name: str = field(
        default_factory=lambda: os.getenv("BANK_NAME", "").strip()
    )
    bank_ifsc_code: str = field(
        default_factory=lambda: os.getenv("BANK_IFSC_CODE", "").strip()
    )
    company_gstin: str = field(
        default_factory=lambda: os.getenv("COMPANY_GSTIN", "").strip()
    )

    @classmethod
    def from_env(cls) -> "CompanyQuotationConfig":
        """Build a fresh config instance from current environment variables."""
        return cls()

    def missing_required_fields(self, bank_data: dict[str, str] | None = None) -> list[str]:
        """Return missing environment variable names required for official quotation output."""
        missing: list[str] = []
        contact_checks = (
            ("COMPANY_ADDRESS", self.company_address),
            ("COMPANY_PHONES", self.company_phones),
            ("COMPANY_EMAIL", self.company_email),
            ("COMPANY_SALES_EMAIL", self.sales_email),
            ("COMPANY_SALES_MOBILE", self.sales_mobile),
        )
        for env_name, val in contact_checks:
            if not (val or "").strip():
                missing.append(env_name)

        effective_bank = bank_data if bank_data is not None else self.bank_details_dict()
        bank_checks = (
            ("BANK_ACCOUNT_NAME", effective_bank.get("account_name", "")),
            ("BANK_ACCOUNT_NUMBER", effective_bank.get("account_number", "")),
            ("BANK_NAME", effective_bank.get("bank_name", "")),
            ("BANK_IFSC_CODE", effective_bank.get("ifsc_code", "")),
            ("COMPANY_GSTIN", effective_bank.get("gstin", "")),
        )
        for env_name, val in bank_checks:
            if not (val or "").strip():
                missing.append(env_name)

        return missing

    def validate_for_quotation_output(self, bank_data: dict[str, str] | None = None) -> None:
        """Raise CompanyConfigError if required contact, bank, or tax details are missing."""
        missing = self.missing_required_fields(bank_data=bank_data)
        if missing:
            raise CompanyConfigError(
                "Quotation preview and PDF generation require complete company contact, bank, "
                f"and GSTIN configuration. Missing environment variable(s): {', '.join(missing)}. "
                "Copy .env.example to .env and configure these values locally."
            )

    def default_terms_text(self) -> str:
        return "\n".join(
            [
                "1. 100% advance payment at the time of PO.",
                f"2. Customized equipments will be delivered within {self.customized_delivery_days} days.",
                f"3. Bought out equipments will be delivered within {self.bought_out_delivery_days} days.",
                "4. Material Unloading In Buyer's Scope.",
                (
                    f"5. If any order or part of order is cancelled, {self.cancellation_fee_percent}% "
                    "payment shall be paid by the customer to LAXMI KITCHEN EQUIPMENT."
                ),
            ]
        )

    def default_material_specifications_text(self) -> str:
        return "\n".join(
            [
                "1. SS 304 Grade, top 16 gauge thickness sheet, under & overhead shelves 18 gauge thickness sheet. Internal support SS / MS angles.",
                "2. Side closing will be made up of SS 20 gauge sheet. Legs made of 40 x 40 mm SS square tube with teflon adjustable bullets.",
                "3. Rack shelves will be made of SS 18 Gauge.",
            ]
        )

    def default_warranty_text(self) -> str:
        return "\n".join(
            [
                "1. Refrigerator & Water Cooler Compressor - 12 months from the date of purchase.",
                "2. Digital Sub Zero Display - 6 months from the date of purchase.",
                "3. Motor - 6 months from date of purchase.",
                "4. 12 months warranty provided only on manufacturing defects, it does not include plastic, rubber & electric parts.",
                "5. If you do not use stabilizer for the electric equipment's , you won't get any guarantee or warranty.",
            ]
        )

    def bank_details_dict(self) -> dict[str, str]:
        return {
            "account_name": self.bank_account_name,
            "account_number": self.bank_account_number,
            "bank_name": self.bank_name,
            "ifsc_code": self.bank_ifsc_code,
            "gstin": self.company_gstin,
        }

    def bank_details_json(self) -> str:
        return json.dumps(self.bank_details_dict())


company_config = CompanyQuotationConfig()
