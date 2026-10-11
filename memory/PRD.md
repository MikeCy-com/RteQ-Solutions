# RTEQ OS — product requirements and planning memory

**Updated:** 2026-10-03
**Mode:** INTERNAL IMPLEMENTATION AUTHORIZED by subsequent user instruction. No public-release approval.
**Planning pack:** [docs/planning/README.md](../docs/planning/README.md)

## Current status — supersedes historical planning-only statements below

### Active work — separate Shop and Customer 360° requirements recovery

- User approved P0: finish Shop/CMS separation, preserve existing product IDs/URLs, then implement Customer 360° and remove duplicate customer navigation; test frontend and backend. P1: legacy-device migration review and managed Resend transactional emails. P2: full verified TeamViewer workflow.
- Saved prior audit: `docs/SHOP_CUSTOMER360_AUDIT.md`. Partial untested catalogue/policy files exist (`backend/shop_catalog.py`, `backend/shop_policy.py`); this is not a completed Shop implementation.
- Complete Customer 360° brief has now been supplied again and preserved in `docs/CUSTOMER360_REQUIREMENTS.md`. It is the authoritative detailed requirement source, including 15 customer domains and 18 acceptance tests. The separate **Complete Shop Module Implementation Brief is still awaited**, per the user's choice to resend both briefs instead of implementing from the audit alone.
- No application behavior or database records changed during requirements recovery. Next: receive/preserve Shop brief, inspect actual code/schema/permissions against both documents, report reuse/consolidation/migrations, then implement controlled stages.
- Keep Shop a separate main module; Customer 360° references authoritative domain records. Guest checkout stays disabled. Financial posting/transaction-dependent checkout remain blocked pending approved Cyprus tax/invoice/wallet policies and transaction-capable infrastructure. No simulated provider success.
- Testing caveat: iteration12 passed 8/8 isolated AI checks but authenticated preview UI checks were blocked by missing disposable credentials; it also identified a malformed-staff-record MFA error for follow-up. Do not describe all previous work as fully verified. Preserve the real owner account and credentials.

### Latest milestone — customer onboarding and all-role profile security (2026-10-03)

User reported “Unable to add New customer” and requested a popup with **Add via VIES automatically first**, **Add manually below**, plus editable super-admin profile/password/authenticator/name/phone/email. Clarified: country+VAT lookup, review then complete missing fields; manual unverified fallback on VIES outage; same self-profile behavior for every role, with password+MFA step-up where an authenticator is enabled and no OTP requirement for ordinary non-MFA profile editing. Email ownership verification is deliberately separate.

Implemented `CustomerOnboarding.tsx` method picker, official EC REST VIES adapter/evidence cache (`backend/vies.py`), safe missing/unavailable/invalid states, required contact completion, field-level errors, idempotent zero-wallet CRM creation, and clearing stale customer-list filters after save. Server trusts only matching current actor-owned evidence; manual fallback never claims VAT verified and no tax exemption is inferred. API URL is in backend env; no VIES key is required. Existing customer editing preserved.

Shared `ProfilePage.tsx` at **/workspace/profile** and **/portal/profile**, accessible by header avatar/sidebar name/My profile. All roles edit their own name, phone, photo, job/bio/address/country/postcode, language/timezone. Existing customer marketing consent preserved. Server rejects roles/grants/ownership/security-field mass assignment. Photo stored privately/reencoded with authenticated self-only access.

`backend/profile.py`: password/email changes and authenticator replacement require current password + fresh current TOTP when enabled/required. Old authenticator remains valid until the new setup is confirmed. Optional customer/dealer MFA enroll/disable works; staff cannot disable mandatory MFA. Sensitive changes increment user.security_version, immediately invalidate older sessions/challenges and rotate the initiating browser cookie/CSRF. Temporary MFA secrets encrypted/session-bound/expiring/attempt-limited. New login email remains explicitly unverified; no email delivery/ownership proof invented. Lost-factor/forgotten-password recovery remains separate unfinished scope.

**Owner now exists:** do NOT use bootstrap owner setup or touch the genuine owner's password/email/MFA/session/profile in testing. Original owner email was malin.petkov@outlook.com; future self-service email changes are intentional, so persistent owner identity is `bootstrap_owner` + user ID, not an assumption that env OWNER_EMAIL must always remain the login address.

