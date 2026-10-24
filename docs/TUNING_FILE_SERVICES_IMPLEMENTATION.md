# File Services implementation map

This document tracks how the tuning file services specification maps onto the current RTEQ OS. It separates the existing system behavior from the new scope and records gates that must remain closed until evidence or approvals exist.

## Unified customer request and staff workflow

File Services and the former Tuning File Services workspace are one module. The staff navigation has one File Services entry, with customer orders, catalogue services and the vehicle/fitment database in the same workspace. The former tuning queue is now the staff order view, with its assignment, claim, status filters, target dates and quality workflow preserved. Staff open the submitted order and continue work there; they cannot create a customer file order. Customers submit requests from their portal using **Request file service**, and Customer 360 links to existing orders without offering a second create action. Portal and staff order links resolve through the shared order-detail router, which selects permitted actions for the current user. The old `/workspace/tuning` URL redirects to File Services, and old tuning order links redirect to the shared order detail path.

## Existing system reused

- `backend/finance_files.py` remains the authoritative file-service catalogue and customer file-order creation path. Its prices and wallet are token-based; tokens are not a monetary wallet. Staff can manage catalogue definitions but must continue work within a customer-submitted order.
- `backend/file_workflow.py` remains the order and technician workflow. Uploading an input or output file does not complete an order.
- `backend/storage.py` remains the private file store, quarantine, malware scan and controlled download path. Durable scan jobs run in `backend/file_scan_worker.py`; an asset remains quarantined until the configured scanner returns a clean result. Settings administrators can inspect exhausted jobs and request up to three audited retries with a reason; retrying never clears quarantine by itself. Deployment setup and acceptance are recorded in [FILE_SCANNING.md](FILE_SCANNING.md).
- `backend/customer360_records.py` remains the customer-owned vehicle record path. The new fitment catalogue contains no customer VIN or registration-plate fields.
- `backend/core.py` continues to enforce permissions on the server. This slice adds read permission for technicians and manage permission for administrators.

## Phase 1: vehicle catalogue and fitment foundation

**Implemented in this slice**

- Separate, versioned vehicle makes, models, variants and ECU/TCU records.
- File-service-to-variant rules with optional exact control-unit specificity.
- Optimistic record versions, duplicate protection, audit events and an entity change-history collection.
- Variant records capture source references, confidence, verification date, confirming reviewer and unique external provider IDs; data verification remains separate from service fitment and lawful-service approval.
- Staff can preview and validate bounded JSON make/model/variant imports, review duplicates and conflicts, then confirm an all-or-nothing transaction. Previews expire after 20 minutes, imported records enter change history, and imported variants always remain needs_review. Existing active variants are skipped. Staff can merge makes, same-make models, and variant records with matching technical identity and model names or aliases in a transaction; source records are archived with a `merged_into` link, aliases and external IDs are retained, and historical order IDs are not rewritten. Variant merges move control units and compatibility evidence only when dedupe, external-ID, and rule-scope checks pass. Conflicts stop the entire merge for staff resolution, and merged fitment evidence is never promoted automatically.
- Public selector endpoints return only active hierarchy records. A missing rule returns `needs_review`.
- Exact ECU/TCU fitment takes precedence over a variant-wide rule. Public vehicle selectors expose read/write methods, verification dates and source references only for control units with confirmed status and complete evidence.
- `confirmed` fitment requires evidence and date. Public confirmation additionally requires a documented `lawful_catalog` approval; an unapproved or unverified result remains `needs_review`.
- Starter data adds manufacturer names only. It does not seed model, ECU, compatibility, support or price claims.
- Staff catalogue editor is embedded under File Services. Technicians can read; administrators can manage.
- The staff-only completeness report counts missing variant years, engine/fuel/market fields, variant data-review/evidence gaps, missing control-unit coverage, control-unit review/identifier gaps and fitment rules needing review or evidence. Its tiles link to the corresponding catalogue section. Counts indicate data-quality work only and do not establish compatibility or lawful-service approval.

## Role foundation (implemented)

- Added the specification's Finance Manager, Tuning Manager, Customer Support, Catalogue Manager, Customer and Auditor role identifiers to the server role registry. Customer and existing Super Admin behavior is unchanged.
- The user administration screen can combine module roles while preserving existing roles. The labels are available in English and Greek.
- Server permissions distinguish catalogue and pricing management, order management/assignment, quality review, wallet approvals, reporting and audit access. Pricing access for a Catalogue Manager is a separate explicit grant. Technician access does not grant catalogue administration or quality review; Auditor is read-only.
- Customer-scoped queries now recognize the new service roles and preserve technician assignment filters. Explicit per-user denials still override role grants.

