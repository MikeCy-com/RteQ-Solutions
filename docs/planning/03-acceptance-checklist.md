# 03 — Unified provisional acceptance checklist

> This original top-level checklist is not a release-results report. Uploaded PDF clauses are now mapped in [PDF reconciliation](../PDF_RECONCILIATION.md); actual internal tests/build status are in [implementation status](../IMPLEMENTATION_STATUS.md). No whole-release acceptance has been granted.

**Date:** 2026-10-03 · **Baseline source:** supplied brief only; V1–V5 mapping pending.

**Current state of every row: NOT RUN / NOT APPROVED.** No checkbox below represents implemented functionality. Stage labels describe future internal verification. This document is an acceptance specification, not a test-results report.

On reconciliation, add `source_version + page/section + conflict_decision` to each ID and extend the inventory for missing modules. Do not delete an ID to hide a failed test. Each completed row requires evidence URL/path, environment, build/version, date, tester, expected/actual result and accountable sign-off. Financial examples below are test data, not catalogue offers.

Owner abbreviations: **PO** Product owner; **ENG** Engineering; **QA** Quality lead; **FIN** Finance; **TAX** Cyprus tax adviser; **LEGAL** Legal/privacy adviser; **OPS** Operations; **MKT** Marketing; **CONTENT** Bilingual/content owner. Individuals must still be nominated.

## A. Scope, source and release governance

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| GOV-01 | V1–V5 and all reference images inventoried; every source module mapped to an acceptance ID; missing pages/conflicts resolved without silently dropping scope | Source register, clause mapping and signed conflict log / PO | 1 |
| GOV-02 | V2–V4 PostgreSQL/Supabase/RLS clauses explicitly replaced with approved MongoDB transactions and server-scoped access; no browser DB credentials | Approved source-to-design mapping and architecture record / ENG, PO | 1 |
| GOV-03 | Scope, owner roles, budget, staffing, data region, recovery targets and launch date approved; one public release after all internal stages | Signed baseline and gate register / PO, OPS | 1–3 |
| GOV-04 | Every reconciled module works as part of full journeys; no unfinished module substitutes or isolated demos count as release evidence | Complete acceptance index and go/no-go signatures / PO, QA | 3 |

## B. Identity, CRM, dealer scope and audit

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| IAM-01 | EL/EN registration, sign-in, verification/recovery, sign-out and session revocation work with rate limits and non-enumerating errors; staff privileged actions require approved strong authentication | Positive/negative API and browser tests / ENG, QA | 2 |
| IAM-02 | Purchases, entitlements, file orders, invoices, tickets and communications link to the correct CRM account; duplicate/contact merge cannot merge unrelated customers or reassign financial history silently | Linked-record journey and merge-denial tests / OPS, QA | 2 |
| IAM-03 | Customer A cannot read/change/list/search/count/export Customer B data or fetch attachments using guessed IDs, body fields, URLs or nested references | Actual API denial matrix across all resource types / ENG, QA | 2–3 |
| IAM-04 | Dealer sees only active permitted customers and actions; expiry, reassignment and revocation immediately re-scope requests, exports, downloads, notifications and AI | Dealer A/B/customer relationship matrix including mid-session changes / ENG, QA | 2–3 |
| IAM-05 | Staff role separation enforced on server; technician cannot approve receipts, marketing cannot view private cases, Finance cannot start remote access, admin cannot bypass safeguards | Action/field/scope matrix for each staff role / ENG, FIN, QA | 2 |
| IAM-06 | Client-supplied role/customer/owner/balance/approval fields rejected; role grants and self-approval denied outside authority; revoked rights affect next sensitive request | Privilege escalation and mass-assignment tests / ENG, QA | 2 |
| IAM-07 | Scope enforced before pagination/aggregation/vector retrieval; joined collections, report totals, exports, realtime and background jobs leak no customer information | Repository/real API aggregation and job tests / ENG, QA | 2–3 |
| IAM-08 | Sensitive allowed/denied actions record actor, scope, reason, time and correlation; application roles cannot edit/delete audit/ledger history; retention and privileged-tamper detection demonstrated | Audit permission checks, checkpoint verification and retention approval / ENG, LEGAL | 2–3 |

