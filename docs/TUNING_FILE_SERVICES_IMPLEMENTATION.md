# Tuning File Services implementation map

This document tracks how the tuning file services specification maps onto the current RTEQ OS. It separates the existing system behavior from the new scope and records gates that must remain closed until evidence or approvals exist.

## Existing system reused

- `backend/finance_files.py` remains the authoritative file-service catalogue and file-order creation path. Its prices and wallet are token-based; tokens are not a monetary wallet.
- `backend/file_workflow.py` remains the order and technician workflow. Uploading an input or output file does not complete an order.
- `backend/storage.py` remains the private file store, quarantine, malware scan and controlled download path.
- `backend/customer360_records.py` remains the customer-owned vehicle record path. The new fitment catalogue contains no customer VIN or registration-plate fields.
- `backend/core.py` continues to enforce permissions on the server. This slice adds read permission for technicians and manage permission for administrators.

## Phase 1: vehicle catalogue and fitment foundation

**Implemented in this slice**

- Separate, versioned vehicle makes, models, variants and ECU/TCU records.
- File-service-to-variant rules with optional exact control-unit specificity.
- Optimistic record versions, duplicate protection, audit events and an entity change-history collection.
- Public selector endpoints return only active hierarchy records. A missing rule returns `needs_review`.
- Exact ECU/TCU fitment takes precedence over a variant-wide rule.
- `confirmed` fitment requires evidence and date. Public confirmation additionally requires a documented `lawful_catalog` approval; an unapproved or unverified result remains `needs_review`.
- Starter data adds manufacturer names only. It does not seed model, ECU, compatibility, support or price claims.
- Staff catalogue editor is embedded under File Services. Technicians can read; administrators can manage.

**API surface**

- Staff: `/api/v1/tuning-catalog/vehicle-makes`, `vehicle-models`, `vehicle-variants`, `control-units`, and `compatibility-rules` (GET/POST/PUT).
- Public selectors: `/api/v1/tuning-catalog/public/vehicle-makes`, `vehicle-models`, `vehicle-variants`, `control-units`, and `compatibility` (GET only).

## Later phases

1. **Catalogue completion and customer vehicle matching:** add verified market-specific data, source attribution and customer-owned vehicle references without exposing VIN or plate data. Build a review queue for uncertain matches.
2. **Order and technician workflow:** connect an order to a confirmed vehicle/control unit, add technical intake, assignment, review, revision and release steps, preserve the immutable original, and require a clean approved output before completion.
3. **Pricing and promotions:** add central quote and price rules only after compatibility, service scope, tax treatment and legal classification are approved. Do not infer prices from the current token catalogue.
4. **Monetary wallet and payments:** keep distinct from token balances and loyalty points. Deposits, withdrawals, refunds and stored value stay disabled until the required legal, tax, transaction and provider approvals are in place.
5. **Loyalty, reporting and customer design studio:** add separate points ledger, consent-aware communications, staff/customer reporting and design tools after the order and service model is settled.

## Acceptance checks for the next slice

- Add API-level tests for permission enforcement, duplicate handling, parent-child validation, version conflicts, public ancestor filtering, compatibility precedence and the lawful-catalogue gate.
- Test the order lifecycle against the state-transition rules and existing secure-file quarantine/download checks.
- Run the complete backend and frontend suites in the project test environment before calling the module production-ready.

The current slice is a catalogue foundation; it does not make the full specification production-complete.
