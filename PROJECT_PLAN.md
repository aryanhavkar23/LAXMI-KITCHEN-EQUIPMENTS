# Laxmi Quotation Management Prototype — Project Plan

## 1. Project Overview

**Company:** Laxmi Kitchen Equipments (Reference: https://www.laxmigroupindia.in/dining.php)  
**Project Name:** Laxmi Quotation Management Prototype  
**Purpose:** A temporary-data prototype to understand and validate the real-world quotation workflow (customers, products, custom pricing, calculations, PDF generation, and revisions) before building a production system.  
**Data Policy:** All customer data, contact details, prices, and unverified specifications in this prototype are fictional/sample data.

---

## 2. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Language | Python (3.14.4 detected; 3.11 also available if wheel compatibility issues arise) | Core backend language |
| Web Framework | FastAPI | HTTP routing, validation, dependency injection |
| Server | Uvicorn | ASGI web server |
| Templates | Jinja2 + HTML + CSS + Bootstrap 5 + Vanilla JS | Server-rendered UI with lightweight interactivity |
| Database | SQLite | Lightweight local relational database |
| ORM | SQLAlchemy (2.x) | Database models and safe ORM queries |
| Validation | Pydantic (v2) | Request/response and form schema validation |
| PDF Generation | ReportLab | Programmatic, multi-page quotation PDFs |
| Testing | Pytest (+ httpx for FastAPI TestClient) | Automated unit and integration tests |

---

## 3. Proposed Folder Structure

```text
laxmi_quotation_prototype/          (Workspace root: d:\Laxmi_Kitchen_Equipments)
│
├── app/
│   ├── __init__.py
│   ├── main.py                     # FastAPI app initialization, lifespan, static/template setup
│   ├── config.py                   # Prototype settings, tax/charge defaults, paths
│   ├── database.py                 # SQLAlchemy engine, SessionLocal, Base, get_db dependency
│   │
│   ├── models/                     # SQLAlchemy ORM models
│   │   ├── __init__.py
│   │   ├── customer.py
│   │   ├── product.py
│   │   ├── quotation.py
│   │   ├── quotation_item.py
│   │   ├── quotation_charge.py
│   │   ├── quotation_revision.py
│   │   └── custom_pricing.py
│   │
│   ├── schemas/                    # Pydantic validation schemas
│   │   ├── __init__.py
│   │   ├── customer.py
│   │   ├── product.py
│   │   └── quotation.py
│   │
│   ├── routes/                     # FastAPI route handlers (HTML + API)
│   │   ├── __init__.py
│   │   ├── dashboard.py
│   │   ├── customers.py
│   │   ├── products.py
│   │   └── quotations.py
│   │
│   ├── services/                   # Business logic isolated from routes
│   │   ├── __init__.py
│   │   ├── quotation_calculator.py # Centralized Decimal-based calculation engine
│   │   └── quotation_pdf.py        # ReportLab PDF generator
│   │
│   ├── templates/                  # Jinja2 HTML templates (created per phase)
│   └── static/                     # CSS, JS, placeholder images (created per phase)
│
├── scripts/
│   └── seed_data.py                # Idempotent database initialization & sample seeding
│
├── tests/                          # Pytest test suite (created per phase)
├── generated_quotations/           # Controlled local output folder for generated PDFs
├── requirements.txt
├── .gitignore
├── README.md
├── PROJECT_PLAN.md
└── PROJECT_STATUS.md
```

*Note:* Folders like `templates/`, `static/`, `tests/`, and `scripts/` will be populated incrementally as their respective phases are implemented—no empty placeholder files will be created prematurely.

---

## 4. Architecture Overview

We will use a **modular monolithic architecture**:
1. **Presentation Layer (Routes + Jinja2 + Bootstrap 5):** Handles HTTP requests, renders HTML pages, and uses minimal JavaScript only for dynamic form interactions (e.g., adding/removing quotation line items, live preview hints). The backend always remains the source of truth.
2. **Validation Layer (Pydantic):** Validates incoming form/JSON payloads before any database write.
3. **Service Layer (`services/`):**
   - `quotation_calculator.py`: Single source of truth for all monetary math using Python `Decimal`. Both the UI preview and the PDF generator call this exact same service so totals can never drift.
   - `quotation_pdf.py`: Generates formatted, multi-page PDFs with a `SAMPLE / NOT FOR COMMERCIAL USE` watermark and stores them safely in `generated_quotations/` with path-traversal protection.
4. **Data Access Layer (SQLAlchemy + SQLite):** Enforces relational integrity, `Numeric(12, 2)` precision for money, timestamps, and soft-deactivation/archival instead of destructive deletes.

---

## 5. Database Design Proposal

### Entities & Relationships

1. **`Customer` (`customers`)**
   - `id` (PK), `customer_name` (required, indexed), `contact_person`, `phone`, `email`, `billing_address`, `delivery_address`, `gstin` (optional), `notes`, `is_active` (default `True`), `created_at`, `updated_at`.
   - *Design note:* Deactivated via `is_active = False` rather than deleted, preserving historical quotation links.

2. **`Product` (`products`)**
   - `id` (PK), `product_name` (required, unique/indexed), `category`, `description`, `product_type` (Standard, Configurable, Custom, Bought-out, Service/Charge), `material`, `material_grade`, `dimensions`, `sheet_thickness`, `unit`, `sample_price` (`Numeric(12, 2)`), `is_sample_price` (bool, default `True`), `tax_category`, `warranty_info`, `source_reference`, `is_active`, `created_at`, `updated_at`.
   - *Design note:* Stores the 12 Dining Tables & Chairs products from the official website with `"Not specified"` where details are absent and clear flags for sample values.

3. **`Quotation` (`quotations`)**
   - `id` (PK), `quotation_number` (unique, indexed, e.g., `QT-2026-001`), `customer_id` (FK -> `customers.id`), `current_revision_number` (int), `status` (`Draft`, `Sent`, `Accepted`, `Rejected`, `Expired`), `created_at`, `updated_at`.
   - *Design note:* Acts as the stable parent identity for a quotation across all its revisions.

4. **`QuotationRevision` (`quotation_revisions`)**
   - `id` (PK), `quotation_id` (FK -> `quotations.id`), `revision_number` (int, unique per quotation), `quotation_date`, `prepared_by`, `validity_days`, `delivery_location`, `reference_notes`, `discount_type` (`none`/`percent`/`fixed`), `discount_value` (`Numeric(12, 2)`), `tax_rate_percent` (`Numeric(5, 2)`), `subtotal`, `charges_total`, `discount_amount`, `taxable_amount`, `tax_amount`, `grand_total` (all `Numeric(12, 2)`), `pdf_filename`, `is_latest` (bool), `created_at`.
   - *Design note:* Separating `Quotation` and `QuotationRevision` ensures that creating Revision 2 preserves Revision 1's exact header, items, charges, and totals untouched.

5. **`QuotationItem` (`quotation_items`)**
   - `id` (PK), `revision_id` (FK -> `quotation_revisions.id`), `product_id` (FK -> `products.id`, nullable for ad-hoc items), `sr_no`, `product_name_snapshot`, `description`, `dimensions`, `material_grade`, `sheet_thickness`, `quantity` (`Numeric(10, 2)`), `unit`, `unit_price` (`Numeric(12, 2)`), `line_amount` (`Numeric(12, 2)`), `is_custom_priced` (bool).
   - *Design note:* Snapshots product name/specs at quote time so later edits to the product catalog do not alter past quotations.

6. **`QuotationCharge` (`quotation_charges`)**
   - `id` (PK), `revision_id` (FK -> `quotation_revisions.id`), `charge_type` (`Packing`, `Transportation`, `Installation`, `Other`), `description`, `amount` (`Numeric(12, 2)`), `is_taxable` (bool).
   - *Design note:* Keeping additional charges in a dedicated table avoids rigid columns and lets each charge have its own taxability flag.

7. **`CustomPricingDetail` (`custom_pricing_details`)**
   - `id` (PK), `quotation_item_id` (FK -> `quotation_items.id`, unique 1-to-1), plus fields for the 11 owner-identified factors (material cost, dimensions, sheet thickness, labour/fabrication, previous similar product prices, accessories/components, transportation, welding/finishing, installation, profit margin, stainless steel grade), `notes`, `manual_final_price` (`Numeric(12, 2)`), `estimator_name`, `approval_status` (`Pending`, `Approved`), `created_at`, `updated_at`.
   - *Design note:* Separated from `QuotationItem` because standard products do not need these 11+ fields. No automatic pricing formula is applied; `manual_final_price` is entered/edited by the user.

---

## 6. Unresolved Business Assumptions (Marked as Prototype Defaults)

Before production, the company must confirm these rules. In the prototype, they will be configurable and clearly labeled as **Prototype Assumptions**:
1. **GST Rate & Applicability:** We will not hardcode 18% GST. Tax rates will be configurable per quotation/item category.
2. **Taxability of Additional Charges:** Whether Packing, Transportation, and Installation are taxable will be selectable via an `is_taxable` flag per charge.
3. **Discount Application Order:** Prototype default will apply discount *before* GST (configurable/documented in `quotation_calculator.py`).
4. **Rounding Policy:** Prototype default will use `ROUND_HALF_UP` to 2 decimal places (`0.01`).
5. **Quotation Numbering Format:** Prototype default `QT-YYYY-NNN` (e.g., `QT-2026-001`).
6. **Terms & Conditions:** Payment terms, delivery schedule, and warranty text on the PDF will be configurable template fields labeled as sample examples.
7. **Custom Pricing Approval:** Prototype includes a sample `estimator_name` and `approval_status` field without user login/RBAC.

---

## 7. Implementation Roadmap (Phase Checklist)

- [x] **Phase 0:** Workspace inspection and planning
- [ ] **Phase 1:** Environment and project setup (venv, dependencies, FastAPI, SQLite/SQLAlchemy, `/health`)
- [ ] **Phase 2:** Database models (`Customer`, `Product`) and repeatable sample product catalogue (12 products)
- [ ] **Phase 3:** Customer management (CRUD, validation, search, UI, sample customers)
- [ ] **Phase 4:** Product management UI (CRUD, filters by category/type, sample price editing)
- [ ] **Phase 5:** Quotation creation (header, multi-item, unique numbering, draft saving)
- [ ] **Phase 6:** Custom product pricing (11 factors, manual final price, estimator approval)
- [ ] **Phase 7:** Quotation calculation engine (`Decimal` service + comprehensive Pytest suite)
- [ ] **Phase 8:** PDF generation (ReportLab multi-page PDF + visual verification)
- [ ] **Phase 9:** Quotation history and revisions (search/filter, status changes, revision snapshots)
- [ ] **Phase 10:** Dashboard and application integration (live DB metrics, UI polish)
- [ ] **Phase 11:** End-to-end testing, edge cases, and final review
