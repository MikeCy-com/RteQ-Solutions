# 04 — Decisions, sign-offs and launch gates

> Source availability and implementation authorization have changed since this planning snapshot: V1–V5 are available and internal work has begun at the user's request. See [current status](../IMPLEMENTATION_STATUS.md). **No legal, provider, financial-policy or public-release approval was inferred.**

**Date:** 2026-10-03 · **All listed launch gates: UNAPPROVED.** Owner labels are proposed responsibilities, not people who have agreed to sign.

Owner abbreviations match the checklist: PO (Product owner), ENG (Engineering), QA (Quality lead), FIN (Finance), TAX (Cyprus tax adviser), LEGAL (Legal/privacy adviser), OPS (Operations), MKT (Marketing), CONTENT (Bilingual/content owner). Technical security accountability is assigned to ENG and privacy/legal approval to LEGAL; named individuals still require nomination.

The user explicitly selected “Treat all listed launch gates as unapproved.” General provider documentation, this planning pack and an automated test report cannot substitute for the corresponding account, legal, Finance or product approval.

## 1. Confirmed instructions versus proposals

### Confirmed scope/instructions (not evidence of launch approval)

- Planning only; no implementation starts now.
- Use React + TypeScript web, a React-based Android support app, FastAPI, MongoDB and private object storage; intended Hostinger environment, separate staging/production, backups and monitoring.
- Explicitly replace V2–V4 PostgreSQL/Supabase/RLS designs with MongoDB transaction boundaries and server-enforced customer/dealer scope.
- Follow the specified cinematic black/orange public identity and dark navigation/light operational surfaces; add missing Wallet/File Services links; detailed revenue charts belong in Accounting.
- Prioritize complete token/file-delivery and eligible-ticket/authorized-remote flows internally. All documented modules and both languages must work before one public launch.
- Card top-up requires verified payment; bank/cash requires Finance verification; file-order refund returns tokens via approved compensation.
- Unattended remote requires explicit revocable compatible-device enrollment plus an authorized technician session; otherwise attended support. ID alone is insufficient. In-progress session may finish after entitlement expiry; new request is blocked.
- Dealer expiry creates no marketing consent. Redacted knowledge drafts require admin publication approval; no unrestricted self-training/cross-customer retrieval.
- Check workspace attachments; every outstanding launch gate remains unapproved. No assets were found.

### Decision register — all PROPOSED / UNAPPROVED