Verification: testing agents iteration7 **12/12**, iteration8 **8/8**, iteration9 **1/1** API checks passed. Actual manual onboarding/filter reset and profile UI verified by agents. Iteration8 corrected a JSX closure error in the added marketing preference; final build/typecheck clean. Iteration9's valid-VIES browser automation stalled on tooling, while API evidence-save passed; main-agent screenshot pass then completed full valid-evidence autofill/review/save/persist using the same strictly QA actor-owned fixture. **VIES deterministic provider tests used MOCKED/seeded test evidence only; runtime official integration is not mocked.** Official synthetic endpoint smoke was separate and never treated as genuine business verification. Final exact-ID cleanup confirmed owner preserved and QA users/checks/customer/wallet/session residues zero. Full detail and boundaries: `docs/CUSTOMER_ONBOARDING_PROFILE.md`.

Next relevant task: actual email ownership verification and approved account recovery. Preserve original financial/remote/legal/public-release safeguards and do not confuse profile completion with whole-platform release readiness.

### Latest milestone — screenshot matching, public Shop/Knowledge and expanded CMS (2026-10-03)

User reported mismatch with uploaded full-page reference, missing obvious Shop and public Knowledge, requested full-content CMS control, reviewed publication, documented SEO URL structure and continued financial/file/remote work. User chose **Stripe through future-switchable provider adapters**, **remote consent/authorization now but actual TeamViewer blocked until verified**, and **verified existing public content only; new entries/prices/articles in review**.

Implemented reference-matched black/orange workshop hero and complete section/sidebar/footer structure; dedicated Shop and Knowledge, Products/detail/cart, public categories/articles/search, training-interest/brand/support routes, bilingual `/el` paths. Generated workshop/training photographs are illustrative; TOPDON manufacturer images are source-backed. Existing RTEQ service summaries public; sourced Phoenix Smart product is **draft, no invented price/stock**, not auto-published.

CMS V2: homepage sections edit/reorder/hide/add, bilingual fields/images/CTAs, footer/social/legal/contact, public menu CRUD/reorder, protected menu visibility, page/product/article/training/brand/category management, media decode/reencode/alt/archive, translations, page SEO, real redirects, revision history/draft restoration. **Drafts preserve live publication snapshots; submit + authorized review/publish required**. Marketing cannot publish. Legacy direct CMS mutations410 prevent bypass.

SEO: actual server-delivered metadata/public content, canonical EN/EL hreflang/OG/JSON-LD, real HTTP301/302/404, sitemap/robots, noindex controls. Shared `frontend/seo-middleware.cjs` used in preview and supplied `website-server.cjs`; external hosting MUST preserve that route/HTML behavior, not unconditional SPA fallback. Strict per-response HTTP CSP nonce resolves edge challenge injection; optional development visual editor disabled by default because it caused invalid option markup. No script `unsafe-inline` relaxation.

Stripe CY sandbox provisioned; keys server env. `Gateway` registry, authoritative quote/cart/checkout identity/idempotency, verified events/provider retrieval/minimal status, provider-preserving order records and admin selection exist. Actual key mode checked against configured mode. **Tax calculation-only selected, pending verified business address; checkout disabled; no successful charge verified.** Future providers require real adapters before selection. Claim link in authorized Payments admin. Do not ask for Stripe keys or invent tax address. Physical tools only currently; card token-package funding/complete invoice/shipping/refund acceptance still outstanding.

File UI/API: claim, output upload, conditional draft cancel, per-item transaction-bound fulfilment, capped token refund request/Finance maker-checker review. **Standalone MongoDB + unsigned financial policies + no scanner still block real reserve/capture/refund/delivery**; never claim full financial flow acceptance. Remote requests: eligible ticket/device → customer-specific consent → assigned technician/MFA 5-minute authorization → actual start remains503 until TeamViewer verified; revoke and foreign/unattended-denial paths verified. Own-device creation available in portal.

