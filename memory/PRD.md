# RTEQ OS — product requirements and planning memory

**Updated:** 2026-10-03
**Mode:** PLANNING ONLY. No implementation authorization. No release approval.
**Planning pack:** [docs/planning/README.md](../docs/planning/README.md)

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