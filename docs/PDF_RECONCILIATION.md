# V1–V5 reconciliation and implementation traceability

> **2026-10-03 expansion update:** current V1 CMS/SEO, V2 rendering/payment adapter, V3 publication/redirect data and V5 editor/remote/file-screen progress is detailed in [WEBSITE_CMS_SEO.md](WEBSITE_CMS_SEO.md). Original table rows below retain the earlier first-build disposition; they are not the current feature ledger. No whole-release/security-compliance approval is implied.

Updated 2026-10-19. Sources/hashes: [implementation status](IMPLEMENTATION_STATUS.md). This document replaces the earlier “sources missing” state, not the requirement for owner approval.

## Precedence and resolved design conflicts

| Source conflict | Explicit resolution | Status |
|---|---|---|
| V2 pp2–3 Next.js/TypeScript backend + Supabase/PostgreSQL vs current brief React/TypeScript + FastAPI/MongoDB | Preserve modular domain contracts, use React TypeScript web with FastAPI `/api/v1`, MongoDB and private objects. Public SEO rendering must be separately completed; a SPA is not equivalent to V2 ISR. | Applied for implemented domains; SEO pending |
| V3 SQL tables/foreign keys/NUMERIC/JSONB/pg_trgm | Stable string UUID domain IDs, typed schemas + service relationship checks, scope-leading indexes, integer minor money/token units, validated dynamic objects; escaped indexed basic search now, advanced multi-entity search later. | Partial implementation; no claim every table workflow exists |
| V4 §5 pp5 RLS SEC-RLS-001–003 | No direct client DB/data API. Mandatory server-derived capability + customer/dealer/assignment predicate; explicit scoped retrieval before object authorization. Server-only DB/provider credentials. Negative API tests replace SQL policy tests. | Applied to current endpoints; full negative matrix pending |
| V1 p3 “unrestricted” Super Admin | Explicit staff capabilities and audited administrative access do not bypass MFA, consent, entitlement, approved Finance workflow or customer boundaries. | Applied |
| V1 p9 default €1 = 1 token | Record as source-proposed commercial default, **not approved legal/tax policy**. Funding requests are pending token amounts, not paid receipt or exchange-rate confirmation. | Decision open |
| V1 p10 reserve/deduct unspecified | Current brief proposes reserve at submission/capture by fulfilled item; signed cancellation/partial-work/reversal policy required. | Financial posting gated |
| V1 p8 entitlement override possibility | No bypass policy enabled without explicit approval; technical ticket requests require active entitlement. Sales enquiries are separate. | Applied conservative policy |
| V4 pp3 email OTP initially/authenticator later | Authenticator TOTP enforced for all staff now, encrypted seeds and replay protection. Email OTP, recovery and trusted-device UX still required later. | Stronger available factor, not full auth completion |
| V4 p9 RPO≤1h/RTO≤4h example | Treat as proposed example only, not signed target or achieved recovery capability. | Approval and measured drill pending |
| V5 p2 light-blue/steel optional orange | Follow user-confirmed live RTEQ black/orange identity; light operational surfaces and restrained accents. | Applied |
| V1/V5 app and source-site portal marketing | Native React-based Android support app remains required; mobile-responsive web is not reported as native Android completion. No VIN scanning. | Native implementation pending |
| “Everything controlled from backend” | Current editable CMS/settings plus server rules; never allow an editorial menu setting to grant data access or enable unsafe financial/remote operations. Structural/policy editing still incomplete. | Partial, explicit backlog |

## Functional requirement ID coverage

Source IDs below are preserved exactly; they are not the same IDs as the earlier provisional acceptance checklist (e.g. `FIL-001` versus `FIL-01`). “Partial” means the whole requirement has NOT passed release acceptance.