| ID | Decision | Proposed position | Approver and consequence |
|---|---|---|---|
| DEC-01 | Reserve/capture policy and fulfilment moment | Reserve accepted quote at submission; capture per item when approved clean delivery becomes accessible; download itself not charge trigger | PO + FIN + LEGAL; affects terms, ledger, disputes and tax point |
| DEC-02 | Cancellation, partial work and revisions | Release unfulfilled reservation; fulfilled items retain charge; separately approved revision terms; no partial-work fee without explicit agreed policy | PO + FIN + LEGAL; define start-work/acceptance evidence and any fees |
| DEC-03 | Reversed top-up / chargeback | Preserve ledger; approved compensating entries for recoverable tokens; separate exposure case and narrow hold for spent/reserved value | FIN + LEGAL; approve allocation, debt/recovery, service suspension and customer notice |
| DEC-04 | Token units, redemption and expiry | Exact integer smallest unit; no assumed cash redemption, transfer, expiry or promotional conversion | PO + FIN + TAX + LEGAL; publish approved terms and accounting treatment |
| DEC-05 | Financial approval authority | Segregate manual receipt/adjustment/refund maker and checker; configurable approved limits, no self-approval | FIN + PO; nominate at least sufficient staff and backup coverage |
| DEC-06 | Dealer delegation/contract expiry | Explicit customer/resource/action grants only; own wallet by default; customer spending/pooled wallets not inferred; retention of own financial documents separated | PO + LEGAL + FIN; settle payer/customer distinction and former-customer access |
| DEC-07 | Identity and privileged authentication | Central verified identity, revocable sessions, strong staff authentication and live server permissions | ENG + LEGAL + PO; choose provider/custom auth later without requesting credentials now |
| DEC-08 | Android framework and distribution | React Native + TypeScript proposed; validate native provider handoff before selection; no universal unattended promise | ENG + OPS + PO; approve device matrix, OS support, signing custody and distribution |
| DEC-09 | Remote grant/session semantics | One-use short-lived device/case/technician-bound authorization; start requires current entitlement; genuinely active session may continue past expiry | OPS + LEGAL + ENG; define reconnect, maximum session duration, start/end source of truth and revoke deadline |
| DEC-10 | Session recording and support retention | No recording by default; approved minimal metadata/case retention | LEGAL + OPS; lawful basis, notices, retention and incident access |
| DEC-11 | File types/limits/retention and fulfilment disputes | Quarantine/scan mandatory; approved delivery versions retained by purpose; no public bucket | OPS + LEGAL + ENG; supplier/tool format support, max sizes and retention/legal holds |
| DEC-12 | AI provider, scope and data handling | Approved de-identified published corpus plus caller-authorized case context; review before publication; no unrestricted training | LEGAL + ENG + PO; choose model/provider, budget, residency, retention and evaluation standard |
| DEC-13 | Hosting topology and recovery | Hostinger-compatible root-capable application environment with private transaction-capable MongoDB topology and private storage; stronger fault separation than one host | ENG + OPS + PO; concrete infrastructure and data region evidence needed |
| DEC-14 | Recovery/performance/service targets | No invented RPO/RTO/SLA, concurrent-user count or file throughput; define measurable targets before build approval | OPS + PO + FIN; budget, capacity and restore tests depend on these values |
| DEC-15 | Communication boundaries | Transactional service messages separated from opt-in marketing; marketing consent independent of dealer relationship | LEGAL + MKT + OPS; approved channels/templates and suppression handling |
| DEC-16 | Expired-entitlement existing ticket behavior | No new paid support/remote request; already-running remote session exception preserved; asynchronous continuation rule undecided | PO + OPS + LEGAL; customer messaging and case closure must reflect approved policy |

## 2. Blocking launch-gate register

Every row starts **UNAPPROVED**. An owner records named approver, decision, date, evidence, remaining conditions and review/expiry date. “Account exists,” “looks correct” or “developer says done” is insufficient.

| Gate | Required approval / evidence | Proposed accountable owner | Earliest dependency |
|---|---|---|---|
| G-01 Sources/scope | Actual V1–V5/images; complete source-to-acceptance reconciliation and conflict resolutions; approved MongoDB rewrite of V2–V4 | PO + ENG | Before build baseline |
| G-02 Lawful service catalogue | Legal review by service/jurisdiction/vehicle use; supplier/tool/license rights and terms; allowed/blocked service list; reviewed disclaimers/customer declarations (not a substitute for legality) | LEGAL + PO | Before pricing/content/build rules |
| G-03 Cyprus tax/invoicing | Written adviser-approved tax matrix and example invoices/credit notes; VIES valid/invalid/unavailable policy; token classification, tax point, cross-border rules and retention | Cyprus TAX adviser + FIN | Before financial rules are built |
| G-04 Wallet/commercial policy | Sign DEC-01–06; refunds/cancellation/partial work/reversed top-ups, exact token units and financial approval roles; approved terms shown before purchase/order | FIN + LEGAL + PO | Before wallet implementation |
| G-05 Authorization/privacy/consent | Approved permission matrix, dealer agreements, independent marketing consent, device enrollment/remote consent, retention/erasure, DPAs and incident responsibilities | LEGAL + ENG + PO | Before customer data and access design approval |
| G-06 TeamViewer | Owned verified account, correct purchased edition/add-ons/API rights, supported-device tests, session lifecycle evidence, console-bypass prevention, enrollment/revocation and attended fallback | OPS + ENG | Feasibility before remote build; full proof before launch |
| G-07 Payments | Chosen verified merchant account capable of required jurisdiction/currency/methods; settlement webhooks, signatures/replay protection, refunds/reversals, fees/payout and reconciliation proven | FIN + ENG | Feasibility before commerce build; live configuration before launch |
| G-08 Email/communications | Chosen verified sender/account/domain; approved delivery region, DNS authentication and reply handling; transaction/campaign delivery, bounce/complaint, suppression and opt-out proven | OPS + MKT + ENG | Before communications acceptance |
| G-09 Hosting/data region | Actual Hostinger environment capability/root access, topology, capacity, private networking, staging/prod isolation, chosen MongoDB/object-store/provider regions and lawful transfers approved | OPS + ENG + LEGAL | Before build/deployment design approval |
| G-10 Backups/recovery/monitoring | Approved RPO/RTO/retention and recovery ownership; timed encrypted restore and financial/file reconciliation; actual alert/incident/rollback exercise | OPS + ENG + FIN | Targets before build; proof before launch |
| G-11 Brand/image rights | Approved logo, photography/reference use rights and territory/channel/license evidence; responsive accessible approved layouts | PO + CONTENT + LEGAL | Before public content acceptance |
| G-12 Greek/English/accessibility | Human-reviewed critical copy/legal/technical terms and both-language full-journey acceptance; WCAG target and device/viewport evidence | CONTENT + QA + LEGAL | Before final UAT |
| G-13 Android release | Chosen framework/device/OS matrix; signed tested application, authorized provider handoff, permissions/privacy requirements and approved distribution/signing recovery | ENG + OPS + LEGAL | Before Android acceptance |
| G-14 Knowledge AI | Approved provider/model/commercial terms, DPA/region/retention, review process, de-identification standard and passing injection/cross-customer/citation/cache-leak tests | LEGAL + ENG + PO | Before real data submission and launch |
| G-15 Budget/date/owners | Named accountable staff and approvers, operating/provider/storage/backup/AI budget, release date, content staffing, support coverage and contingency | PO + FIN + OPS | Before programme baseline approval |
| G-16 Complete release evidence | Every reconciled acceptance ID passed with evidence; cross-customer, financial, remote-consent and AI-leakage suites green; full EL/EN UAT and signed go/no-go | PO + QA + FIN + LEGAL + OPS + ENG | Last gate before single public launch |