## C. Shop, products, licenses and entitlements

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| COM-01 | Public website/CMS show only approved lawful services, licensed imagery and reviewed EL/EN content; unpublished revisions not public | Publication/withdrawal tests and legal/rights register / CONTENT, LEGAL | 3 |
| COM-02 | Tools/licenses/token offers can be browsed, selected and purchased; prices/taxes/terms are server-validated snapshots; tampered price/currency/customer fails | End-to-end checkout and tampering tests / FIN, QA | 2–3 |
| COM-03 | Failed, pending and abandoned payment outcomes create no paid entitlement or spendable tokens; verified successful purchase links CRM and required invoice documents exactly once | Provider success/failure/replay evidence / FIN, ENG | 2 |
| COM-04 | Tool stock/availability, fulfilment/shipping where applicable, customer order status and approved returns work; license activation/renewal/revocation rules match actual supplier capabilities | Actual fulfilment/license integration and approved non-applicability evidence / OPS, QA | 3 |
| COM-05 | Entitlements derive from approved purchases/contracts with correct dates, service limits and revocation; expiry blocks new paid-support requests, not arbitrary historical invoice access | Boundary-time and entitlement-change tests / OPS, QA | 2 |

## D. Token wallet and payments

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| WAL-01 | Card credit occurs only after authentic authoritative successful payment event with correct merchant/environment, amount, currency and customer mapping; redirect/pending/fake callbacks cannot credit | Provider event validation tests and journal comparison / FIN, ENG | 2 |
| WAL-02 | Duplicate/reordered callbacks, different events for one payment and uncertain-commit retries produce only one economic credit; same idempotency key with different body rejected | Replay/failure-injection tests and unique-key evidence / ENG, QA | 2 |
| WAL-03 | Bank/cash remain unspendable pending receipt verification; only permitted Finance verification posts credit; duplicate evidence, self-approval and unauthorized confirmation rejected per approved policy | Evidence + maker/checker tests / FIN, QA | 2 |
| WAL-04 | Immutable balanced token journal is authoritative; no direct balance edit; integer precision and rounding approved; cached balances equal derived journal values | Reconciliation report and immutability tests / FIN, ENG | 2 |
| WAL-05 | Simultaneous submissions cannot overspend; financial writes run transactionally on actual replica-set topology with appropriate durability; partial failures do not split order and ledger | Concurrent requests, rollback/commit-uncertainty and topology evidence / ENG, QA | 2 |
| WAL-06 | Customer sees available/reserved/history with correct references, scopes and EL/EN labels; dealer cannot spend/view another wallet without explicit approved rights | UI/API permissions and balances / QA, FIN | 2–3 |
| WAL-07 | Reversed top-ups/chargebacks reconcile unused, reserved and already-spent tokens according to signed policy; original history preserved, exposure/holds visible, no silent negative spendable state | Three reversal scenarios + Finance sign-off / FIN, QA | 2 |

## E. File Services and compensating refunds

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| FIL-01 | Submission uses approved service/vehicle requirements, item price/terms and lawful scope; private upload quarantined and type/size/malware/ownership validated | Valid/invalid uploads + approved catalogue snapshot / OPS, LEGAL, QA | 2 |
| FIL-02 | Accepted submission reserves quoted tokens and creates linked items atomically; insufficient funds creates neither submitted work nor partial debit | Balance/state assertions and concurrency evidence / ENG, QA | 2 |
| FIL-03 | Technician sees authorized assignments only; work status/messages and requested revisions are customer-scoped and audited; price changes require accepted requote | Customer–staff journey and unauthorized edits / OPS, QA | 2 |
| FIL-04 | Fulfilment captures the fulfilled item's amount once and exposes only its approved clean delivery version; failure between storage/DB/notification steps is recoverable | Delivery/transaction fault tests and authorized downloads / ENG, QA | 2 |
| FIL-05 | Partial fulfilment charges only fulfilled items under signed policy; cancelled unfulfilled items release reservations; simultaneous cancel/fulfil cannot both succeed | Per-item state/race tests / FIN, QA | 2 |
| FIL-06 | Refund requires approved authority and compensating token entry; cumulative item refunds capped at captured amount; retries do not duplicate credit; tax documents linked when required | Refund/rejection/double-refund scenarios / FIN, QA | 2 |
| FIL-07 | Download authorizes current relationship; foreign/unfulfilled/quarantined files inaccessible; URL expiry/revocation limits tested and disclosed; retained deliveries/revisions follow approved policy | Object-access denial and retention tests / ENG, LEGAL, QA | 2–3 |
| FIL-08 | Complete test vector reconciles: credit 100, reserve 30+20, fulfil 30, release 20, refund 10 → available 80, reserved 0, net consumed 20; replay leaves totals unchanged | Full customer-to-Finance journey trace / FIN, QA | 2 |