| PDF source | Requirement IDs / section | Current disposition and implementation/evidence |
|---|---|---|
| V1 pp2–3 | BUS-001, BUS-002, BUS-003, BUS-004 | Customer links/status/history, independent consent, branded dialogs implemented. Full historical integrations/dealer workflow partial. `crm.py`, `Elements.tsx` |
| V1 p4 | USR-001, USR-002, USR-003 | Server role unions/direct grants/deny precedence, assigned technician and contract/grant-based dealer predicate implemented. Role UI and full dealer matrix pending. `core.py` |
| V1 p5 | OPS-001, OPS-002, OPS-003 | Dashboard has exact permission-scoped support/file/customer counts, support state breakdown, unread portal and website-enquiry counts, 7/30/60/90-day and expired-today license counts with CRM filters, accounting-exception summaries, a scoped remote-request queue, recent customers, assigned ticket/file workload and today's internal appointments. Queue items deep-link to their modules; customer links appear only within customer-read scope. It refreshes every 30 seconds while visible. Email-provider inbox, live remote sessions and technician availability are not represented as active. `admin.py`, `operations.py`, `support.py`, `Dashboard.tsx`, `crm.py`, `Customers.tsx` |
| V1 p6 | CRM-001, CRM-002, CRM-003 | Customer list/status/edit and the 15-domain Customer 360 are implemented. Protected CRM search now spans customer identity/location, tool/device serials, TeamViewer IDs, invoice numbers and ticket numbers; status, owner/dealer, country, assigned technician, customer-type and permission-gated license-expiry filters are available. Permission-aware active-license and open-ticket counts appear in results; remaining financial summary reconciliation is partial. `crm.py`, `Customers.tsx` |
| V1 p7 | TOL-001, LIC-001, DEV-001 | Tool/device/entitlement records and support date checks implemented; global serial policy overrides/product-tier resolution and Android readiness pending. |
| V1 pp8–9 | SUP-001, SUP-002, SUP-003, SUP-004 | Entitlement gate and tickets/internal notes/status/claim work. Skill routing, remote popup/session/provider integration pending; no remote credentials collected. `support.py` |
| V1 p10 | FIL-001, FIL-002, WAL-001, WAL-002, FIL-003 | Service builder, dynamic required text validation, price/schema snapshot drafts, real private quarantined upload implemented. Rich field UI, paid submission, immutable posting/fulfilment/refund/versioned delivery blocked/pending. `finance_files.py`, `storage.py` |
| V1 p11 | FIN-001, FIN-002, FIN-003, FIN-004 | Invoice list and pending funding surface only. Invoice issuance/numbering, provider webhooks/payment and credit notes not implemented. No paid-status spoofing path exposed. |
| V1 p12 | COM-001, COM-002, COM-003 | Portal conversations have per-user read markers and feed an exact unread-thread count; website enquiries have a staff read marker and unread count. Portal replies and public enquiry capture work. Inbound provider email, ambiguity review, email-to-ticket, delivery, and merged customer timeline pending. `support.py`, `admin.py`, `operations.py` |
| V1 p13 | CMS-001, SEO-001, SEO-002, SHP-001 | Page/product bilingual drafts/publication/prices, slugs and recorded redirects work. Blog/category CRUD, actual 301 delivery, full SEO and checkout-accounting posting pending. `cms.py`, `Cms.tsx` |
| V1 pp13–14 | MKT-001, MKT-002, MKT-003 | Purpose/channel/sender/source customer consent events and opt-out update available; no implicit dealer consent. Campaign draft/audience count only, no send path. Expanded per-contact consent/suppression-at-send pending. |
| V1 p14 | POR-001, POR-002, POR-003 | Own-account portal/API and audit implemented for current routes; contact-level permission bundles and complete portal modules pending. |
| V1 p15 | APP-001, APP-002, APP-003 | No VIN scanner presented. Native app, support queue push/refresh, TeamViewer Android preparation pending. |
| V1 pp15–16 | NOT-001, DIA-001, DIA-002 | Custom forms/confirmations and separate marketing consent implemented in current paths; full notification preferences/security alerts and remote consent dialog flow pending. |
| V1 p16 | AI-001, AI-002, AI-003 | Public visitors can ask questions grounded only in shared customer-facing articles approved for AI and published on the website; authenticated customers and staff can ask natural-language questions with scoped verified account facts, citations and customer-confirmed support escalation. Staff corrections create linked Knowledge Base drafts; approval/redaction is required before future retrieval uses them. Public chat has no account access/escalation and stores no visitor transcript server-side. Generation stays off until a provider is configured, tested and enabled. Vector retrieval, model fine-tuning and live leakage/quality acceptance remain pending. `ai_gateway.py`, `ai_knowledge.py`, `AiAssistant.tsx`, `PublicAiAssistant.tsx`, `AiKnowledge.tsx` |
| V1 p17 | RPT-001, RPT-002, RPT-003 | Actual scoped basic counts and staff CSV export with formula neutralization; richer filters/date ranges/customer downloads/async expiring exports pending. `admin.py` |
| V1 pp17–18 | ADM-001, ADM-002, ADM-003 | Editorial config audit/session/user status and masked integration status implemented; secret inputs/rotation and complete business/security configuration pending. No raw provider secret response. |
| V2 pp2–3 | ARC-001, ARC-002, ARC-003 | Server authority and modular typed web/FastAPI contracts implemented. Asynchronous durable file-scan/email workers not completed; bounded upload uses thread offload. |
| V2 p5 | EVT-001, EVT-002, EVT-003 | Outbox collection and some event writes exist; transactional financial outbox gated. Durable dispatch, idempotent consumers and dead-letter UI pending. |
| V2 p6 | Search architecture | CRM search returns only customers in the caller's server-derived scope and checks each related domain permission before searching linked records. Exact identifier indexes and normalized phone search support the query path. Stable keyset pagination now uses a signed cursor bound to the current user and filters; each page re-derives authorization scope. Production-scale search performance acceptance remains pending. `crm.py`, `initialize.py`, `Customers.tsx` |
| V2 p7 | REM-001, REM-002, REM-003 | Provider secrets server-only rule retained, remote launch unavailable. Complete provider adapter/session state/events pending. |
| V2 p10 | OBS-001, OBS-002, OBS-003 | Request IDs/structured errors and no raw credential request logging; infrastructure alerts, automated sensitive-log scans and monitoring acceptance pending. |
| V4 pp3–4 | SEC-AUTH-001, SEC-AUTH-002, SEC-AUTH-003, SEC-AUTH-004 | Argon2/TOTP staff MFA, limited challenges, hashed secure sessions, revocation and idle expiry implemented; trusted devices/recovery/reset/email verification pending. `auth.py` |
| V4 pp4–5 | SEC-AUTHZ-001, SEC-AUTHZ-002, SEC-AUTHZ-003 | Current routes check server permissions and scope, navigation not authority, live user lookup/status revocation implemented. Full source-specified contact/field-level policy matrix pending. |
| V4 p5 | SEC-RLS-001, SEC-RLS-002, SEC-RLS-003 | Rewritten explicitly above for MongoDB server scoping; tested customer detail/wallet/admin denials and selected nested flows. Full cross-dealer/object/storage/aggregation matrix still required. |
| V4 p6 | SEC-FIN-001, SEC-FIN-002, SEC-FIN-003 | Client cannot credit wallet from funding request; Finance/MFA/self-approval guards and transaction gate implemented. Full verified provider/compensating financial flow and thresholds pending. |
| V4 p7 | SEC-REM-001, SEC-REM-002 | No remote session is falsely issued; no remote credentials exposed. Real token replay/closed-session/consent enforcement requires provider integration and tests. |
| V4 p10 | SEC-IR-001, SEC-IR-002 | Audit records and session revoke endpoint present. Key rotation, incident exercises, enforced retention and independent tamper protection pending. |
| V5 p4 | CRM List & Search | Search field covers customer/VAT/email/phone/location and permitted tool/device/TeamViewer/invoice/ticket identifiers; filters cover status, owner/dealer, country, assigned technician and customer type. Rows show permission-aware active-license/open-ticket counts and route ticket matches to the scoped ticket workspace. The list continues through stable keyset cursor pages. `Customers.tsx`, `crm.py` |
| V5 p10 | UX-ACC-001, UX-ACC-002, UX-ACC-003, UX-ACC-004 | Custom Radix dialogs, focus indicators, text statuses, responsive tables/sidebar and improved contrast implemented. Partial browser/mobile checks passed; full WCAG/keyboard/screen-reader matrix pending. |