This is only the authorization foundation. It does not imply that all of the new permissions have corresponding order, wallet, loyalty, promotion, analytics or design-studio operations yet.

## Order assignment and quality review (implemented foundation)

- Tuning Managers can assign or reassign submitted work to an active Technician, with an audited reason. Technicians now see their assigned work plus a claimable unassigned queue. Before claiming, the queue exposes only service names, item states and fitment state; customer, vehicle, technical answers, notes, token prices and file details stay hidden. Claiming is atomic, audited and changes the order to working; the full order detail becomes available only after assignment. Technicians cannot take work assigned to another Technician.
- The tuning queue has a separate role-aware screen. Customer Support receives only order reference, customer, state, timestamps, service count and assignee; vehicle/ECU details, notes, file records, and token amounts are omitted.
- A Technician can submit a clean output file for review, but cannot release it or capture the reserved service tokens. A different MFA-verified reviewer with `tuning.quality.review` must approve it or request a revision.
- Approval rechecks the clean output and the reserved balance inside the existing transaction gate. Only then does the order item become fulfilled, the token hold get captured, and the customer download become available. A revision request records a numbered, reasoned checklist tied to the reviewed output version; the assigned technician uploads a new item version and submits it for another independent QA pass. A revision does not add a second token charge.
- Output uploads are bound to one service item. Per-item/role asset version counters are atomic, ordered asset history is retained separately from order snapshots, and quality review rechecks the output's item association before delivery. Legacy unlinked output files can only be used for a single-item order.
- Customer downloads remain bound to the approved delivery asset. Files without a configured scanner remain quarantined and cannot enter review or delivery.

This does not complete the tuning module. The order flow still shares the existing token-based file-service foundation; monetary wallet operations and legally approved service eligibility remain separate requirements.

## Configurable service intake fields (implemented)

- Catalogue managers can add short text, long text, number, dropdown, yes/no, email and date inputs, with required/optional behavior and English/Greek labels.
- Dropdown choices, numeric bounds, text limits and simple conditions based on an earlier field's value are editable in the service form builder.
- The customer order form shows only matching conditional fields and removes answers when a condition becomes false or its service is deselected.
- The server validates schema shape, option values, number bounds, email/date formats, required values and selected-service ownership; hidden, unknown and duplicate-service answers are rejected. Values are normalized before the draft snapshot is saved.
- Customer and authorized technical order detail pages display saved answers with localized labels and explicit yes/no values. The restricted Customer Support queue does not expose technical answers.
- Service catalogue editing and draft-order creation confirm before discarding unsaved changes. Submitting a draft asks the customer to confirm the token reservation amount before the wallet hold begins.
- Order status changes are kept in a bounded per-order timeline with prior/new state, actor, timestamp, reason and staff-only evidence references. Customers receive only customer-visible entries; staff-only reasons, evidence and actor details are redacted from customer detail responses.
- Submission, assignment, processing, quality-review, revision, delivery and cancellation updates create idempotent in-app notices when the customer's in-app notification preference is enabled. Customer portal users can see and mark notices read with per-user state. Generic transactional email notices are queued only for active portal users with verified addresses and email opt-in, when SMTP is configured.

This adds the dynamic form foundation required by the specification. Catalogue Managers can configure an optional turnaround target in calendar hours. Submission snapshots the configured target and due timestamp per service item; technician and manager queues show the earliest active deadline and an overdue filter. Targets are internal estimates, start only after a successful submission, and are unset by default. It does not replace future role-specific intake fields, guided revision handling, customer-update delivery or full service-eligibility workflows.

## Order questions and customer replies

- Staff can send a customer-visible information request, save a private internal note, or send a normal order message from the tuning or portal order detail workspace.
- Customers see only customer-visible messages. They can answer a staff information request once; replies remain linked to the original question and the thread shows whether each request has an answer.
- New information requests create an in-app portal notice when that customer has in-app notifications enabled. The in-app notice links to the order; a generic transactional email can also be queued when the customer and user preferences allow it.
- Messages are stored separately from the order snapshot, scoped through the order's existing customer and technician permissions, audited by message ID/kind, and indexed by order and reply. The server prevents customers from creating internal notes and prevents staff from using the customer reply path.

This is the customer communication foundation for missing-information and revision follow-up. QA revision checklists are shown on customer and technician order details, with staff-only reviewer and asset identifiers redacted from customer responses. Customers can also request a revision for a delivered service item. The request is tied to that delivered output version and appears in the customer/staff order details; a manager with MFA can approve it as included, require a quote, or decline it with an audit reason. An included revision reuses the original token capture, preserves access to the previous delivered output, and must pass a new independent QA review before the replacement is delivered. A quote-required request does not start work or charge tokens; a manager can issue a versioned token quote and the customer can accept or decline it. Acceptance reserves tokens transactionally, and stale quote versions are rejected. Refund review and revision review are mutually exclusive while either is open. Upload-revision prompts and reminders remain pending; generic transactional order notices use the SMTP outbox when the relay is configured.