## F. Support and remote access

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| REM-01 | Eligible portal/app ticket links CRM/entitlement and routes to authorized technician; ineligible request clearly blocked in EL/EN without granting remote access | Active/expired/revoked/no-entitlement tests / OPS, QA | 2 |
| REM-02 | New remote session requires eligible request, assigned authorized technician, verified device/case ownership and specific current consent/enrollment; device ID alone always insufficient | Full authorization conjunction and each missing-condition denial / ENG, QA | 2 |
| REM-03 | Attended mode uses actual session consent/provider confirmation; incompatible unattended device uses supported attended path rather than pretending control works | Physical-device provider evidence / OPS, QA | 2–3 |
| REM-04 | Unattended mode works only on explicitly enrolled compatible devices within an authorized technician session; enrolled device/provider permissions cannot be used outside it | Provider-console bypass, saved-ID and expired-grant negative tests / ENG, QA | 2 |
| REM-05 | Enrollment/consent/technician revocation blocks new access and terminates active access within approved verified limits; customer stop is effective | Device/provider termination evidence / LEGAL, OPS, QA | 2 |
| REM-06 | Already-in-progress session can finish after entitlement expiry; new request, unused grant, closed-session reuse or new connection after expiry blocked | Controlled boundary-time tests against provider sessions / ENG, QA | 2 |
| REM-07 | One-use grant bound to correct case/device/customer/technician; replay/wrong actor rejected; provider start/end reconciliation and ambiguous states handled without fabricated success | Grant/replay/provider-timeout tests and audit / ENG, QA | 2 |
| REM-08 | Product/Operations/legal owners approve whether existing tickets allow asynchronous messages/attachments after entitlement expiry; API, portal and Android enforce that signed rule consistently, while new remote requests remain blocked and the already-in-progress session exception is preserved | Signed DEC-16 plus before/after-expiry customer/dealer/staff messaging and attachment tests in EL/EN / PO, OPS, LEGAL, QA | 1–3 |

## G. Accounting and Cyprus tax

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| FIN-01 | Cyprus adviser signs legal entity/VAT rules, product/service/token classification, B2B/B2C and cross-border treatment, VIES valid/invalid/unavailable handling, invoice/credit-note requirements and retention | Written tax matrix + approved examples; payment-method toggles alone insufficient / TAX, FIN | 1–3 |
| FIN-02 | Invoice/credit-note numbering and mandatory fields correct; posted document immutable; void/correction rules lawful; issue date/tax point/currency/rounding and language match approved rules | Adviser-approved documents and concurrency tests / TAX, FIN, QA | 2–3 |
| FIN-03 | Payments, provider fees, receipts, token liability/tax treatment, refunds, reversals, purchases and invoices reconcile; no claim that operational reports replace accountant-approved accounting | Reconciliation scenarios and accepted accountant export/handoff / FIN | 3 |
| FIN-04 | Accounting has permission-limited detailed revenue reporting and document/export controls; Operations Center remains task-first without sensitive revenue leakage | Staff-role screenshots/API denial tests / FIN, QA | 3 |

## H. Communications, marketing, dealers and reporting

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| MSG-01 | Approved EL/EN transactional messages sent for key purchase/file/support outcomes; provider failure/retry/bounce handled; no duplicate critical notification from replay | Actual email delivery/suppression and outbox tests / OPS, QA | 3 |
| MSG-02 | Marketing audience requires independent purpose/channel consent; dealer expiry creates no consent; opt-out/suppression rechecked at send time; campaign approval and audit work | Consent history + expiry/unsubscribe-before-send test / MKT, LEGAL, QA | 3 |
| DEA-01 | Dealer dashboard/customer selection, permitted orders/files/support/invoices/reports work end-to-end; payer's own retained documents not confused with continued former-customer access | Multiple dealer/customer scenarios and contract expiry / OPS, QA | 3 |
| RPT-01 | Operational/financial/dealer reports show correct scoped counts/totals, timezone/period/filters and export content; joined or cached report cannot leak foreign data | Reconciled reference dataset + scope/caching tests / FIN, ENG, QA | 3 |

## I. Knowledge and AI

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| AI-01 | Only suitable authorized cases enter redaction/draft workflow; identifiers, credentials and sensitive files removed; admin review required before versioned publication; rejection/unpublish works | Draft/redaction/review audit and unpublish tests / LEGAL, OPS, QA | 3 |
| AI-02 | Retrieval applies current customer/role/publication scope before generation; no cross-customer retrieval through search, citations, caches, embeddings, exports or staff-context switch | Adversarial Customer A/B/dealer/technician matrix / ENG, QA | 3 |
| AI-03 | Prompt injection cannot bypass permissions; answers cite permitted sources and abstain/escalate appropriately in EL/EN; unrestricted self-training/autopublishing absent | Red-team prompt/source tests and bilingual review / ENG, CONTENT, QA | 3 |
| AI-04 | Provider terms, retention/training settings, DPA/data region, redaction and deletion propagation approved and verified before customer data submission | Approved provider/privacy record + revocation/deletion tests / LEGAL, ENG | 1–3 |

