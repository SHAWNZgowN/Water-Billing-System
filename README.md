# Cortes WaterWorks Billing and Utility Management System (MVP V1)

A Django-based municipal water utility management and billing system designed for the Municipality of Cortes, Bohol, Philippines.

The system digitizes customer records, meter management, offline analog meter reading CSV imports, supervisor exception disposition, progressive tiered tariff calculation, cashier payment posting, derived account balances, and administrative reports with a full audit trail.

The versioned Plumber mobile API contract is published in [`docs/PLUMBER_API_CONTRACT.md`](docs/PLUMBER_API_CONTRACT.md), with the machine-readable artifact in [`docs/openapi.yaml`](docs/openapi.yaml) and capability status in [`docs/PLUMBER_MOBILE_API_AUDIT.md`](docs/PLUMBER_MOBILE_API_AUDIT.md).

---

## Table of Contents

- [Core Domain Invariants](#core-domain-invariants)
- [Role & Permission Matrix](#role--permission-matrix)
- [Prerequisites](#prerequisites)
- [Installation & Environment Setup](#installation--environment-setup)
- [Database Migrations](#database-migrations)
- [Staff User Creation & Provisioning](#staff-user-creation--provisioning)
- [Deterministic Demo Data Seeding](#deterministic-demo-data-seeding)
- [Admin Login & Navigation](#admin-login--navigation)
- [Mobile API Local Development Setup](#mobile-api-local-development-setup)
- [Full Monthly Billing Workflow](#full-monthly-billing-workflow)
- [Quality and Security Verification Gate](#quality-and-security-verification-gate)

---

## Core Domain Invariants

1. **Derived Balances**: An account's balance is dynamically derived from total billed amounts minus total posted payments (`total_billed - total_paid`). No mutable balance field exists in the database.
2. **Immutable Audit Trail**: Critical lifecycle events (`confirm_import`, `approve_reading`, `hold_reading`, `reject_reading`, `generate_bill`, `post_payment`) write immutable records to `AuditLog` capturing actor, action, timestamp, reason, and JSON snapshots. Ordinary staff cannot delete or edit audit logs.
3. **Immutability of Financial Records**: Posted `Payment` and issued `Bill` records cannot be deleted or silently modified by ordinary staff.
4. **Single Active Meter**: Each `WaterAccount` can have at most one active `Meter` at any time. Meter replacements preserve historical meters with inactive status and recorded retirement dates and reasons.
5. **Progressive Tiered Tariffs**: Progressive consumption calculations use Decimal arithmetic and are versioned with effective start and end dates. Tariffs used for billing are frozen in a JSON snapshot on each `Bill`.
6. **Strict Role Boundaries**: Administrative write permissions are strictly partitioned across Administrator, Supervisor, Billing Clerk, and Cashier groups.

---

## Role & Permission Matrix

| Functionality | Administrator | Supervisor | Billing Clerk | Cashier |
|---|:---:|:---:|:---:|:---:|
| **Master Data (Tariffs, Accounts, Meters)** | Add / Change | View only | View only | View only |
| **Upload Reading CSV Preview** | Yes | Yes | Denied (403) | Denied (403) |
| **Confirm Reading Batch** | Yes | Yes | Denied (403) | Denied (403) |
| **Review Readings (Approve/Hold/Reject)** | Yes | Yes | Denied (403) | Denied (403) |
| **Generate Monthly Bills** | Yes | Denied (403) | Yes | Denied (403) |
| **Post Official Payments** | Yes | Denied (403) | Denied (403) | Yes |
| **View Statements & Account History** | Yes | Yes | Yes | Yes |
| **Export CSV Reports** | Yes | Yes | Yes | Yes |
| **Delete Payments or Audit Logs** | Denied (403) | Denied (403) | Denied (403) | Denied (403) |

---

## Prerequisites

- **Python**: 3.13 or higher
- **Virtual Environment Tool**: `venv` or `virtualenv`
- **Git**

---

## Installation & Environment Setup

1. **Clone the repository**:
   ```bash
   git clone https://github.com/SHAWNZgowN/Water-Billing-System.git
   cd Water-Billing-System
   ```

2. **Create and activate a virtual environment**:
   - On Windows (PowerShell):
     ```powershell
     python -m venv venv
     .\venv\Scripts\Activate.ps1
     ```
   - On Linux / macOS:
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**:
   Create a local `.env` file based on `.env.example`:
   ```bash
   # .env
   DEBUG=True
   DJANGO_SECRET_KEY=local-dev-insecure-secret-key-change-in-production-12345
   ALLOWED_HOSTS=localhost,127.0.0.1,10.0.2.2
   ```

---

## Database Migrations

Apply all schema migrations to initialize SQLite:

```bash
python manage.py migrate
```

---

## Staff User Creation & Provisioning

1. **Provision staff groups idempotently**:
   ```bash
   python manage.py provision_groups
   ```
   This creates the 4 standard municipal groups:
   - `Administrator`
   - `Supervisor`
   - `Billing Clerk`
   - `Cashier`

2. **Create a superuser manually** (optional, for custom admin):
   ```bash
   python manage.py createsuperuser
   ```

---

## Deterministic Demo Data Seeding

Seed the database with reproducible sample data generated using only the Python standard library with a fixed random seed:

```bash
python manage.py seed_demo_data
```

You can optionally specify a custom seed:
```bash
python manage.py seed_demo_data --seed 42
```

### What `seed_demo_data` creates:

- **4 Demo Staff Users** (all with password `cortes2026demo!`):
  - `admin` (Administrator / Superuser)
  - `supervisor` (WaterWorks Supervisor)
  - `billing_clerk` (Billing Clerk)
  - `cashier` (Municipal Cashier)
- **3 Sample Tariffs** (clearly marked with `[SAMPLE DATA]` in names and descriptions):
  - `[SAMPLE DATA] Residential 2026`
  - `[SAMPLE DATA] Commercial 2026`
  - `[SAMPLE DATA] Institutional 2026`
- **100 Customers & Water Accounts**:
  - 80 Residential, 15 Commercial, 5 Institutional
  - Spread across barangays of Cortes, Bohol (Poblacion, De la Paz, Loreto, Salvador, etc.)
  - Demonstrates active, pending, and disconnected account statuses
- **100 Active Meters and 15 Retired Historical Meters**:
  - Demonstrates meter replacement with preserved account history
- **4 Billing Periods of Readings** (`2026-06` to `2026-09`):
  - Normal approved readings that become bills
  - Pending readings awaiting clerk disposition
  - Abnormal consumption reading (>50 m³) held from billing for inspection (Account `ACC-2026-0002`)
- **250+ Utility Bills**:
  - Issued from approved readings using versioned progressive bracket calculations
  - Held and rejected readings are excluded from billing
- **170+ Cashier Payments**:
  - Full settlements, partial payments with remaining balances, and unpaid bills demonstrating dynamic balance derivation
- **Sample Import Batch with Exceptions** (`demo_reading_import_exceptions.csv`):
  - Stored in `ReadingImportBatch` with previewed status
  - Contains valid, abnormal spike, duplicate, negative consumption, non-existent account, and mismatched meter row examples

---

## Admin Login & Navigation

1. **Start the local development server**:
   ```bash
   python manage.py runserver
   ```

2. **Open Django Jazzmin Admin in your browser**:
   ```
   http://127.0.0.1:8000/admin/
   ```

3. **Log in using any demo staff account**:
   - Administrator: `admin` / `cortes2026demo!`
   - Supervisor: `supervisor` / `cortes2026demo!`
   - Billing Clerk: `billing_clerk` / `cortes2026demo!`
   - Cashier: `cashier` / `cortes2026demo!`

---

## Mobile API Local Development Setup

`config/settings/development.py` allows `localhost`, `127.0.0.1`, and `10.0.2.2` (the Android emulator host alias) by default, and appends any comma-separated hosts from `ALLOWED_HOSTS`.

1. **Start Django listening on all network interfaces** so emulators and LAN devices can connect:
   - Android emulator only:
     ```bash
     python manage.py runserver 0.0.0.0:8000
     ```
   - Physical device on the same LAN (replace `192.168.1.50` with your machine's LAN IP):
     ```powershell
     $env:ALLOWED_HOSTS="192.168.1.50"
     python manage.py runserver 0.0.0.0:8000
     ```

2. **Configure the frontend `.env`** in `Water-Billing-System-Frontend`:
   - Android emulator:
     ```env
     EXPO_PUBLIC_API_URL=http://10.0.2.2:8000/api/v1
     ```
   - Physical device (use your development machine's LAN IP):
     ```env
     EXPO_PUBLIC_API_URL=http://192.168.1.50:8000/api/v1
     ```

---

## Full Monthly Billing Workflow

The system implements the core operational loop:

```
CSV Import → Batch Preview & Validation → Supervisor Review → Bill Generation → Payment Posting → History & Reports
```

### 1. Upload Meter Reading CSV (Supervisor)
- Log in as `supervisor` or `admin`.
- Navigate to **Reading Import Batches** → click **Upload Meter Reading CSV** (`/admin/billing/readingimportbatch/add/`).
- Upload a route CSV file containing headers:
  `account_number,meter_serial_number,billing_period,reading_date,current_reading,remarks`
- The system validates headers, account/meter linkage, non-negative values, duplicate rows, and flags abnormal usage against configurable thresholds.
- Displays an inline preview table categorizing rows into **Valid** and **Invalid** with error diagnostics.

### 2. Confirm Import Batch (Supervisor)
- From the batch preview screen, click **Confirm Import** (`/admin/billing/readingimportbatch/<id>/confirm/`).
- Only valid rows are transactionally converted into **Pending** `MeterReading` records.
- Invalid rows remain archived on the batch for auditability and CSV error export.
- Audit event `confirm_import` is logged.

### 3. Review and Disposition Readings (Supervisor)
- Navigate to **Meter Readings** (`/admin/billing/meterreading/`).
- Filter by billing period or abnormal status.
- Select pending readings and execute actions:
  - **Approve selected normal pending readings**: Moves normal pending readings to `Approved`.
  - **Hold selected readings for verification**: Places readings with abnormal consumption or leaks on `Held` status with notes.
  - **Reject selected readings**: Prompts for a mandatory rejection reason and transitions readings to `Rejected`.
- Audit events (`approve_reading`, `hold_reading`, `reject_reading`) are logged.

### 4. Generate Monthly Utility Bills (Billing Clerk)
- Log in as `billing_clerk` or `admin`.
- Navigate to **Bills** → click **Generate Monthly Utility Bills** (`/admin/billing/bill/generate/`).
- Select the billing period (e.g. `2026-09`).
- The system calculates tiered progressive charges for all `Approved` readings in that period:
  - Base fee + Tier 1 usage + Tier 2 usage + Tier 3 usage...
  - Creates idempotent `Bill` records with a frozen tariff calculation snapshot.
  - Held, pending, or rejected readings are automatically excluded from billing.
- Audit event `generate_bill` is logged.

### 5. Print Customer Statements
- On any bill detail or list view, click **Print Statement**.
- Opens a clean HTML document tailored for standard browser printing.

### 6. Post Payments (Cashier)
- Log in as `cashier` or `admin`.
- Navigate to **Payments** → click **Post Payment** (`/admin/billing/payment/post/`).
- Look up an account by account number or customer name to view its unpaid bills.
- Select a bill, specify the payment amount (partial or full), enter the municipal Official Receipt (OR) number, and submit.
- The bill atomically transitions:
  - `UNPAID` → `PARTIALLY_PAID` (if partial payment)
  - `PARTIALLY_PAID` / `UNPAID` → `PAID` (if balance reaches ₱0.00)
- The account's derived balance updates immediately.
- Click **Print Receipt** on the payment record for the official receipt format.
- Audit event `post_payment` is logged.

### 7. Account History and CSV Reports
- Navigate to **Water Accounts** → click **History** on any account (`/admin/billing/wateraccount/<id>/history/`) for a complete timeline of meters, readings, bills, and payments.
- Use built-in CSV export views and actions across Admin:
  - Monthly Billing Summary (`/admin/billing/bill/export/`)
  - Collections Report (`/admin/billing/payment/export/`)
  - Accounts with Outstanding Balances (`/admin/billing/wateraccount/export-outstanding/`)
  - Abnormal Consumption Readings (`/admin/billing/meterreading/export-abnormal/`)
  - Batch Results and Invalid Rows (`/admin/billing/readingimportbatch/<id>/export-invalid/`)

---

## Quality and Security Verification Gate

Run these verification commands to validate code formatting, migrations, system configuration, test coverage, and security:

### 1. Mobile API Contract Gate
```bash
python manage.py spectacular --file docs/openapi.yaml --validate
git diff --exit-code -- docs/openapi.yaml
pytest apps/billing/tests/test_api_contract.py
```
*Expected: Schema generates and validates, the committed contract does not drift, and all contract tests pass. CI runs the same checks in `.github/workflows/contract.yml`.*

### 2. Code Style & Formatting (Ruff)
```bash
ruff check .
ruff format --check .
```
*Expected: All checks passed, all files formatted.*

### 3. Django Migrations Integrity Check
```bash
python manage.py makemigrations --check --dry-run
```
*Expected: No changes detected.*

### 4. Django System Checks
```bash
python manage.py check
```
*Expected: System check identified no issues (0 silenced).*

### 5. Production Deployment Security Check
```bash
# Set required production environment variables
$env:DJANGO_SECRET_KEY="production-secret-key-with-at-least-fifty-characters-for-deployment-check"
$env:ALLOWED_HOSTS="localhost,127.0.0.1"
python manage.py check --deploy --settings=config.settings.production
```
*Expected: System check identified no issues (0 silenced).*

### 6. Automated Test Suite & Coverage Gate
```bash
pytest --cov=apps --cov-report=term-missing
```
*Expected: All tests pass, overall coverage >= 80% (baseline: 97%).*

### 7. Security Static Analysis (Bandit)
```bash
bandit -r apps config -x tests,*/tests/*
```
*Expected: No issues identified.*

### 8. Dependency Vulnerability Audit (pip-audit)
```bash
pip-audit
```
*Expected: No known vulnerabilities found. Audits the packages installed in the active environment (the project venv); `pip-audit -r requirements.txt` cannot parse range-style requirements.*