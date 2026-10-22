# POS desktop application — discovery and delivery record

Updated 2026-10-22. This document records the first POS implementation decisions and external launch gates. It does not certify production readiness.

## Confirmed scope

- The first operating country is Cyprus.
- POS is for shop-counter use. It does not handle accounting exports; accounting workflows remain in RTEQ OS's built-in Finance module. External accounting-package sync/export is not in scope for now.
- Hardware models have not been selected. Initial scanner input targets USB keyboard-wedge devices. The Electron POS can list installed Windows printers and send a clearly marked setup-only slip to the selected system printer through its print dialog. Statutory receipt printing and device-specific compatibility remain unverified. Cash-drawer triggering and card-terminal integration are out of scope until actual models and interfaces are selected and tested.
- The POS must use the existing RTEQ product catalog, effective price resolver, identity, authorization, database and audit facilities. Finance and accounting workflows are built into RTEQ OS; no third-party accounting package sync/export is in scope. POS must not keep a second catalog or claim a separate accounting ledger.

## Existing RTEQ OS components and gaps

The existing application is a React/TypeScript browser client with a FastAPI API and MongoDB persistence. `shop_catalog.py` is the authoritative product catalog, `shop_pricing.py` resolves approved prices, `payments.py` and `payment_gateway.py` implement gated online Stripe checkout, and `shop_management.py` exposes online-shop reporting. The POS foundation now has terminal and cashier-shift records, but no POS sale posting, stock ledger, or statutory receipt archive. Existing financial transaction helpers fail closed unless MongoDB supports transactions and signed finance/tax/catalog approvals are present.

The POS terminal, cashier shift and inventory-adjustment foundations now exist. There is still no POS sale, stock reservation/sale deduction, durable POS receipt archive, general-ledger posting, POS reconciliation or in-person terminal adapter. Existing `invoices` include draft workflows; that is not a complete statutory invoice or accounting subsystem. Shop stock counts are centrally recorded with audited manual movements, but checkout does not reserve or deduct them.

## Initial architecture

- Windows x64 desktop shell: Electron, loading only the configured RTEQ HTTPS application origin. Chromium renderer Node access stays disabled, context isolation and sandboxing stay enabled, and external navigation is constrained. The app needs a separately configured production origin before it can be packaged for a live RTEQ deployment.
- Central API: terminal registry, terminal heartbeat, durable shift records, searchable catalog and durable cart drafts. Stable IDs and idempotency keys are required. Checkout, offline sale finalization, card confirmation, receipt issuance and stock mutation remain blocked until the corresponding server-side gates and implementations exist.
- Central records: POS transactions and receipt snapshots must later link to the shift, operator, terminal, customer, sale lines, tax rule snapshot, payments, stock movements, archive object and built-in RTEQ Finance reconciliation records. The POS client does not export accounting records or sync with an external accounting package.
- Connectivity: online-only sale finalization is the initial policy. Cart drafts may be saved centrally for crash recovery. When the server is unreachable the UI must state it is offline and refuse checkout; no offline payment or sale is implied.

## Permission mapping for the first increment

| RTEQ role | POS access in the first increment |
|---|---|
| Super Admin / Admin | Configure terminals; supervise POS; search catalog; open/close shifts; view POS status |
| Sales Manager | Register and supervise terminals/shifts; search catalog; create durable sale drafts |
| Sales Rep | Search catalog; create durable sale drafts |
| Finance / Finance Manager | Read POS status, shift totals and cash movements when available |
| Customer / Dealer / other roles | No POS access |

Remote accountant read-only workspace, document downloads, data scope/expiry and audit events remain a separate requirement and are not represented as implemented by mapping an external accountant to the current Finance role (which has approval/write powers elsewhere).

## Tax, payments and accounting gates

Cyprus is selected, but no accountant-approved VAT table, product tax-category mapping, effective dates, B2B/B2C rules, exempt/zero-rated scenarios or return/credit-note treatment have been supplied. No POS tax is calculated or guessed. The standard Revolut Business account previously mentioned does not establish a Revolut Merchant account or a supported physical terminal API. A standalone terminal cannot be marked provider-verified by a cashier. Payment integration, statutory receipt fields, refund/credit-note flows and built-in Finance reconciliation remain unverified.

Before live checkout, RTEQ needs written accountant/tax-adviser approval for Cyprus transaction cases and receipt content; actual printer/scanner/drawer/payment models and compatibility results; an approved payment workflow; a durable receipt archive configuration; a defined built-in RTEQ Finance posting and reconciliation policy; production MongoDB transaction support; and code-signing and update credentials for Windows distribution.

## Delivery status and phases

Implemented in the current increment: role-gated terminal registration, status listing, enable/disable with a required reason and open-shift guard, and heartbeat; open/close shifts; audited cash in/out and variance; Finance-scoped shift and cash-movement review; product lookup against the existing catalog and central price resolver; catalog search by product name, SKU, manufacturer part number, category, product barcode and variant barcode; multiple barcodes per product/variant with unique-index protection for new assignments; exact unambiguous product/variant scans add the matched item to the draft, while unknown or conflicting identifiers never auto-map; revision-checked, idempotent centrally saved sale drafts with quantity increase/decrease and line removal; installed-printer discovery and an explicit setup-only test slip routed to a selected system printer, creating no sale, tax or ledger record; an RTEQ workspace register screen; a Windows Electron shell that accepts only an approved HTTPS RTEQ OS origin; and Shop inventory counts with revision-checked, idempotent, audited manual stock adjustments and movement history. Existing duplicate legacy barcodes remain visible as ambiguous and need staff resolution. Empty drafts remain recoverable and must be abandoned before a shift can close. The checkout endpoint always fails closed. These are foundations for the POS, not a completed retail checkout.

Not implemented yet: POS sale/payment posting, VAT calculation, stock reservation and sale-linked stock movements, receipt generation/archive, refunds/voids, completed-sale reporting, offline sync, completed-sale and reconciliation management, and the remote accountant workspace. The Electron installer has not been built or signed.

1. Discovery and safe POS foundation: terminal registry, authentication/permissions, online heartbeat, durable shift and cart draft APIs, catalog scan/search, recovery and gate visibility.
2. Checkout core: approved Cyprus tax rules, central idempotent sale posting, configured tenders, stock movement and immutable digital receipt archive.
3. Hardware and desktop packaging: selected device tests, Windows installer, code signing, update channel and print/recovery tests.
4. Back-office management: POS transactions/terminal dashboard, shift close, receipt retrieval, refunds/voids and reconciliation reports.
5. Accountant workspace and hardening: server-enforced read-only role, document export/index, audit review, backups/restore, security and user acceptance tests.

The first increment is not production-ready. Device testing, tax approval, payment configuration, accounting/reconciliation, statutory receipt validation and signed Windows distribution are production gates.