**API surface**

- Staff: `/api/v1/tuning-catalog/vehicle-makes`, `vehicle-models`, `vehicle-variants`, `control-units`, and `compatibility-rules` (GET/POST/PUT); `/api/v1/tuning-catalog/vehicle-merge` (POST, version-checked and transaction-backed); `/api/v1/tuning-catalog/vehicle-import/preview` and `/vehicle-import/commit` (POST, catalogue-manage permission required); `/api/v1/tuning-catalog/quality-report` (GET, staff permission-scoped completeness counts).
- Public selectors: `/api/v1/tuning-catalog/public/vehicle-makes`, `vehicle-models`, `vehicle-variants`, `control-units`, and `compatibility` (GET only).

## Fitment selection and submission gate

- Customer and staff order forms select vehicle type first, filter active makes by that type, then use cascading model/variant/control-unit selectors. Selected service fitment is evaluated by the server and snapshotted on each draft item; customer-saved vehicles may be linked only when their make/model/year/engine data matches the selected catalogue variant.
- Drafts may be saved with manual or unreviewed fitment so staff can resolve missing catalogue coverage. Submission rechecks every service against the current compatibility rules and lawful-catalogue approval inside the wallet transaction. Missing, mismatched, unsupported, restricted or unapproved fitment returns `FITMENT_REVIEW_REQUIRED` before a token hold is created.
- Customer and technical order details show the fitment state. A confirmed catalogue fitment does not unlock final monetary pricing or statutory payment actions.

The catalogue currently contains starter make names only. Model, variant, control-unit and compatibility records require verified source evidence; orders remain drafts until those records and the lawful-catalogue approval exist.

## Customer vehicle technical profiles

Customer 360 vehicle records now have structured transmission, ECU/TCU identifiers, registration country, mileage and modifications alongside make/model/year/engine/fuel. Order intake now accepts structured customer-reported vehicle type, make/model/generation, model and production years, market, body, drivetrain, engine, fuel, transmission, power, mileage, modifications and technical notes, plus multiple ECU/TCU hardware, software and calibration identifiers. Order detail pages show these separately from the linked customer vehicle snapshot and verified catalogue fitment; customer-reported values never establish compatibility or lawful-service approval. VIN and plate remain outside order intake and follow the encrypted, masked, audited Customer 360 path. VIN and plate handling follows the encrypted, masked, audited access path described in the Customer 360 notes. Staff can associate customer-visible vehicle photos and diagnostic reports with a customer-owned vehicle. These documents remain in private storage, are scanned on upload, and cannot be downloaded before a clean scan result. The association does not supply verified shared vehicle-catalogue data. Further intake fields may be added as module workflows are specified. Physical deletion remains gated because no deletion-capable storage provider has been selected; all specified file categories are retained until manual review and no automatic deletion runs.

## Technician skills and workload (implemented)

- Catalogue Managers can configure up to 30 normalized skill tags per service. The skill list is internal and is omitted from the customer catalogue and customer order detail.
- Submitted orders snapshot each service's required skills and whether every service had skills configured. Later catalogue edits do not change an existing order's requirements.
- Technicians can self-claim only an unassigned order whose configured skill set is a subset of their own profile. The server applies this filter before pagination and rechecks eligibility when the claim is submitted. The signed queue cursor is bound to the technician's skill profile, so profile edits invalidate old cursors. Orders with missing skill configuration stay visible to Tuning Managers for manual assignment with an audited reason.
- Tuning Managers can review each active technician's skills and count of open orders, edit a profile with an optimistic revision check, and assign configured work only to a matching technician. Existing assignments are not silently changed when a profile changes.
- Skill profile edits are audited. Customer Support's restricted queue remains free of technical and skill metadata.

This provides the service eligibility and assignment foundation; the full verified compatibility catalogue and legal service approval remain separate gates.

## Order holds and escalation (implemented foundation)

- Tuning Managers can place active submitted work on hold with an audited internal reason and an optional customer message. The customer sees the `on_hold` state and only the customer-visible message; internal hold reasons, actor identifiers and escalation history are filtered from customer order responses.
- Managers can resume held work to its recorded prior active state with an audited reason and optional customer message. Work submission and quality review stay blocked while an order is held, and the hold is preserved if an item update recalculates the parent status.
- Assigned Technicians and Tuning Managers can open a reasoned escalation; Managers resolve it with a recorded resolution. The queue has open-escalation and on-hold filters, and displays an escalation badge. Escalation history is bounded and all lifecycle actions are audited.
- Held orders remain in technician workload totals and cannot be claimed, assigned, uploaded to, or submitted for review until a manager resumes them.

