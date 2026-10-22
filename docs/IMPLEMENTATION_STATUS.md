# RTEQ OS — internal implementation status

> **Latest milestone:** [Website/CMS/SEO expansion](WEBSITE_CMS_SEO.md) supersedes the original build's CMS/SEO/Stripe/remote-request limitations below. The screenshot-matched public site, public Shop/Knowledge, reviewed CMS/media/real redirects and Stripe adapter are implemented; actual charges, transactional financial delivery and TeamViewer connection remain gated. The sections below describe the first internal build for traceability.

Updated 2026-10-22 (workspace local date). **This is an internal build, not first-public-release completion.**

The user superseded the earlier planning-only instruction by explicitly asking to investigate `http://rteqsolutions.com/` and start building, then supplied all five PDFs. No legal, tax, provider or release approval is inferred from implementation authorization.

## Sources now reviewed

All 61 PDF pages were text-extracted and read. Selected workflow/schema/security/UI pages were rendered and visually inspected. Original sources:

| Volume | Pages | Original source | SHA256 |
|---|---:|---|---|
| V1 Business & Functional Architecture | 18 | [PDF](https://customer-assets-v7afamib.emergentagent.net/job_rteq-preview/artifacts/sd54way0_RTEQ_OS_V1_Business_Functional_Architecture.pdf) | `1aecc0591be54de407e94184264f99149e889987f2ec446dcb896caa6c155d9b` |
| V2 System & Code Architecture | 10 | [PDF](https://customer-assets-v7afamib.emergentagent.net/job_rteq-preview/artifacts/ebno937i_RTEQ_OS_V2_System_Code_Architecture.pdf) | `9538b38cea92e66b695230bff111e3555d4bf2b836090b0efdf68389463c185d` |
| V3 Database & Data Architecture | 13 | [PDF](https://customer-assets-v7afamib.emergentagent.net/job_rteq-preview/artifacts/aiqx5qds_RTEQ_OS_V3_Database_Data_Architecture.pdf) | `f451e97caa59f2250257b92627275183be67c1a008e16aac6eb1f0fed0d7ddcc` |
| V4 Security Architecture | 10 | [PDF](https://customer-assets-v7afamib.emergentagent.net/job_rteq-preview/artifacts/kviok4sz_RTEQ_OS_V4_Security_Architecture.pdf) | `11449372c652172a2cfa4ee893b27a9feb56cda193086eba5441b0ef3ddca1fd` |
| V5 UI/UX & Screen Specification | 10 | [PDF](https://customer-assets-v7afamib.emergentagent.net/job_rteq-preview/artifacts/2gmixnse_RTEQ_OS_V5_UI_UX_Screen_Specification.pdf) | `26a7f54a24b2ae7c36f32263f9801ee72bca4fea6fb535a5093e7af0806e2def` |

The actual website homepage was inspected in a browser, including its logo, orange/black identity, five vehicle images, Greek navigation and service descriptions. The site's direct `/services`, `/about`, `/contact` requests returned HTTP 500 during inspection; `/company` was its actual menu destination. Only observed homepage content plus the PDFs informed imported/adapted copy. Existing portal marketing claims do not constitute proof of a working provider integration. No changes were made to the existing external website.

Logo and photos are copied into `frontend/public/brand/`. Their published use on the source website plus the user's reuse instruction permit this working migration; formal release image-rights evidence remains in the gate register.

## Working in this internal build

- React + TypeScript web experience: branded bilingual public website, service/category pages, company page, product catalogue with enquiry flow, public contact capture and custom published CMS pages.
- MongoDB-backed CMS: EN/EL homepage copy, logo/image URLs/accent, public navigation, page/product/training/brand/blog-post/blog-category drafts and publication, media metadata, SEO fields, and review/history/restore. Blog posts can be categorized and receive stable `/blog/...` routes; blog content is included in public navigation, sitemap and server-rendered metadata. Published editorial entries require both languages. Server-side access permissions are not editable through menu visibility.
- Fixed owner identity `malin.petkov@outlook.com`, one-time owner setup with user-chosen password and mandatory authenticator MFA. Customer registration/sign-in; hashed session cookies, session viewing/revocation, idle expiry, live permissions and CSRF checks.
- CRM create/edit/status history and the 15-domain Customer 360 workspace. CRM search is permission-scoped across customer identity/location, tool and device serials, TeamViewer IDs, invoice numbers and ticket numbers; the list includes status, owner/dealer, country, technician and customer-type filters, plus permission-aware active-license and open-ticket counts. The list now uses stable keyset pagination with a per-user, query-bound signed cursor and a load-more control. Customer-owned records remain scoped. No seed business/customer/revenue claims.
- Support: technical entitlement checks, separate product enquiry, tickets, assigned-work visibility, staff claim/status updates, replies/internal notes (hidden from customers), portal conversations and persisted website enquiries.
- File Services: configurable bilingual catalogue, token prices, original-file requirements and required dynamic text fields; draft order snapshots; private object upload with SHA256 and opaque keys. **Uploads remain quarantined without a scanner.** No UI or API claims clean delivery.
- Shop inventory: role-scoped stock counts for tracked physical products and variants; public Shop and POS show availability; audited reasoned manual adjustments use optimistic revisions, idempotency keys and database transactions; movement history is visible to authorized inventory staff. Sales reservation, checkout deduction, warehouse locations, valuation and returns/restocking remain incomplete.
- Shop order workspace: scoped and paginated order search by order/customer text, dealer, product, assigned staff, payment/fulfilment status and date; order details show preserved line, payment, invoice and shipping references; authorized staff can save revision-checked internal notes with audit history. Order fulfilment transitions, returns and provider-confirmed refunds remain incomplete.
- Sales follow-up tasks: scoped representative/manager task lists, due-date and overdue filters, linked opportunities, manager assignment, revision-checked completion/reopening and audit events. Quote sending and customer acceptance remain gated until tax, provider and authenticated delivery requirements are defined.
- Wallet: pending bank/cash funding requests, Finance visibility, zero-value new wallet and ledger read surface; protected transaction command implementation cannot post money/tokens on this standalone environment. No direct wallet-edit endpoint.
- Accounting workspace: Finance-scoped invoice, payment, allocation, credit-note, expense, funding-request and refund-request lists; filter-bound signed keyset pagination; search/status/date filters; audited receivables totals, exception counts, per-currency aging buckets, and provider-failed payment counts; bilingual review surface; idempotent tax-pending invoice drafts, tax-unverified expense drafts and issued-invoice-linked credit-note drafts. Invoice, expense and credit-note drafts support audited revision-checked edits or reasoned voids. Finance approvers can confirm or reject pending manual receipts with MFA and a different-user review; invoice-linked confirmations allocate against the verified open balance atomically with invoice status/revision updates. Verified unallocated receipts can be split across invoices or allocated partially, with request idempotency, balance caps, audit and revision checks. Card/online confirmation stays provider-only. Confirmation/allocation are fail-closed behind transaction-capable MongoDB and signed Finance/tax/lawful-catalogue approvals. Drafts do not post money. Finance is built into RTEQ OS; external accounting package sync/export is out of scope by user decision. Statutory invoice/credit-note issue, expense posting/approval, provider reconciliation and external accountant access remain incomplete.
- Consent: customer-controlled RTEQ email-marketing opt-in/out event history; marketing audience count and draft campaigns only. Curated knowledge draft/publication with administrator approval; customer only published articles.
- RTEQ AI Assistant: public visitors can ask questions grounded only in shared customer-facing Knowledge Base articles approved for AI and published on the website; authenticated customers and staff also have scoped natural-language Q&A, citations, verified account context and customer-confirmed support escalation. Staff can propose corrections from current answers as linked Knowledge Base drafts; authorized review/redaction and approval index them for future retrieval. Public chat has no account context or escalation, stores no visitor transcript server-side and rate limits anonymous requests. This is RAG learning, not automatic publication or model fine-tuning. Generation remains off until the owner configures, validates and enables a provider.
- Real scoped counts/CSV export, audit events, user disabling/revocation, admin capability status and session management.
- Operations dashboard: exact permission-scoped open-ticket, queued-file, active-customer and unread-conversation counts; support-state breakdown; separate ticket/file and remote-request queues; unread website-enquiry count; accounting exception counts; recent customer list; assigned ticket/file workload by technician; today's internal appointments; 30-second refresh while visible; 7/30/60/90-day and expired-today license counts that link to permission-scoped CRM filters; and the five soonest active update/support/subscription licenses expiring within 30 days. Appointments are timezone-aware internal records with overlap checks and audited completion/cancellation; external calendar sync, reminder delivery and technician availability are not configured.

## Database and security implementation boundaries

`initialize.py` maps V3 entity names to collections, adds unique/reference-query indexes and selected database JSON-schema validators (users, customers, wallets, journal entries, sessions, audit and file metadata). Creating an empty collection is **not** completion of that domain.

`core.py` centralizes capability evaluation, explicit-deny precedence, active dealer contract plus grant checks, customer-scoped queries and authorization audit. Current routes use response schemas excluding ObjectId/private storage paths. Role definitions are server-side; full fine-grained role-management/contact-permission UI is not implemented yet.

`auth.py`: Argon2 password hashing, minimum 12-character password policy, temporary rate limits, encrypted TOTP seeds, expiring limited-attempt challenges and replay checks, random session tokens stored hashed, HttpOnly/Secure/SameSite cookies, session revocation and staff MFA. Email ownership verification, email OTP/reset, recovery codes and 30/60/90-day trusted-device flows remain pending. This implementation does not claim complete V4 compliance or an independent security audit.

CSRF RCA: the preview proxy rewrites the incoming Origin. The verified rewritten origin is explicitly configured in `TRUSTED_PROXY_ORIGINS`; `APP_ORIGIN` is also allowed. A correct CSRF token remains mandatory. No wildcard origin or trust of arbitrary Host/Forwarded headers was introduced. Production must configure its own trusted origin set.

Private managed object storage is real and server-proxied; initialization returned 200 and a quarantined-upload test passed. The provider's current API has no physical delete; lawful erasure/retention design needs a verified deletion-capable production arrangement before release. Never describe soft-delete alone as GDPR erasure.

Application-level append-only financial/audit commands do not make MongoDB administratively immutable. Production database credentials/collection privileges, independent tamper evidence, audit retention, restore drills and infrastructure hardening are remaining obligations.

Frontend CSP restricts sources and rejects objects/base/form exfiltration. Development retains `unsafe-eval` for the dev build; remove it with the production static-serving security-header configuration. Starter third-party analytics were removed from the HTML. The development tooling is not part of the production bundle.

## Explicitly NOT operational yet

1. Card payments/checkout, legally finalized invoices/credit notes/expenses/allocations and full accounting reconciliation. The Finance workspace currently provides scoped reads, summary totals and pending review surfaces only.
2. Transaction-backed wallet reserve/capture/compensating refund/reversal, full file fulfilment/revision workflow, malware clearance and delivery. Current financial commands fail closed on the standalone DB and additionally require signed tax/wallet/catalogue approvals; no signed approval exists.
3. TeamViewer sessions, enrollment/revocation/provider handoff and Android native application/package. The remote endpoint explicitly refuses to start; a stored device ID does not authorize access.
4. Email integration, inbound shared mailbox matching/threading, push notifications, campaign sending/scheduling, durable outbox processing/operational retry UI.
5. AI live-provider enablement, vector retrieval, approved de-identification workflow and leakage/answer-quality evaluations. The question-answer gateway and approved-content BM25 retrieval are implemented in code; generation remains off until a provider is configured and explicitly enabled. Staff corrections enter the existing knowledge approval workflow before they can inform future answers.
6. Full dealer contract/ownership transfer/delegation/pricing UI, multi-contact permissions, technician skills/SLA/routing, and CRM search performance acceptance at production-scale data volumes. Customer 360 now also includes staff-reviewed classification of ambiguous legacy licenses into update, support or other-subscription records; original rows remain read-only and incomplete coverage is held suspended.
7. Core CMS blog/category management, public navigation, SEO metadata/rendering, sitemap/robots and HTTP 301/302 redirects are implemented. Remaining CMS work includes a richer layout builder and other editable business configuration; see [WEBSITE_CMS_SEO.md](WEBSITE_CMS_SEO.md). SEO indexing remains disabled pending owner approval.
8. Whole-platform backend-managed business/security configuration. Current editorial content, branding and navigation visibility are editable; not every UI string/structural layout or policy setting is yet editable. Protected security/financial constraints must remain server-enforced.
9. Verified Hostinger staging/production topology, replica-set failover/backup recovery, full accessibility/localization/penetration testing and all legal/provider/commercial sign-offs.

None of these are accepted post-launch deferrals. They remain requirements before the one public release.

The Operations Center stores internal appointments to satisfy V1's scheduling requirement. Records use UTC timestamps plus an IANA timezone, link to a customer and optional support ticket, prevent conflicting scheduled times for the same technician/customer, and audit completion/cancellation. Calendar-provider sync and appointment reminders remain unavailable until separately specified and configured.

## Verification evidence

- `/app/test_reports/iteration_2.json` found a critical shared CSRF origin mismatch, fixed and retested.
- `/app/test_reports/iteration_3.json`: 12/12 serial API regression tests passed after correcting test-harness missing CSRF/multipart headers; verified owner setup/MFA, customer registration and denial boundaries, CMS, file quarantine, pending funding, knowledge/marketing/report paths. This is limited integration coverage, not proof of every V4 negative matrix.
- `yarn tsc --noEmit` passed; final `yarn build` compiled successfully without warnings after resource-effect refactor.
- Browser checks: public EN/EL routes, contact, registration, initial mobile navigation/no page overflow, owner MFA → Operations → CMS save/restore → Greek workspace → logout. Final desktop screenshots confirmed workspace opacity 1 and readable contrast. Full mobile keyboard/screen-reader/Greek matrix remains a release test obligation.
- Final owner credentials are **not** preassigned. Temporary QA accounts are removed; the genuine owner chooses password/authenticator during setup. See `memory/test_credentials.md` for non-secret QA procedure.
- Final regression after database validators: **12/12 passed**, JUnit `test_reports/pytest/pytest_final.xml`. Native validators confirmed on seven sensitive collections. Final TypeScript/build both pass without warnings. Targeted QA cleanup confirmed no test users/customers/campaigns/enquiries/products/pages/services remain; audit history is retained. Owner setup is unclaimed.

## Next internal milestones

1. Owner completes account setup and reviews imported content/catalogue/legal notices. Appoint tax/legal/Finance approvers and verify providers/hosting.
2. Establish approved transaction-capable topology, malware scanner and financial policies; complete token → item fulfilment → delivery/refund plus ticket → authorized provider session.
3. Complete every outstanding PDF module, Android, bilingual and security matrix, then close all release gates before public launch.