## V3 data-domain mapping (all 15 sections retained)

| V3 section/pages | MongoDB replacement | Implementation state |
|---|---|---|
| §1 p2 standards | UUID strings, UTC ISO dates, created/updated/version envelope; integer minor units; no ObjectId response | Applied to current models |
| §2 p3 identity/permissions | users, organizations, role capability bundles, grants/denials, hashed sessions | Basic identity live; full role/membership administration pending |
| §3 pp3–4 CRM | customers, contacts, consent/status events, explicit owner_org_id; contacts/reference queries scoped | Current basic CRUD live; merge/import/ownership transfer/private note/document workflows pending |
| §4 pp4–5 assets | vehicles, products, customer_tools, devices; UUID customer references | Basic scoped creation/read; full edit/serial uniqueness/link policy pending |
| §5 pp5–6 entitlements | entitlements dates/status; authoritative support check | Customer-wide support implemented; tool/product/tier event lifecycle pending |
| §6 pp6–7 support/remote | tickets/messages; reserved remote/session event collections | Tickets work; remote provider session unavailable |
| §7 p7 service builder | file_services with typed price and embedded validated fields | CRUD/dynamic text UI live; full field-type builder pending |
| §8 p8 file work | file_orders with embedded item snapshots; separate private file_assets | Draft/real quarantined upload live; fulfilment/capture/refund/delivery pending |
| §9 pp8–9 wallet | wallets cache plus wallet_entries; atomic commands require replica-set transaction and signed policies | Zero wallet/pending receipt workflows live; posting unavailable here |
| §10 pp9–10 accounting | invoices/lines/payments/allocations/credit_notes collections | Read surfaces only; legal model/commands/gateway pending |
| §11 pp10–11 communications | conversations/communications, per-user conversation_reads, notification collection boundaries | Portal messaging and user-specific read markers live; email/push/notification delivery pending |
| §12 p11 CMS/shop/marketing | settings localized config, cms_pages/products, redirects, campaigns | Editorial pages/products/draft campaigns live; blog/SEO/checkout/send pending |
| §13 pp11–12 audit/security | audit_events, sessions/challenges/rate limits, encrypted TOTP; trusted_devices reserved | Basic audit/security live; trusted device lifecycle/retention pending |
| §14 p12 indexes | scope/time and unique business indexes; escaped text searches without pg_trgm | Customer and related-identifier search indexes are in place, with a stable created-time/id index for keyset pages. Cursor pagination is implemented; larger-scale query-plan and performance work remains pending |
| §15 p13 retention | scoped soft-delete metadata and protected financial endpoints; configurable production retention required | Private storage physical deletion/retention and legal anonymization pending |

**V1 Operations Center appointment addition:** Internal appointments store customer, assigned technician, UTC start/end, IANA timezone, duration, purpose and an optional support-ticket link. Scheduling checks for time overlap, and status changes are audited. This does not connect an external calendar or send reminders.

## Unnumbered V2/V4/V5 sections remain acceptance scope

V2 §4 API idempotency/concurrency and pagination performance acceptance, plus §§6–14 search, storage, remote/email/payment/SEO/AI, CI/CD and observability, are not waived by the enumerated requirements table. CRM cursor pagination is implemented, but its production-scale query plan/performance acceptance remains outstanding. V4 §§3,7,9–13 session trust, scanning, CSRF/CSP/rates, edge/secrets/network, fraud signals, backups and incident response remain acceptance obligations. V5 §§1–17 screen composition, full Customer 360, three-zone support, service field editor, accounting, inbox, campaigns, CMS SEO/blog/media, profile/settings, portal/mobile and dialog variants remain required before release.

No claim is made that creating navigation items, database collection names or a disabled integration card completes those modules. The earlier 63-item provisional checklist remains useful as a top-level gate checklist; this source mapping exposes the additional detailed work rather than silently marking it complete.