## 3. Cyprus adviser brief — do not substitute software toggles for advice

Request written decisions for the actual legal entity, registration status, selling jurisdictions and product/service catalogue:

- Domestic Cyprus and cross-border B2B/B2C supplies; goods versus services/digital licenses; customer location evidence; applicable VAT/rate/exemption/reverse-charge treatment and any reporting scheme obligations.
- VIES validation applicability, evidence/date retention, corrected numbers, unavailable service behavior and later reconciliation. A VIES outage must not silently grant an unapproved VAT exemption.
- Token classification (including any voucher/prepayment treatment), issue/redemption tax point, unused tokens, cancellation, partial fulfilment, compensating token refunds and reversed payment events.
- Invoice/receipt/credit-note mandatory fields, sequence/series and gap policy, issue timing, corrections, language/currency/rounding, business/customer data and lawful archival.
- Bank/cash verification and card payment evidence are operational controls, not alternative tax regimes. Physical tools, digital products and file services may need different approved rules.
- Examples for successful sale, pending bank receipt, partial delivery, token refund, card chargeback and cross-border customer with valid/invalid/unavailable VIES result.

This pack provides neither Cyprus tax advice nor service legality approval. Obtain named qualified sign-off before encoding these rules.

## 4. Provider capability validation packs

### TeamViewer

Confirm exact product/edition/add-on/API terms against the actual account, commercial technician seats and simultaneous-session rights. Test actual intended customer devices/OS/manufacturers and technician environments, not an emulator alone. Verify device assignment, enrollment evidence, supported attended/unattended paths, native Android handoff, session start/end observability, one-use authorization mapping, forced stop/revocation and provider-console restrictions. Do not assume the general TeamViewer API or a React application grants remote-control capability. An account/device identifier alone is not enrollment or authorization.

If a device cannot safely support unattended control, use the approved attended route. If the chosen provider cannot prevent out-of-session unattended use, record unattended as unapproved rather than claiming a UI restriction protects it. Clarify and sign the actual supported release matrix.

### Payment provider

No payment provider is selected by this plan. Evaluate legal-entity/country eligibility, currencies/payment methods, authentication requirements, verified event semantics, event signature rotation/replay window, authoritative payment lookup, test/live separation, idempotency, refund and chargeback lifecycle, transaction fees/payouts and reconciliation exports. Card credit must follow the chosen provider's approved success event, not assumed naming from another integration. Manual bank/cash remains a distinct Finance workflow.