## J. Bilingual UX, Android and accessibility

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| UX-01 | Cinematic black approved automotive imagery, restrained orange and compact dark sidebar retained; portals use light operational surfaces; customer/dealer Wallet + File Services and admin File Services reachable | Approved reference comparison and responsive screenshots / PO, CONTENT, QA | 3 |
| UX-02 | Greek/English parity across every complete critical journey, validation/error, consent, invoice-required content, email, CMS and Android; language switching retains safe form/context state | Human-reviewed EL/EN matrix including failure states / CONTENT, QA | 3 |
| UX-03 | No overflow/overlap or inaccessible mobile drawer; keyboard/focus/screen reader/contrast/reduced motion meet approved accessibility target; Greek text fits | Desktop/mobile/assistive-tech evidence / QA | 3 |
| APP-01 | Android supports secure login/revocation, eligible tickets/files/messages, notifications/preferences, device enrollment/revoke and authorized remote handoff in EL/EN | Physical supported-device journey, secure-storage and deep-link tests / ENG, QA | 3 |
| APP-02 | Android denied permissions, no provider app, offline/reconnect, expired session and incompatible devices handled clearly without granting access or duplicating actions; signing/distribution/privacy requirements approved | Failure matrix + approved signed package/distribution process / ENG, LEGAL, QA | 3 |

## K. Hosting, recovery and final release

| ID | Acceptance condition | Evidence / owner | Stage |
|---|---|---|---|
| OPS-01 | Intended Hostinger environment actually supports the chosen FastAPI/React/MongoDB/private-storage topology; staging/production isolated; DB/storage not publicly exposed; secrets never in clients or repository | Approved infrastructure inventory, topology and network/secret checks / ENG, OPS | 1–3 |
| OPS-02 | Transaction-capable MongoDB, encrypted private storage, scan/quarantine and durable workers operate with least privilege; outage/retry cannot bypass financial/remote controls | Environment-level capability/fault tests / ENG, QA | 2–3 |
| OPS-03 | Encrypted backups plus restore exercise recover database, files, audit and financial links within approved RPO/RTO; separate-region/fault-domain and retention policy evidenced | Timed restore, integrity/reconciliation report and owner sign-off / OPS, FIN | 3 |
| OPS-04 | Monitoring alerts reach real responsible humans for webhook backlog, reconciliation mismatch, failed scan/delivery, stuck work, failed remote revoke, storage/DB health and abnormal authorization attempts | Triggered alerts, incident/rollback exercises and runbooks / OPS, ENG | 3 |
| OPS-05 | Accounts verified for payment/email/TeamViewer with actual selected capabilities and entitlements; service/legal/tax/image/data-region/budget/date gates signed | Gate-by-gate evidence, not general provider marketing pages / PO, FIN, LEGAL, OPS | 3 |
| OPS-06 | Security/privacy, cross-customer, financial, remote-consent, AI-leakage, accessibility, performance and EL/EN regressions pass for every module; complete user acceptance and release/rollback ownership recorded | Full evidence index + signed single-release go/no-go / PO, QA, FIN, LEGAL, OPS | 3 |

## Required cross-cutting test matrix

Use real API tests plus full UI/device journeys; hidden navigation is not proof of access control.

- **Principals:** anonymous; Customer A/B; authorized and unauthorized members; Dealer A/B with narrow grants; expired/revoked dealer; technician assigned/unassigned; Finance maker/checker; marketing; explicitly scoped admin; dual-role staff/customer; revoked user; webhook/job principal.
- **Operations:** detail/list/search/count/create/update/delete/archive/export/aggregate/join; file upload/finalize/download; invoice/credit issuance; wallet credit/reserve/capture/release/refund; ticket/session requests; session start/revoke; AI retrieval/citations; role changes.
- **Failure modes:** concurrent requests, double-clicks, duplicate/delayed/reordered callbacks, uncertain transaction commits, provider timeout, object scan failure, interrupted upload, outbox retry, revoked relationships, expired entitlement, malicious identifiers/prompts, restoration from backup.
- **Surfaces/locales:** public site, admin workspace, customer portal, dealer portal and physical Android app in Greek and English, plus representative narrow/mobile and desktop widths.
- **Special blocking suites:** cross-customer isolation; financial conservation/reconciliation; remote authorization/consent and provider bypass; AI/citation leakage. Any failed cell blocks public release.

## Current results

Application tests: **not run — implementation is explicitly out of scope now**. Documentation review may validate coverage/consistency, but cannot pass any functional acceptance ID or close a provider/legal launch gate.