Verification authority: testing_agent iteration4 independently confirmed user-reported Shop/Knowledge discoverability desktop/mobile ENEL; found preview markup/CSP issues. Iteration5 after fixes: **13/13 backend tests**, actual owner-authenticated CMS UI draft→publish→restore, revision isolation, marketing-denial, real redirects/SEO/media and remote consent passed; no functional/hydration/CSP defect reproduced. Build/typecheck clean. Remaining rapid-navigation Cloudflare/in-flight request aborts are nonfunctional diagnostics, not failed user flows. Temporary QA owner/accounts cleaned; source content and genuine product draft retained. See `docs/WEBSITE_CMS_SEO.md` and `test_reports/iteration_5.json` for exact boundaries and evidence.

Final-state verification: earlier test cleanup left a QA headline, /shop noindex override and exact QA identities/redirects. Restored the verified original publication from `site_history` with a new version and explicit cleanup audit, removed only identified QA rows, removed unsafe broad cleanup helper, strengthened pytest teardown. **testing_agent iteration6 independently passed12/12 read-only checks** with screenshots: original reference headline, public Shop/Knowledge EN/EL/mobile, actual sitemap/robots/canonicals/404, no QA residue, owner setup available, source-import TOPDON draft retained. Detailed final report `test_reports/iteration_6.json`. A final CSS image-fit adjustment uses contain to keep the featured actual product fully visible.

**Next P0:** owner reviews/publishes genuine catalogue and prices; supplies verified Stripe Tax business address/claims account and qualified tax/legal approvals; transaction-capable DB and scanner; validate real charge and complete ledger/delivery/refund end-to-end; verify TeamViewer credentials/device/session boundaries. **P1/P2 prelaunch:** native Android, email/shared inbox/push/outbox, reviewed AI/RAG, full invoices/credit notes/reconciliation, advanced dealer/contact/role/licensing, scheduled publishing and remaining reporting/operational settings; whole bilingual/accessibility/security/recovery acceptance. Original release safeguards remain unapproved. Do not label the entire OS complete.

The following “first connected internal build” section is retained as historical progress; current details above supersede its older CMS/SEO/provider statuses.

The user subsequently requested: “investigate this website: http://rteqsolutions.com/ is just the treq website not os. you can take the logo, colors from there, as well and content. enything in the front end must be controled from the back end. After seeing this website start building, implement database as provided pdf, secutiry as provided pdf or even better.” They confirmed **all website and portal content/configuration** should be backend-managed, then supplied V1–V5 PDFs. Owner identity explicitly **malin.petkov@outlook.com**.

All 61 pages were extracted/read and representative pages rendered/viewed. Live website brand/logo/vehicle images and homepage copy were inspected/imported; some external source subpages failed with HTTP 500. No change was made to the original external website. Original PDF URLs, hashes, actual clause mapping and outstanding requirements: [PDF_RECONCILIATION.md](../docs/PDF_RECONCILIATION.md). Current architecture/features/gates/evidence: [IMPLEMENTATION_STATUS.md](../docs/IMPLEMENTATION_STATUS.md).

### Implemented 2026-10-03 — first connected internal build

- React TypeScript public EN/EL website, database-backed editable CMS brand/homepage/translation/navigation ordering and visibility, bilingual pages/product catalogue and contact persistence.
- Modular FastAPI `/api/v1` + MongoDB entities/indexes/selected native validators, scoped customer/dealer-contract/grant access, live capabilities/deny overrides, audit and structured request IDs/errors. Explicit MongoDB replacement, no PostgreSQL/Supabase/RLS dependency/client credentials.
- Owner one-time password/TOTP setup and secure staff/customer sessions; CRM/vehicles/tools/devices/contacts/entitlements; technical entitlement gate, support tickets/internal notes, portal conversations, Operations summaries.
- Service builder/dynamic text fields, draft file order snapshots, real private quarantined uploads with integrity hash; zero wallets/pending bank/cash funding; marketing consent/draft campaigns, reviewed human knowledge, scoped basic reports/CSV, user/session revocation.
- Tests: iteration 2 exposed proxy-origin CSRF mismatch; fixed with an explicit trusted-origin allowlist (CSRF token still mandatory). Iteration 3 passed 12/12 serial API tests and real-auth UI checks. TypeScript and final build pass without warnings. Final browser verification of owner MFA → Operations → CMS save/restore → Greek labels → logout passed; contrast fixed and route-wide fade removed.
- Final re-run after seven native MongoDB validators: 12/12 tests passed (`test_reports/pytest/pytest_final.xml`); TypeScript and optimized build clean. Identified QA owner/customer/campaign/enquiry records removed, audit preserved; no business demo records remain and genuine owner setup is available. Private object storage remains real; unscanned files remain quarantined.