The approved retention policy for original uploads, technician working files, delivered files, and diagnostic attachments is **retain until manually reviewed**. New file-service assets and legacy unreviewed assets enter the manual-retention queue, which now uses signed, user-bound keyset pages so the full backlog remains reviewable. A review records a reason and retain decision without deleting the object. No deletion workflow runs. Physical deletion remains unavailable until a deletion-capable storage provider is selected and verified.

## Secure order file categories (implemented foundation)

- Every upload creates a new private asset with a category: customer original, supporting attachment, diagnostic report, technician working version, or customer return file. Existing per-order/role/service-item counters remain atomic; originals are never overwritten.
- A service that requires a file can be submitted only after a scanned, clean customer original is present. A supporting attachment or diagnostic report cannot satisfy that requirement.
- Working versions remain internal and cannot be selected for QA release. Only a clean return file linked to the service item can pass the independent quality workflow and become downloadable by the customer. Legacy unclassified input/output records retain original/return-file compatibility defaults.
- The server records category and server-derived content type alongside the existing hash, size, uploader, timestamp, scan status and version number. PDF/image signatures and UTF-8 text are checked, malware scanning stays in quarantine, and download events are audited.
- Customer order details include their input attachments and delivered return files, but omit internal working versions. All file categories follow the approved retain-until-manually-reviewed policy; physical deletion remains gated on a selected and verified deletion-capable storage provider.

## Later phases

1. **Catalogue completion:** the request form can link a saved customer vehicle to an active catalogue variant and control unit, and the server checks the saved vehicle details against the selected variant before submission. The remaining catalogue work is verified market-specific model, variant and control-unit data, source attribution, and a review queue for uncertain matches. Customer VIN or plate data is never added to the shared catalogue.
2. **Order intake and customer experience:** the order captures the structured customer-reported technical intake described above, rechecks service compatibility before submission, and supports customer question/reply threads, per-service output version history, QA-driven revision checklists and customer-initiated revision requests. Staff audit history is permission-gated, uses signed per-order keyset pages and is available on demand in order detail; the legacy audit-list route remains capped for compatibility. Included revisions add no tokens. Chargeable revision quotes use the existing file-service token balance, keep versioned quote history, and reserve tokens transactionally after customer acceptance; they do not issue a monetary or tax invoice. Original uploads, technician working files, delivered files and diagnostic attachments follow the approved retain-until-manually-reviewed policy; physical deletion still requires a deletion-capable storage provider. Customer and authorized staff order history and the staff tuning queue use signed, scope-bound keyset pagination; the legacy list endpoints remain available for compatibility.
3. **Pricing and promotions:** add central quote and price rules only after compatibility, service scope, tax treatment and legal classification are approved. Do not infer prices from the current token catalogue.
4. **Monetary wallet and payments:** keep distinct from token balances and loyalty points. Deposits, withdrawals, refunds and stored value stay disabled until the required legal, tax, transaction and provider approvals are in place.
5. **Loyalty, reporting and customer design studio:** add separate points ledger, consent-aware communications, staff/customer reporting and design tools after the order and service model is settled.

## Acceptance checks for the next slice

- Add API-level tests for permission enforcement, duplicate handling, parent-child validation, version conflicts, public ancestor filtering, compatibility precedence and the lawful-catalogue gate.
- Test catalogue merge transactions for alias retention, child reparenting, external-ID uniqueness, compatibility-rule conflicts, stale versions and preservation of existing file-order variant IDs.
- Test the order lifecycle against the state-transition rules and existing secure-file quarantine/download checks, including hold/resume, escalation, optimistic conflicts and customer redaction.
- Verify uploads, work submission and quality review are rejected while an order is held, and that held work is counted but cannot be claimed or assigned.
- Verify supporting and diagnostic files cannot replace a required clean original, technician working versions cannot enter QA delivery, and customer order responses omit internal working files.
- Test customer isolation, internal-note visibility, one-answer-per-question enforcement and portal notification routing for file-order messages.
- Test customer revision requests on delivered items, duplicate/version conflicts, MFA-protected staff decisions, customer redaction, refund/revision mutual exclusion and zero additional wallet debits for an included revision; verify that quote versions are checked on response, acceptance reserves tokens atomically, and quote-required revisions cannot be claimed or uploaded before customer acceptance.
- Run the complete backend and frontend suites in the project test environment before calling the module production-ready.

The current slice adds catalogue and order hold/escalation foundations; it does not make the full specification production-complete.
