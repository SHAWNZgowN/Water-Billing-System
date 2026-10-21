# Cortes WaterWorks Billing and Utility Management System
## Minimum Viable Product (MVP) — Software Requirements Specification

**Location:** Municipality of Cortes, Bohol, Philippines  
**Scope:** MVP for analog-meter water billing, collection, customer records, and basic field operations

---

## 1. Purpose

The system will digitize the core waterworks workflow while continuing to support ordinary analog water meters and printable documents. It is designed for a manual/semi-manual municipal environment and should reduce duplicate encoding, billing errors, lost records, delayed processing, and weak visibility into collections and field operations.

This MVP is based on limited public information about Cortes WaterWorks. Internal municipal procedures, exact tariffs, forms, and current software usage should be validated with WaterWorks and Treasury staff before production deployment.

---

## 2. MVP Goal

Digitize this workflow:

**Customer/Connection → Meter Reading → Validation → Billing → Bill/Statement → Payment → Receipt Record → Balance/History → Reports**

The analog meter remains physical. The software digitizes the records and processes surrounding it.

---

## 3. MVP Roles

| Role | Responsibilities |
|---|---|
| **System Administrator** | User accounts, roles, configuration, tariffs, system settings, backups, audit access |
| **WaterWorks Supervisor** | Assign routes, review readings, resolve exceptions, approve operational actions, monitor KPIs |
| **Meter Reader** | View assigned accounts, enter analog meter readings, capture meter photos, record meter condition/issues |
| **Billing Clerk** | Validate readings, generate bills, review exceptions, create/submit billing adjustments |
| **Cashier / Treasurer** | Search accounts, receive payments, record payment and official receipt information, reconcile collections |
| **Customer Service Staff** | View account information, answer billing inquiries, create complaints/disputes |
| **Maintenance Staff** | Handle meter/connection problems and basic work orders |
| **Management / Auditor** | View reports, summaries, history, and audit logs |

For a small LGU, multiple responsibilities may initially be assigned to the same employee, but permissions should remain separate in the software.

---

## 4. MVP Functional Scope

### 4.1 User and Role Management

**FR-001** The system shall allow an administrator to create, deactivate, and manage user accounts.

**FR-002** The system shall assign one or more predefined roles to each user.

**FR-003** The system shall restrict functions according to role permissions.

**FR-004** The system shall log important user actions.

---

### 4.2 Customer and Account Management

**FR-005** The system shall maintain a unique water account number.

**FR-006** The system shall store customer information including name, address, barangay, contact information, classification, and account status.

**FR-007** The system shall maintain account status such as:

- Active
- Pending
- Delinquent
- Disconnected
- Closed

**FR-008** The system shall retain historical billing and payment records even when customer information changes.

**FR-009** The system shall allow staff to search by account number, customer name, meter number, or address.

---

### 4.3 Meter Management

**FR-010** The system shall maintain a unique meter record for each service connection.

**FR-011** The system shall record meter serial number, meter size, installation date, initial reading, status, and linked account.

**FR-012** The system shall support meter replacement without deleting the account's historical records.

**FR-013** The system shall retain meter reading history.

---

### 4.4 Route Management

**FR-014** The supervisor shall be able to organize accounts into barangay/zone/route groupings.

**FR-015** The supervisor shall assign meter-reading routes to meter readers.

**FR-016** A meter reader shall see only assigned or authorized accounts/routes.

---

### 4.5 Analog Meter Reading

**FR-017** The meter reader shall be able to open an assigned account from a mobile-friendly interface.

**FR-018** The system shall display the previous validated meter reading.

**FR-019** The meter reader shall enter the current analog meter reading.

**FR-020** The system shall automatically calculate consumption:

`Consumption = Current Reading - Previous Reading`

**FR-021** The system shall prevent or flag negative consumption.

**FR-022** The system shall optionally capture a meter photograph as evidence.

**FR-023** The system shall record reading date/time and meter reader identity.