### Current mandatory remaining work, all before first public release

**P0:** owner setup and review; qualified tax/legal/catalogue/wallet/cancellation/reversal/remote/privacy sign-offs; transaction-capable production-intended MongoDB topology; provider accounts/compatibility; malware scanning; recovery/budget/date approvals. Complete wallet reserve/capture/delivery/refund and true authorized TeamViewer flow under approved rules. Current environment is standalone: financial posting explicitly refuses. Email/payment/remote/AI are not connected, not simulated as success.

**P1:** native Android app; verified payments/checkout, legal invoices/credit notes/accounting; full file fulfilment/refunds; tool/product-scoped entitlement lifecycle, routing/SLA; dealer management/delegation/pricing, full CRM tabs/search; email/inbox/push/outbox consumers; auth verification/reset/recovery/trusted devices; comprehensive field/contact permissions and negative tests.

**P2 (still PRE-LAUNCH):** complete CMS blog/media/SEO/redirect serving/public navigation expansion and all backend configuration; marketing sending, reviewed RAG/AI, advanced reports/filter/export, full EL/EN/accessibility/device matrix, infrastructure monitoring/restores/incident exercises/security reviews and all release gates. No known source module has been moved to a post-launch substitute.

**Limitations to communicate:** this is a working internal foundation, not the complete OS. Whole source specifications/security compliance/Android/provider operations are not complete. Detailed restrictions and source-by-source statuses are in the implementation ledger. Some technical labels/layout structure remain code-defined; global business/policy configurability is not finished. Never claim “everything implemented” or “production ready.”

Owner account is unclaimed after temporary QA-owner cleanup: `/setup?key=<BOOTSTRAP_TOKEN from private backend env>`. User chooses their own password/authenticator; no preset admin password. Never place secrets/passwords in PRD or test reports. Existing backend env keys remain intact and `.env*` explicitly ignored by Git. Use the external URL from frontend `.env` for tests.

---
The remaining sections retain the original brief and **historical planning snapshot** for traceability. Earlier “missing sources,” “no implementation” and “wait for authorization” statements below have been superseded by the current status above; unresolved launch approvals have not.

Date provenance: workspace UTC clock observed on 2026-10-03 and rechecked at 15:26:06Z. Preparation timestamps are not approved launch dates. See planning README for documentation-review disposition.

## Original problem statement (verbatim)

## RTEQ OS — first public release
A bilingual (Greek/English) automotive platform with a public website/shop, admin workspace, customer and dealer web portals, and an Android support app. **Planning only; no implementation begins now.** Every documented module must be usable before the first public release; build and validate it in internal stages, not as disconnected placeholders.

### Scope and user flow
- Customers register or buy tools, licenses and tokens; their CRM record links purchases, support entitlements, invoices and communications.
- Customers use **tokens** to submit file orders; staff process and deliver files. Customers request support through the portal/app; eligible tickets route to technicians and, where authorized, a remote session.
- Dealers see only permitted customers. Admin, Finance, technicians and marketing staff get distinct, auditable access. The release also includes CMS/shop, communications, reporting and a permission-filtered knowledge AI.

### Technology and UI
- **React + TypeScript** for web and Android React-based app; **FastAPI + MongoDB** for APIs and data; private object storage for files. Deploy on the intended Hostinger environment with separate staging/production, backups and monitoring.
- V2–V4 prescribe PostgreSQL/Supabase/RLS: **rewrite those designs explicitly** for MongoDB transactions and server-enforced customer/dealer authorization. Never expose database credentials to clients.
- Use the images for **style and navigation, not sample content**: cinematic black automotive imagery, restrained orange accents and a compact dark sidebar; clean, light operational cards/tables in the portals. Preserve the public-site visual identity while adapting its sidebar for mobile. Add the **Wallet/File Services** links missing from the portal reference and **File Services** to admin navigation; keep detailed revenue charts in Accounting, not the task-first Operations Center. Use approved imagery/logos and accessible contrast.

