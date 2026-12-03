# Laxmi Kitchen Equipments — Quotation Management Prototype

A temporary-data prototype built with FastAPI, SQLAlchemy 2.x, and SQLite to validate the quotation workflow for **Laxmi Kitchen Equipments** before developing a production system.

> **Disclaimer:** All customer data, contact details, prices, and unverified specifications in this prototype are fictional/sample data.

---

## Prerequisites

- **OS:** Windows (PowerShell)
- **Python:** Python 3.14.4 (or Python 3.11+)

---

## Setup & Installation (Windows PowerShell)

1. **Create a virtual environment:**

   ```powershell
   python -m venv .venv
   ```

2. **Activate the virtual environment:**

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies:**

   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure local environment variables:**

   Copy `.env.example` to `.env` and fill in your company contact, bank, and GSTIN details locally (never commit `.env` to Git):

   ```powershell
   Copy-Item .env.example .env
   ```

   Required variables in `.env` for quotation previews and PDF generation:
   - `COMPANY_ADDRESS`: Company street address
   - `COMPANY_PHONES`: Company telephone/contact numbers
   - `COMPANY_EMAIL`: Primary inquiry email address
   - `COMPANY_SALES_EMAIL`: Sales contact email address
   - `COMPANY_SALES_MOBILE`: Sales contact mobile number
   - `BANK_ACCOUNT_NAME`: Bank account holder name
   - `BANK_ACCOUNT_NUMBER`: Bank account number
   - `BANK_NAME`: Bank name
   - `BANK_IFSC_CODE`: Bank IFSC code
   - `COMPANY_GSTIN`: Company GSTIN

   > If any required contact, bank, or GSTIN variable is missing, quotation HTML previews and PDF generation will stop with an HTTP `503` configuration error instead of generating an incomplete document.

---

## Running the Application

Start the FastAPI development server with Uvicorn:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- **Root endpoint:** `http://127.0.0.1:8000/`
- **Health check endpoint:** `http://127.0.0.1:8000/health`
- **Interactive API docs:** `http://127.0.0.1:8000/docs`

### Optional Environment Variables

- `DATABASE_URL`: Override the default SQLite database (`sqlite:///.../laxmi_prototype.db`).
- `SQL_ECHO`: Set to `true` to log SQL statements (default: `false`).
- `COMPANY_WEBSITE`: Override public website URL (default: `www.laxmigroupindia.in`).
- `QUOTATION_VALIDITY_DAYS`, `DEFAULT_GST_RATE`, `QUOTATION_NUMBER_PREFIX`, `CUSTOMIZED_DELIVERY_DAYS`, `BOUGHT_OUT_DELIVERY_DAYS`, `CANCELLATION_FEE_PERCENT`: Optional quotation template defaults.

---

## Running Tests

Run the automated test suite with Pytest:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

---

## Database, Migrations & Sample Data

### Database Models (`app/models/`)
The SQLite schema (`laxmi_prototype.db`) is managed with SQLAlchemy 2.x and Alembic, and consists of 7 core tables:
1. **`customers`**: Customer contact details, optional GSTIN, soft deactivation (`is_active`).
2. **`products`**: Product catalogue with product types, optional specs, and `sample_unit_price` (`is_sample_price` flag).
3. **`quotations`**: Parent quotation identity (`quotation_number`, `status`, `customer_id`).
4. **`quotation_revisions`**: Immutable historical revision snapshots (`revision_number`, `Decimal` totals, terms, `is_latest`).
5. **`quotation_items`**: Line items with snapshotted product details (`quantity`, `unit_price`, `line_amount`).
6. **`quotation_charges`**: Additional charges (`PACKING`, `TRANSPORTATION`, `INSTALLATION`, `OTHER`) with per-charge `is_taxable`.
7. **`custom_pricing_details`**: 11 owner-confirmed custom pricing inputs, `manual_final_price`, and sample estimator approval fields.

### Running Alembic Migrations

Apply all migrations to the local SQLite database:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Check current migration revision:

```powershell
.\.venv\Scripts\python.exe -m alembic current
```

### Seeding Sample Products

Seed the 12 official website product names (from `https://www.laxmigroupindia.in/dining.php`) with clearly marked fictional prototype sample prices:

```powershell
.\.venv\Scripts\python.exe -m app.services.seed_data
```

The seed script is idempotent—re-running it skips existing products and preserves any manual edits.

### Seeding Sample Customers (Fictional UI Test Data)

Seed 5 clearly fictional Indian customer records for testing the Customer Management UI:

```powershell
.\.venv\Scripts\python.exe -m app.services.seed_customers
```

---

## Customer Management Module

- **List, Search & Filter:** `GET /customers` (supports `?q=`, `?status=active|inactive|all`, `?page=`, `?page_size=10|25|50`)
- **Add Customer:** `GET /customers/new`, `POST /customers`
- **Customer Details:** `GET /customers/{id}`
- **Edit Customer:** `GET /customers/{id}/edit`, `POST /customers/{id}/edit`
- **Soft Deactivate / Reactivate:** `POST /customers/{id}/deactivate`, `POST /customers/{id}/activate`

### Current Security & Prototype Limitations
- **No Authentication / RBAC:** Authentication and role-based access control are not yet implemented.
- **CSRF Protection:** HTML form submissions use a lightweight Double-Submit Cookie CSRF token (`laxmi_csrf`).
- **Duplicate Checking:** Checks normalized GSTIN, exact phone, and case-insensitive substring name matches, showing a confirmation warning rather than blocking distinct records.

---

## Product Management Module

- **List, Search & Filter:** `GET /products` (supports `?q=`, `?status=active|inactive|all`, `?category=`, `?product_type=`, `?page=`, `?page_size=10|25|50`)
- **Add Product:** `GET /products/new`, `POST /products`
- **Product Details:** `GET /products/{id}`
- **Edit Product:** `GET /products/{id}/edit`, `POST /products/{id}/edit`
- **Soft Deactivate / Reactivate:** `POST /products/{id}/deactivate`, `POST /products/{id}/activate`

### Product Validation & Price Classification
- `product_code` (max 64 chars) and `product_name` (max 255 chars) are required and trimmed; duplicate product codes are rejected.
- `sample_unit_price` is parsed using Python `Decimal` (never `float`); empty prices remain `NULL` (`Price Not Configured`) and are never converted to `0`.
- Sample prices are labeled **`Sample Price — Prototype Only`**; switching a sample price to `Configured Price` requires explicit confirmation and still requires company owner verification.

---

## Quotation Management Module (Phase 5)

- **List & Search Quotations:** `GET /quotations` (supports `?q=`, `?status=`, `?page=`, `?page_size=10|25|50`)
- **Create Draft Quotation:** `GET /quotations/new`, `POST /quotations`
- **View Quotation Details:** `GET /quotations/{id}`
- **Edit Draft Quotation:** `GET /quotations/{id}/edit`, `POST /quotations/{id}/edit` (blocked for non-draft/issued quotations)
- **Official-Format Preview:** `GET /quotations/{id}/preview`
- **Download Official-Format PDF:** `GET /quotations/{id}/pdf`

### Company & Quotation Configuration (`app/company_config.py`)
Company address, phone numbers, website, email, bank details, validity days (`10`), GST default (`18.00%`), delivery/cancellation terms, material specifications, and warranty text are centralized in `app/company_config.py` and snapshotted onto each `QuotationRevision`.

---

## Custom Product Pricing Module (Phase 6)

- **Pricing Worksheet:** `GET /quotations/{quotation_id}/items/{item_id}/pricing`
- **Save In Progress:** `POST /quotations/{quotation_id}/items/{item_id}/pricing`
- **Submit for Approval:** `POST /quotations/{quotation_id}/items/{item_id}/pricing/submit`
- **Pricing History:** `GET /quotations/{quotation_id}/items/{item_id}/pricing/history`
- **Pending Review Queue:** `GET /pricing/reviews`
- **Review Submission:** `GET /pricing/reviews/{pricing_id}`
- **Approve / Reject / Return:** `POST /pricing/reviews/{pricing_id}/approve`, `.../reject`, `.../return`