**FR-024** The system shall allow field remarks and meter-condition selections.

Suggested conditions:

- Normal
- Damaged
- Leaking
- Inaccessible
- Suspected tampering
- Other

**FR-025** The mobile workflow should support offline data entry and later synchronization where practical.

---

### 4.6 Reading Validation and Exceptions

**FR-026** The system shall flag unusually high or low consumption based on configurable thresholds.

**FR-027** The system shall identify invalid/negative readings.

**FR-028** The system shall allow a supervisor to mark a reading as:

- Valid
- For verification
- Re-read required
- Held from billing

**FR-029** The system shall retain the original field reading and evidence when a reading is rechecked.

**FR-030** The system shall show reading history to authorized staff for comparison.

---

### 4.7 Billing Engine

**FR-031** The system shall generate bills from approved meter readings.

**FR-032** The system shall support configurable customer/service classifications.

**FR-033** The system shall support configurable water tariff brackets.

**FR-034** The system shall support authorized penalties, previous balances, credits, and other configured charges.

**FR-035** The system shall calculate the amount due automatically.

**FR-036** Tariff values and billing rules shall not be hard-coded in application logic.

**FR-037** The system shall generate a unique billing record for each billing period.

**FR-038** The system shall generate a printable statement/bill.

---

### 4.8 Billing Adjustments

**FR-039** The system shall allow authorized staff to request or create an adjustment.

**FR-040** Adjustments shall require a reason.

**FR-041** Where required by policy, adjustments shall require supervisor approval.

**FR-042** The original bill shall never be silently overwritten.

**FR-043** The system shall maintain an adjustment history containing original amount, adjustment amount, reason, user, approver, and date/time.

---

### 4.9 Payment and Collection

**FR-044** The cashier shall be able to retrieve a customer's outstanding balance.

**FR-045** The cashier shall be able to record payments against a specific bill/account.

**FR-046** The system shall support partial and full payment where allowed by municipal policy.

**FR-047** The system shall record official receipt/reference information.

**FR-048** The system shall update the outstanding balance after a successful payment posting.

**FR-049** The system shall retain payment history.

**FR-050** The system shall produce daily collection summaries.

---

### 4.10 Delinquency

**FR-051** The system shall identify overdue accounts based on configured due dates/rules.

**FR-052** The system shall display aging information for unpaid balances.

**FR-053** The system shall support statuses such as overdue, for disconnection, and disconnected.

---

### 4.11 Customer Complaints / Billing Disputes

**FR-054** Customer service staff shall be able to create a complaint/dispute record.

**FR-055** A complaint shall identify the account, issue type, description, date, and status.

**FR-056** Authorized staff shall be able to view current and historical readings and billing records while investigating a dispute.

**FR-057** A dispute may result in a re-reading request, work order, adjustment request, or closure.

---

### 4.12 Basic Work Orders

The MVP should support a lightweight work-order feature rather than a full maintenance management system.

**FR-058** Authorized staff shall be able to create a work order linked to an account.

**FR-059** Work orders shall support issue types such as leak, damaged meter, meter verification, disconnection, or reconnection.

**FR-060** Work orders shall have status values such as Open, Assigned, In Progress, Completed, and Cancelled.

**FR-061** Maintenance staff shall be able to record remarks and completion details.

---

### 4.13 Reports

**FR-062** The system shall generate a monthly billing summary.

**FR-063** The system shall generate daily and monthly collection reports.

**FR-064** The system shall generate outstanding/aging reports.

**FR-065** The system shall generate meter-reading completion reports.

**FR-066** The system shall generate abnormal-consumption reports.

**FR-067** The system shall generate account/customer summaries.

**FR-068** The system shall support printable/exportable reports.

---

### 4.14 Audit Trail

**FR-069** The system shall log important create, update, approval, billing, adjustment, and payment actions.

At minimum an audit event should contain:

- User
- Action
- Record affected
- Old value where applicable
- New value where applicable
- Date/time
- Reason/comment where required

---

# 5. End-to-End MVP Workflow

## Step 1 — Administrator

Configure users, roles, barangays/routes, account classifications, billing cycle, and approved tariff/rules.

## Step 2 — Supervisor

Assign accounts/routes to meter readers.

## Step 3 — Meter Reader

Visit the analog meter, enter current reading, optionally capture a photo, record condition/remarks, and submit the reading.

## Step 4 — System

Calculate consumption and automatically check for invalid or abnormal values.

## Step 5 — Supervisor

Review exceptions and approve, hold, or request rereading.

## Step 6 — Billing Clerk

Generate bills for approved readings using configured tariff rules.

## Step 7 — Customer Service

Answer inquiries using the customer's billing, reading, and payment history.

## Step 8 — Cashier/Treasurer

Search account, verify amount due, record payment, record official receipt/reference, and post payment.

## Step 9 — System

Update the customer balance and payment history.

## Step 10 — Supervisor/Management

Review collection, billing, delinquency, field, and exception reports.

---

# 6. Core Data Model

The MVP should contain at least these main entities:

```text
User
Role
Customer
WaterAccount
Meter
MeterReading
BillingRecord
BillingAdjustment
Payment
OfficialReceipt
Complaint
WorkOrder
Tariff
Route
AuditLog
```

### Key relationships

```text
Customer
   1
   │
   └──< WaterAccount
            │
            ├──< Meter
            ├──< MeterReading
            ├──< BillingRecord
            │       └──< BillingAdjustment
            ├──< Payment
            ├──< Complaint
            └──< WorkOrder
```

---

# 7. Minimum Screens

## Administrator

- Login
- Dashboard
- Users
- Roles/permissions
- Tariff/settings
- Reference data
- Audit logs

## Supervisor

- Dashboard
- Reading progress
- Route management
- Reading exceptions
- Account lookup
- Billing status
- Work orders
- Reports

## Meter Reader

- Assigned route
- Account list
- Account details
- Enter reading
- Meter photo
- Meter condition
- Offline/sync status

## Billing Clerk

- Billing dashboard
- Reading validation
- Exception queue
- Generate bills
- Billing history
- Adjustment requests
- Print statements

## Cashier/Treasurer

- Account search
- Outstanding balance
- Payment entry
- Official receipt/reference entry
- Payment history
- Daily collection report

## Customer Service

- Account search
- Billing history
- Meter reading history
- Payment history
- Complaint creation/status

## Maintenance

- Work-order queue
- Work-order details
- Field completion form

## Management/Auditor

- Management dashboard
- Billing report
- Collection report
- Outstanding/aging report
- Reading performance
- Audit report

---

# 8. Important Business Rules

1. A meter reading must be associated with an account and meter.
2. A current reading lower than the previous reading must be rejected or flagged.
3. A bill should normally be created only from a validated reading.
4. Billing adjustments must be traceable and must not erase the original transaction.
5. A payment must reference the account and, where applicable, the bill being settled.
6. Official receipt/reference information must be recorded according to municipal procedure.
7. Customer accounts must retain historical transactions even after a customer name, meter, or address changes.
8. Tariffs must be configurable and versioned so historical bills remain reproducible.
9. Staff should only see functions and records permitted by their role.
10. Significant financial and operational changes must be auditable.

---

# 9. Non-Functional Requirements

## Security

- Password-protected accounts
- Role-based access control
- HTTPS for network communication
- Secure password storage
- Audit logging

## Reliability

- Daily database backup
- Recovery procedure
- Transaction-safe billing/payment posting

## Offline Field Operation

The meter-reading interface should remain usable when mobile connectivity is unavailable. Records should synchronize later without creating duplicates.

## Usability

The meter-reading flow should minimize taps and typing because field staff will use it while standing at customer meters.

## Performance

Normal account search, reading entry, and bill retrieval should return quickly for a municipality-scale dataset.

