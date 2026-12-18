# Cortes WaterWorks Billing

This glossary defines the business concepts for the single-utility Cortes WaterWorks MVP. It separates people, places, physical connections, meters, bills, and financial activity so the system can preserve history without conflating them.

## Core service model

**Customer**:
A person or organization responsible for one or more water accounts.
_Avoid_: Account, service connection

**Premise** _(MVP-deferred)_:
A physical property or location where water service is delivered. Not yet a separate model in the MVP; `Water Account` stores `address` and `barangay` directly.
_Avoid_: Address, account

**Service Connection** _(MVP-deferred)_:
A water service point at a premise that can be metered and billed. Not yet a separate model in the MVP; `Water Account` represents the billable connection directly.
_Avoid_: Meter, account

**Water Account**:
The billable ledger for one service connection, containing its readings, bills, payments, and operational history.
_Avoid_: Customer, payment account

**Meter**:
A physical measuring device installed on a service connection. A connection may have successive meters over time, while its account history remains intact.
_Avoid_: Reading, service connection

## Billing and collection

**Meter Reading**:
An observed meter index associated with a meter, account, reading period, and reader. It may be actual or an explicitly classified exception such as estimated or no-read.
_Avoid_: Consumption, bill

**Consumption**:
The usage calculated from the current and prior applicable meter readings.
_Avoid_: Meter reading

**Billing Period**:
A defined period for which an account can receive at most one active bill.
_Avoid_: Reading date, due date

**Bill**:
A charge record generated for a water account and billing period from approved readings and the applicable tariff version.
_Avoid_: Payment, statement

**Payment**:
Money received from a customer and allocated to one or more bills or an explicitly permitted account credit.
_Avoid_: Official receipt, bill

**Payment Allocation** _(MVP-deferred for multi-bill allocation)_:
The association between a payment and the bill it settles. Multi-bill allocation under one `Official Receipt` and account credits are deferred; in the MVP each `Payment` settles a single `Bill` directly (partial or full).
_Avoid_: Payment status

**Official Receipt**:
The municipal receipt identifier or document reference associated with a recorded payment. Whether the system prints the legally recognized receipt remains a Treasury decision.
_Avoid_: Payment

**Adjustment** _(MVP-deferred)_:
A controlled correction or credit/debit applied to an existing bill without silently changing the original transaction. Not yet implemented in the MVP.
_Avoid_: Edit, overwrite

**Payment Reversal** _(MVP-deferred)_:
A controlled correction that offsets or voids a posted payment while retaining the original payment and receipt references. Not yet implemented in the MVP; posted payments are immutable.
_Avoid_: Delete payment

**Account Balance**:
The unpaid amount carried forward across bills for an account. Cortes payments may be partial or full, and the current policy does not add late fees.
_Avoid_: Delinquency, bill total

**Delinquent**:
A derived condition indicating that an account has an overdue unpaid balance under the configured municipal rules. It is not a permanent account lifecycle state.
_Avoid_: Account status

## Operations

**Meter Reader**:
A staff user responsible for collecting assigned field observations from water meters. The backend may retain `Plumber` as the API role name for compatibility.
_Avoid_: Plumber as the business role name

**Route**:
An ordered field-work area containing the stops a Meter Reader may visit for an operational assignment.
_Avoid_: Reading batch, service area

**Route Stop**:
An ordered visit in a Route that identifies one Water Account and its installed Meter for field reading.
_Avoid_: Work order, account list entry

**Route Assignment**:
The responsibility given to a Meter Reader for a Route during a specific Billing Period. Only an active assignment authorizes the reader to submit a reading for its stops.
_Avoid_: Route membership, reading batch

**Meter Condition**:
The field observer's structured description of a meter's physical state, such as normal, damaged, leaking, inaccessible, or suspected tampering. It is separate from Reading Review Status and billing disposition.
_Avoid_: Abnormal status, reading disposition

**Reading Review Status**:
The operational state of a submitted Meter Reading—pending, held, approved, or rejected—while it moves through supervisor review and billing eligibility decisions.
_Avoid_: Meter Condition, account status

**Reading Disposition** _(MVP-deferred)_:
The classification of a submitted reading, such as Actual, Estimated, No Read, For Verification, or Rejected, with a reason when it is not an ordinary actual reading. Not yet implemented in the MVP; readings currently use `Reading Review Status` (`pending`, `held`, `approved`, `rejected`) and observational `Meter Condition`.
_Avoid_: Account status

**Delinquency Mark** _(MVP-deferred)_:
A manual staff decision that an account should be treated as delinquent or considered for disconnection. It is separate from the automatically calculated unpaid balance. Not yet implemented in the MVP.
_Avoid_: Late fee, overdue calculation

**Aging**:
The calculated view of unpaid balances by billing period or elapsed time. Aging does not itself add fees or disconnect an account.
_Avoid_: Delinquency mark

**Reading Import Batch**:
A submitted CSV package containing staff-managed or fallback offline meter readings. The batch, source file, uploader, timestamp, and row-level validation results are retained for traceability; it is separate from the mobile client's individual queued submissions.
_Avoid_: Synchronization session

**Work Order** _(MVP-deferred)_:
An operational task linked to an account or service connection, such as meter verification, leak handling, disconnection, or reconnection. Not yet implemented in the MVP.
_Avoid_: Complaint, maintenance log