### Key Rules
- Captures all 11 owner-confirmed pricing factors + structured multi-entry components (`MATERIAL`, `LABOUR`, `ACCESSORY`, `WELDING_FINISHING`).
- **No automatic selling price formula:** `manual_final_price` is entered manually by the estimator and never derived from the factors.
- Unknown costs remain `NULL` (`Not Provided`) and are never converted to `0`.
- Workflow: `NOT_STARTED -> IN_PROGRESS -> PENDING_APPROVAL -> APPROVED / REJECTED`.
- Estimator and reviewer names are manually entered in this single-user prototype (authentication and RBAC are not yet implemented).

---

## Centralized Quotation Calculation Engine (Phase 7)

All quotation calculations (creation, draft editing, custom pricing approval, HTML preview, and PDF generation) route through `app/services/quotation_calculation_service.py`:
- **Decimal-Only Arithmetic:** Uses `decimal.Decimal` throughout (`NaN`, `Infinity`, and invalid negative inputs are rejected).
- **Configurable Rules (`app/schemas/calculation.py`):** Supports `GSTMode` (`NOT_CONFIGURED`, `EXCLUSIVE`, `INCLUSIVE`), `ChargeMode` (`NOT_CONFIGURED`, `MANUAL_ONLY`, `PERCENTAGE_OF_SUBTOTAL`), `DiscountMode` (`NONE`, `FIXED_AMOUNT`, `PERCENTAGE`), and `RoundingMode` (`ROUND_HALF_UP`, `ROUND_HALF_EVEN`, `ROUND_DOWN`).
- **Financial Verification:** `financial_verified` remains `False` while any required business rule is `NOT_CONFIGURED` or `CONFIGURED_UNVERIFIED`.
- **Calculation Snapshots:** Each `QuotationRevision` stores an immutable `calculation_snapshot_json` alongside its calculated `Numeric(14, 2)` totals.
- **Double-Counting Prevention:** Warns when a custom item has `transportation_included=True` or `installation_included=True` and a separate quotation charge is also entered.

---

## Quotation Lifecycle, Revisions, Comparison & Audit Trail (Phase 8)

- **Quotation History & Timeline:** `GET /quotations/{id}/history`
- **Historical Revision Snapshot:** `GET /quotations/{id}/revisions/{revision_id}`
- **Historical Revision PDF:** `GET /quotations/{id}/revisions/{revision_id}/pdf`
- **Compare Two Revisions:** `GET /quotations/{id}/compare?from_revision=1&to_revision=2`
- **Create New Revision:** `POST /quotations/{id}/revisions`
- **Lifecycle Transitions (`POST` with CSRF):**
  - `POST /quotations/{id}/submit` (`DRAFT -> PENDING_APPROVAL`)
  - `POST /quotations/{id}/approve` (`PENDING_APPROVAL -> APPROVED`)
  - `POST /quotations/{id}/reject` (`PENDING_APPROVAL -> REJECTED`, requires reason)
  - `POST /quotations/{id}/mark-sent` (`APPROVED -> SENT`, requires sender name)
  - `POST /quotations/{id}/record-acceptance` (`SENT -> ACCEPTED`, requires evidence/source & notes — manually recorded in prototype)
  - `POST /quotations/{id}/cancel` (`DRAFT/PENDING_APPROVAL/APPROVED/SENT -> CANCELLED`, requires reason)

### Audit Trail & Security Limitations
- All status transitions and key actions (`QUOTATION_CREATED`, `REVISION_CREATED`, `REVISION_EDITED`, etc.) are recorded append-only in `quotation_audit_events`.
- Authentication and RBAC are not implemented yet; `actor_name` is manually entered and `actor_id` remains `NULL`.

---

## Operational Dashboard (Phase 9)

- **Route:** `GET /dashboard`
- **Database-Driven Metrics:** Uses SQLAlchemy aggregate queries (`COUNT`, `GROUP BY`, `LIMIT`) for parent quotation status counts, total revisions, active customers/products, pending approval quotations, recent audit events, and custom pricing workflow counts.
- **Timezone:** Converts stored UTC timestamps to `Asia/Kolkata` (`IST`) for display (with `UTC+05:30` fallback when `tzdata` is absent).
- **Financial Restriction:** Omits unverified revenue, profit, and tax aggregates until business rules are confirmed by the owner.