### Email, Android notifications and AI

Transactional email uses the selected SMTP relay; deployment still needs its host, sender/domain verification, credentials, and delivery checks, including SPF/DKIM/DMARC where applicable, retries, bounces, complaints, suppression/opt-out, and Greek/English templates. The mobile app implements optional Expo Push for customer/dealer sessions, with generic lock-screen text, encrypted device tokens, revocation, and receipt-aware retries. Push remains disabled until the Expo project and access token are configured, then needs physical-device delivery validation. AI provider and data-handling controls remain to be selected and reviewed for retention, region, quality, cost, rate limits, and leakage resistance before permitting customer data.

### Private object storage

Choose actual service/region with private access control, encryption, constrained grants, object versioning/retention as required, backups, audit and operational limits. Prove quarantine/scan/finalize and authorized download. “Private bucket” alone does not prove customer isolation, immediate URL revocation or recoverable file integrity.

## 5. Intended Hostinger environment and operations

General public documentation indicates Python requires a root-capable VPS environment; ordinary documented Web/Cloud shared hosting is not equivalent. The user's actual plan, ownership, region and resources are unknown. No infrastructure is created or changed by this plan.

Proposed logical topology: TLS ingress → React assets/FastAPI → private MongoDB and object store; isolated worker processing for durable outbox actions, scans and approved due work; separate staging/production and monitoring. Pin supported releases at implementation, do not use floating unvalidated dependencies. Provider callbacks must target the correct environment and be authenticated independently of customer sessions.

Transaction-capable MongoDB is mandatory for the financial design. A replica set whose members share one VPS does not provide host-failure resilience; approve actual fault domains rather than equating number of containers with availability. Do not put raw MongoDB on the public Internet. Backup location and region must match privacy/recovery approvals.

Recovery exercise must cover database and object consistency, journal/invoice/audit links, encrypted secret recovery/access, unfinished outbox jobs, provider-event replay, pending remote authorizations and reconciliation before resuming spend/session commands. Backups are not accepted until a timed restore proves the signed RPO/RTO. Financial rollback uses reconciliation and compensations, not rewriting posted events.

Required operational owners: incident commander, financial exception reviewer, remote-access revocation contact, restore operator and backup approver, content/privacy contact, provider escalation contact and bilingual customer communications owner. Define alert escalation, absence cover and change/rollback authority.

## 6. Top risks and response

| Risk | Consequence | Planned response |
|---|---|---|
| Missing V1–V5/images | False completeness, unbudgeted modules or wrong brand interpretation | Block source reconciliation; keep provisional label and obtain actual files |
| Unapproved tax/service/token rules | Financial/legal rework or unlawful sale | Adviser review before rules are implemented; signed catalogue and examples |
| No transaction-capable or resilient database topology | Double-spend/inconsistent money-token-work state or outage | Verify topology, concurrency/fault tests and real recovery evidence |
| Provider allows remote access outside authorized sessions | Consent/entitlement bypass and privacy harm | Actual console/device tests; prohibit unsupported unattended mode |
| Dealer scope missed in exports/files/jobs/AI | Cross-customer disclosure | Mandatory scoped repository and broad negative test matrix |
| Reversed top-ups after spend | Unrecorded exposure or unfair customer charging | Finance exception process and signed reversal/cancellation policy |
| AI training/index/cache misuse | Persistent leakage across customers | Minimize data, pre-retrieval ACL, human publication gate and adversarial tests |
| Unknown budget/date/provider lead times | Unachievable release promise | Scope-linked estimate after reconciliation; approve capacity and contingency |

## 7. Next actions (planning, not implementation)

1. Product owner supplies V1–V5, reference images and approved brand assets; identify exact intended Hostinger environment and existing provider account ownership without posting secrets.
2. Nominate Cyprus tax/legal advisers and accountable Finance/Operations/technical/content approvers; obtain written answers to the gate questions.
3. Reconcile source clauses, settle the proposed financial/remote/dealer policies and approve the security/data architecture.
4. Record actual provider capability/region evidence and recovery/capacity requirements; estimate scope, staffing, costs and date.
5. Review and sign the Stage 1 baseline. **Wait for explicit implementation authorization.**