### Internal delivery stages
1. Reconcile V1–V5 into a single acceptance checklist; settle Cyprus tax, service legality, consent, provider capabilities and the revised security/data design.
2. Establish identity, CRM/dealer scope, entitlements, invoicing, immutable wallet ledger and audit trail. Prioritize the complete **token → file order → delivery/refund** and **ticket → authorized remote session** flows.
3. Complete shop/CMS, accounting, communications, marketing, dealer experience, reporting and reviewed knowledge AI; then test every module and Greek/English flow before one public launch.

### Release safeguards and decisions to sign off
- Token top-ups: card only after a verified payment event; bank/cash only after Finance verifies receipt. File-order refunds return tokens through approved compensating entries. **Proposed policy:** reserve at submission and charge by fulfilled order item; confirm treatment of cancellations, partial work and reversed top-ups before launch.
- Remote: unattended access only on explicitly enrolled, revocable, compatible devices and within an authorized technician session; otherwise use attended support. An ID alone is insufficient. An in-progress session may finish after entitlement expiry, but a new request is blocked.
- Dealer-contract expiry does **not** create RTEQ marketing consent. AI may draft knowledge from suitably redacted cases, but admin approval is required before publication; no unrestricted self-training or cross-customer retrieval.
- **Outstanding launch gates:** obtain and verify TeamViewer/payment/email accounts; have a Cyprus tax adviser approve VAT, VIES handling and invoice obligations (not merely payment-method toggles); approve the lawful service catalog and image rights; confirm hosting/data region, recovery targets, budget and launch date. Do not declare the system ready until these and cross-customer, financial, remote-consent and AI-leakage tests pass.

## User instructions and clarifications

- User: “Start the task now” within the explicit planning-only brief; not permission to implement.
- Source preference: “Use attachments already available in this workspace (Recommended): Check them and flag any missing sources.”
- Approval status: “Treat all listed launch gates as unapproved (Recommended): Record proposals separately from signed-off decisions.”

## Source availability

Attachment lookup returned no assets. Workspace scan found no V1–V5 documents, reference images or approved logos/imagery. Current requirements derive solely from the supplied brief. Full reconciliation and source-specific V2–V4 rewrite remain blocked pending files. Do not claim all documented V1–V5 modules are inventoried.

## Personas

Public visitor; customer/customer-account member; dealer with explicit customer grants; operations/admin; Finance maker/checker; technician; marketing; content/knowledge approver. Role assignments, staffing and approval thresholds remain unapproved. Customer, dealer and staff capabilities must not collapse into a universal role with unrestricted access.

## Core requirements (static baseline)

- One complete EL/EN public release across website/shop, staff workspace, customer/dealer portals and Android support.
- CRM links customer identity, purchases, entitlement, invoices, orders/support and communications.
- Verified payment/receipt → immutable token journal → reserved file order → item fulfilment/capture → authorized delivery or approved release/refund.
- Eligible ticket → assigned authorized technician → current consent/enrolled compatible device → controlled provider session, with the explicit already-in-progress expiry exception.
- Server-side customer/dealer isolation, narrow staff roles, audit, private files and reviewed permission-filtered AI.
- Complete CMS/shop, accounting, communications/marketing, dealer experience, reporting, accessibility and bilingual flows before launch.
- Preserve written public identity/navigation instructions; approved actual assets required.
- No public release before all legal/tax/provider/hosting/recovery/commercial gates and critical negative tests pass.

## Architecture decisions/status

**Required by brief:** React + TypeScript web; React-based Android; FastAPI; MongoDB; private object storage; intended Hostinger environment with isolated staging/production. No client-side DB credentials or Supabase RLS as an authorization dependency.