## Data Integrity

Financial records should not be hard-deleted by ordinary staff. Corrections should be represented by controlled adjustments, reversals, or correction records.

---

# 10. MVP Acceptance Criteria

The MVP is considered functionally complete when a test user can execute the following scenario successfully:

1. Administrator creates a meter reader, billing clerk, and cashier.
2. Administrator configures a sample tariff.
3. Supervisor assigns a route.
4. Meter reader opens a customer account.
5. Meter reader enters the analog reading.
6. System calculates consumption.
7. System flags an intentionally abnormal reading.
8. Supervisor approves a normal reading and holds an abnormal reading.
9. Billing clerk generates a bill from an approved reading.
10. System produces a printable statement.
11. Cashier records payment and official receipt/reference information.
12. System updates the outstanding balance to zero.
13. Customer service can view the entire account history.
14. Supervisor can view billing and collection reports.
15. Audit log shows the important transactions performed during the test.

---

# 11. Recommended MVP Priorities

## Must Have

- Customer/account management
- Meter management
- Analog meter reading
- Reading history
- Reading validation
- Consumption calculation
- Configurable billing engine
- Bill generation/printing
- Payment recording
- Outstanding balance
- Basic collection reports
- Role-based access
- Audit trail

## Should Have

- Meter photo
- Offline meter reading
- Route assignment
- Abnormal consumption detection
- Customer complaints
- Basic work orders
- Delinquency/aging dashboard

## Later / Post-MVP

- SMS notifications
- Customer web portal
- Online payment gateway
- GIS/map visualization
- Advanced leak analytics
- OCR/computer vision meter reading
- Integration with smart/digital meters
- Automated accounting-system integration

---

# 12. Primary Problems Addressed

The MVP is intended to solve:

### Manual transcription

Reduce copying readings from paper into another system.

### Billing errors

Automatically calculate consumption and identify suspicious readings.

### Missing evidence

Optionally preserve photos and field remarks alongside readings.

### Slow billing preparation

Approved readings flow directly into billing.

### Lost/fragmented history

Maintain one account history containing readings, bills, payments, and adjustments.

### Difficult dispute resolution

Staff can compare historical consumption and field evidence from one screen.

### Weak delinquency tracking

Automatically identify overdue accounts and balances.

### Poor operational visibility

Supervisors and management can see reading progress, exceptions, billing, collections, and outstanding balances.

### Weak transaction accountability

Auditable changes make it easier to determine who performed and approved important actions.

---

# 13. Recommended Product Positioning

The system should not be marketed as replacing the physical water-meter infrastructure.

It should be positioned as:

> **A digital operational layer around Cortes WaterWorks' existing analog-meter process.**

The most valuable initial capability is **Digital Meter Reading + Verification + Billing + Collection**.

That gives the municipality an incremental path from manual/semi-manual operations to a fully digitized water utility without requiring immediate replacement of existing analog meters.

---

# 14. Validation Items Before Production

The following must be confirmed with Cortes WaterWorks/Treasury before final implementation:

- Current tariff schedule and customer classifications
- Billing cycle and reading schedule
- Exact bill/statement format
- Official receipt process
- Payment channels currently accepted
- Penalty rules
- Disconnection/reconnection rules
- Existing customer numbering scheme
- Existing meter numbering scheme
- Whether staff currently use paper, Excel, legacy software, or a combination
- Exact approval authority for billing adjustments
- Required municipal reports
- Data-retention requirements
- Existing accounting/treasury software, if any

These are intentionally left configurable because public sources do not establish every internal Cortes WaterWorks procedure with enough certainty.

---

# 15. MVP Scope Statement

**The MVP will provide Cortes WaterWorks with a role-based web/mobile system for customer records, analog meter reading, reading validation, configurable water billing, payment recording, account balances, basic field work orders, reporting, and auditability. It will preserve printable workflows and will not require digital/smart meters.**