**Proposed, unapproved:** modular FastAPI service, mandatory principal-scoped repository, RBAC plus live customer/dealer relationships and simple workflow predicates; transaction-capable MongoDB replica set, balanced append-only token journal, conditional writes, economic-operation idempotency, audit/outbox; external operations outside retried transactions. Private quarantine/scan/finalize/delivery pipeline. React Native + TypeScript pending native/provider validation. No identity/payment/email/AI provider selected or integrated.

**Known technical constraints checked in public docs:** standalone MongoDB does not support transactions; transaction capability is not high availability. TeamViewer Android Host has device/assignment constraints and no Universal Add-on support. Hostinger documentation requires a root-capable VPS for Python. Actual user accounts/topology/licenses have not been verified. Source links are in the architecture document.

**Financial policy proposals remain unsigned:** reserve at submission; capture when an item is fulfilled by authorized delivery availability; release unfulfilled reservations; capped approved token compensation; separate dispute/hold/exposure handling for reversed spent top-ups. Tax classification, partial-work charges, token precision/expiry and dealer delegated spending remain decisions, not active policies.

## Work completed — dated history

### 2026-10-03 — planning artifacts only

- Confirmed source/approval preferences and checked attachments/local workspace; flagged missing V1–V5/images.
- Inspected the existing starter without changing application code or dependencies; no RTEQ features existed in the inspected starter.
- Drafted release plan/navigation, explicit MongoDB replacement design, authorization/data model, financial/file/remote/AI flows, provisional acceptance checklist, decision/gate register and provider/recovery validation briefs.
- Recorded source limitations, unapproved decisions, owners, evidence requirements and stage boundaries. No code, schema, credentials, accounts, infrastructure or integrations implemented/configured.
- Completed documentation-only QA (`/app/test_reports/iteration_1.json`); six inspected starter/dependency file hashes confirmed unchanged. Addressed owner-taxonomy and date-provenance comments and added REM-08, for 63 provisional acceptance IDs. Actual post-expiry asynchronous ticket policy remains a decision for approvers, not an invented rule. Missing source files remain a blocker.

Application testing: not run because this task prohibits implementation. Any documentation-only QA report does not pass functional acceptance criteria or close launch gates.

## Prioritized backlog and next tasks

### P0 — planning/build-approval blockers

1. Obtain V1–V5 and reference/approved assets; complete source reconciliation and source-specific SQL/RLS replacement mapping (G-01).
2. Nominate approvers; approve lawful services, Cyprus tax/VIES/invoice rules, token/cancellation/refund/reversal policy, dealer scope, remote consent/revocation and privacy design (G-02–05).
3. Verify actual provider feasibility, Hostinger/DB/storage topology/region, recovery targets, resources/budget/date and Android approach (G-06–10, G-13–15 as applicable to build baseline).
4. Approve acceptance/security/data baseline and receive **explicit implementation authorization**. Do not start code merely because planning is complete.

### P1 — subsequent internal Stage 2 work; still required before first public launch

Identity/CRM/dealer scope, audit/private uploads, approved product/entitlement/invoice primitives, verified receipt/payment processing, immutable wallet and full file-order/delivery/refund flow; support and authorized remote session flow; associated negative/concurrency/provider tests. Nothing implemented yet.

### P2 — subsequent internal Stage 3 work; not post-launch deferrals

Complete CMS/shop/fulfilment/licenses, accounting, communications/marketing, dealer journeys, reporting, human-reviewed knowledge AI, Android support and EL/EN/accessibility; add any extra modules discovered in V1–V5. Validate every acceptance ID, restore/monitoring and provider behavior; sign all gates before one public release. Nothing implemented yet.

### Immediate next action list

- Product owner supplies missing sources and names decision owners.
- Review this provisional plan; obtain qualified written approvals and actual capability evidence.
- Replace open assumptions with signed decisions, then estimate and authorize internal implementation separately.

## Handoff guardrails

- Do not alter starter code or install packages as part of planning.
- Do not request API secrets now; future selected integrations follow their provider setup process securely.
- Do not present draft policies as approved, general docs as verified accounts, or documentation QA as runtime/security testing.
- Do not move a known documented module after launch to create an incomplete public MVP.
- Keep every launch gate unapproved until the required named owner/evidence actually exists.