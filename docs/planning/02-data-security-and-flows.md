# 02 — MongoDB redesign, authorization and critical flows

> Original proposed architecture, not an implementation-completion claim. Actual V1–V5 have since been reviewed: [source mapping](../PDF_RECONCILIATION.md), [implemented versus pending](../IMPLEMENTATION_STATUS.md).

**Date:** 2026-10-03 · **Design status:** proposed; not implemented, audited or approved.

## 1. Target architecture

React + TypeScript web clients and a React-based Android support client call FastAPI only. FastAPI owns identity verification, authorization, state transitions and private-file access. MongoDB stores operational records; a private object store holds file binaries. Payment, email, remote-support and AI providers are server-side integrations with limited credentials.

Proposed: one modular backend initially (identity, CRM, commerce, wallet/files, support/remote, accounting, communications, knowledge), with durable job/outbox processing. Keep common transaction boundaries within one MongoDB deployment. No microservice split, extra policy platform or new database is required by the brief.

Clients never receive MongoDB credentials, provider master tokens, raw object-storage credentials or unrestricted file URLs. Typed response schemas exclude MongoDB `_id` and unauthorized fields; stable public IDs do not replace authorization checks.

Separate staging and production require distinct databases, object buckets, secrets, provider credentials/events, domains/origins and audit streams. Production customer data must not become staging fixtures without an approved minimized/anonymized process.

## 2. Explicit PostgreSQL/Supabase/RLS replacement

These replace the patterns identified in the supplied brief. **V2–V4 source files are missing, so the source-clause mapping is pending.** No claim is made that each original feature has already been rewritten.

| Original design pattern | MongoDB/FastAPI replacement | Acceptance obligation |
|---|---|---|
| PostgreSQL normalized tables and foreign keys | Collections with Pydantic validation; references checked inside authorized service boundaries; compound unique indexes; archive/lifecycle rules and orphan checks | Invalid/foreign references cannot link one customer's documents to another |
| SQL transaction for wallet/order/payment | Multi-document MongoDB session transaction on a transaction-capable replica set; short transaction body, conditional updates and required indexes | Concurrent spends, duplicate callbacks and partial failures cannot overspend or split the financial/order state |
| Supabase client database access | Typed FastAPI endpoints only, scoped service/repository access | Network and browser inspection show no database credentials or direct DB access |
| PostgreSQL RLS policies | Server-derived principal plus mandatory scoped MongoDB repository on every read/write/list/aggregate/export and worker action | Negative authorization matrix passes on actual API routes, not merely hidden UI links |
| SQL grants/role functions | Explicit action permissions plus current customer/dealer relationships and workflow predicates | No stale token roles, unapproved grants, self-approval or “admin bypass” |
| Triggers and SQL stored procedures | Central domain commands with transactional journal/audit/outbox writes; unique business-operation keys | Same invariant holds for API, worker, reconciliation and import paths |
| Supabase auth/JWT role claims | Identity provider/custom-auth choice pending; FastAPI verifies issuer/audience/expiry and resolves live membership/capabilities | Revoked membership/permission affects the next sensitive request |
| Supabase Storage policies | Private object storage; app-mediated uploads/downloads, object metadata scope, quarantine and short-lived grants | Changing object IDs, keys or signed URLs cannot expose another customer's file |
| Realtime subscriptions | Authorized event delivery or scoped polling chosen later; no public collection channels | Notification payloads and subscription reconnects remain customer-scoped |
| SQL views/report queries | Scoped MongoDB aggregation/read projections and approved exports with freshness timestamps | Joins/counts/reports cannot disclose records outside the principal's scope |
| Scheduled database functions | Durable idempotent jobs with least-privilege machine principals, due-time records and audit | Job retry does not duplicate reminders, money/token entries or provider actions |
| SQL migrations/RLS migrations | Versioned schema/index changes, backfills, invariants and scoped-repository tests with rehearsed rollback | No migration weakens scoping or rewrites posted ledger history |

MongoDB transactions do **not** provide customer authorization. Conversely, server authorization does **not** make a standalone MongoDB server transaction-capable.

## 3. Authorization model

Use RBAC + explicit customer ownership/membership, dealer-to-customer relationships, and a small set of state predicates. RTEQ is the operating organization; customer account is the primary isolation boundary. Do not assume a generic multi-company ERP hierarchy or that each customer has exactly one user.

**Server principal:** authenticated user/service identity; current RTEQ staff capabilities, current customer memberships, explicit active customer context and current dealer grants. Staff and customer/dealer permissions stay separate, including when one person has both. Validate selected context against live relationships; a client-supplied customer ID is never authority.

**Enforcement sequence:** verify identity → derive principal from source of truth → scoped repository fetch/query → authorize action/state and fields → execute command with concurrency guards → return allowed fields and audit outcome. Fail closed on missing policy, expired membership, dependency failure or undeclared endpoint.

- Customers see only their own authorized account records. Dealer access is the intersection of an active contract, explicit customer relationship, permitted resource types/actions and any narrower object grant.
- Contract expiry/revocation removes dealer customer access promptly, including exports, notifications and new download grants. Statutory retention of a dealer's own invoices is a separately modeled right, not continuing access to former customers.
- Technicians access assigned/authorized cases and the minimum necessary CRM/file context. Finance access does not confer remote access. Marketing gets consent-eligible minimal contact data, not support cases or wallets.
- Staff cross-customer activity requires a specific staff capability and recorded customer context/purpose. Support impersonation, if approved, uses an expiring audited act-as context—not credential sharing or a global bypass. The base admin role cannot mint Finance approval or remote consent.
- One central authorization decision and mandatory scoped repository cover detail/list/search/count/update/delete/aggregate/export/upload/download/websocket/AI queries, imports, webhooks and jobs. Never fetch a broad customer list and filter it after pagination.
- Initial aggregation match carries the allowed scope. Every joined collection is independently scoped; reject unprovable `$lookup`, `$unionWith` or graph pipelines. Search/vector operators that require first position must enforce equivalent metadata scope inside that stage; post-filtering alone is insufficient.
- Read projections are field allowlists per permission; write models reject protected role, owner, balance, invoice-status and scope fields. Role grants and approvals have their own authorization and maker/checker constraints.
- Wrong-scope object access returns a non-enumerating 404; a visible object with a forbidden action returns 403; missing authentication returns 401. List/aggregate totals reveal only in-scope records.
- Webhook/job principals have narrow capabilities and resolve the customer from an existing server-created relationship. External metadata alone cannot nominate a wallet/customer for credit.
- Sensitive operations record actor, effective scope, action, object, allow/deny reason, state change, correlation ID and UTC timestamp. Redact secrets and file payloads. Protect audit writes and access separately.

### Proposed action matrix (final sign-off pending)

| Action | Customer | Dealer | Technician | Finance | Marketing | Authorized admin/operations |
|---|---|---|---|---|---|---|
| CRM/contact read | Own account | Granted subset | Case-required fields | Billing fields | Consent-eligible fields | Explicit CRM scope |
| Spend tokens / submit file work | Own wallet | Own wallet; delegated action undecided | No | No discretionary spend | No | Only expressly approved assisted-order flow |
| File/ticket access | Own | Granted subset | Assigned/authorized case | Billing metadata only | No | Explicit operational scope |
| Confirm bank/cash receipt | No | No | No | Yes, verified evidence + separation of duties | No | Not by admin status alone |
| Approve token refund/adjustment | Request only | Request within grant | Recommend only | Approved authority; not own request | No | Only named approval capability |
| Issue invoice/credit note | View own | Own or explicitly granted | No | Approved financial command | No | Separate financial capability required |
| Start remote session | Request/consent | Request only where granted | Assigned case + all remote gates | No | No | Not unless separately technician-authorized |
| Campaign send | No | No automatic RTEQ campaign right | No | No | Approved audience/consent | Separate marketing capability |
| Publish knowledge | No | No | Draft/recommend | No automatic right | No automatic right | Named knowledge approver |
| Change permissions | No | No inferred grant authority | No | No inferred grant authority | No | Bounded access administrator; fully audited |

## 4. Proposed collection groups and constraints

| Group | Collections / important records | Constraints |
|---|---|---|
| Identity | users, sessions, customer_accounts, memberships, staff_grants | Identity emails may be globally unique if identity is global; account-specific references unique within account; no client-controlled role |
| CRM/dealers | contacts, dealer_accounts, dealer_contracts, dealer_customer_grants, vehicles, consent_events | Effective dates and explicit permissions; vehicle/customer links checked; consent purpose/channel independent of dealer status |
| Commerce | products, service_versions, prices, purchases, purchase_items, licenses, entitlements | Immutable purchased price/tax/terms snapshot; valid customer/product references; unique activation/fulfilment operations |
| Finance | payments, receipt_evidence, provider_events, invoices, credit_notes, reconciliations, financial_exceptions | Unique provider event and economic operation; controlled invoice-series numbering; posted docs immutable |
| Wallet | wallets, token_journals, token_journal_lines, reservations, refund_requests | Integer smallest token units, balanced journal entries, unique operation key, nonnegative spendable state; no arbitrary balance-edit endpoint |
| File Services | file_orders, file_order_items, file_assets, work_assignments, delivery_versions | Per-item price/state/version; asset owner/scope immutable; one capture per fulfilled item; explicit revision policy |
| Support/remote | tickets, ticket_messages, device_enrollments, remote_authorizations, remote_sessions, consent_evidence | Provider identifiers mapped to verified owned devices; expiring one-use authorization; enrolled/revoked/versioned states |
| Communication/CMS | content_versions, messages, deliveries, campaign_versions, preferences, suppression_events | EL/EN publication status; idempotent sends; unsubscribe overrides previous audience snapshot |
| Knowledge | case_drafts, review_decisions, published_articles, knowledge_chunks | Provenance, redaction review, publication version, ACL and deletion/unpublish propagation |
| Control plane | audit_events, outbox_events, job_runs, idempotency_records, schema_versions | Append-only sensitive history; unique command/event IDs; correlation, retry and dead-letter visibility |

Every customer-bearing record has its verified `customer_account_id` plus actor/ownership metadata; dealer-related documents carry verified relationship IDs where applicable. Roles live in identities/grants, not scattered on business documents. Indexes start with the scope/filter used by the repository; public/global catalogues are deliberately modeled separately.

Amounts use integer currency minor units with explicit currency, or approved exact decimal calculations; never binary floating point. Tokens use an integer smallest unit with approved precision and published conversion/rounding policy. Tokens are not silently treated as legal tender, revenue or redeemable cash; the Cyprus adviser decides voucher/prepayment/VAT treatment.

Dates are stored as UTC instants and normalized in API schemas. Never return raw MongoDB documents containing ObjectId or private fields. Archive entities rather than sever legally retained financial references; privacy erasure follows an approved retention/anonymization schedule.

## 5. MongoDB transaction and reliability contract

1. Use a transaction-capable replica set or supported sharded deployment; standalone MongoDB is unacceptable for the proposed financial design. A single-node replica set can prove transaction behavior in development but is not high availability. The production topology, fault domains and recovery targets must be approved together.
2. Select a supported MongoDB/Python driver combination at implementation. Prefer the supported PyMongo asynchronous API after compatibility validation; the starter Motor dependency is not an approved production selection.
3. Pre-create required indexes/collections. Use short session transactions with agreed durability (proposed majority write concern and snapshot read concern for financial commands). All participating operations receive the same session.
4. Within a transaction: validate scope/state; atomically check available tokens/version; write balanced journal, reservation/item state, audit event and outbox event. Use conditional updates so concurrent spends conflict rather than both pass a stale read.
5. Handle transient transaction errors and uncertain commit results using driver-recommended retries. Transaction callbacks must be retry-safe. Use a unique business idempotency key and verify its request hash so the same key with different input is rejected.
6. No payment API, email, antivirus scan, AI call, TeamViewer call or object upload occurs inside a retryable DB transaction. Stage external work safely; persist an outbox event in the transaction. Workers perform at-least-once delivery with provider idempotency/reconciliation and recorded results.
7. “Exactly once” means a single committed business effect protected by constraints, not a promise of exactly-once external delivery. Replayed events with different provider event IDs still cannot double-credit the same payment.
8. Recovery validates ledger-derived balances, document links, unresolved provider events and outbox status before resuming financial/session commands. Tamper-evident checkpoints and independent audit retention are proposed; append-only application behavior alone does not defeat privileged database tampering.

## 6. Token → file order → delivery/refund

### 6.1 Top-up and wallet invariants

**Card:** server creates a priced payment intent/order linked to one customer → provider event authenticity validated → retrieve/verify authoritative successful payment state where necessary → verify merchant/environment, amount, currency and mapping → persist event/credit/journal/audit/outbox transactionally. A browser success redirect, pending authorization or client-provided receipt never creates spendable tokens.

**Bank/cash:** customer/staff records a pending request → receipt evidence linked → authorized Finance verifies actual funds received and rejects duplicates → approved command posts the token credit, with required accounting documents and audit. Pending/unverified receipts have no spendable value. Propose a separate checker for privileged/manual adjustments; staffing and limits need sign-off.

**Journal:** reserve moves tokens from customer available to customer reserved; capture moves reserved to consumed; cancellation release moves reserved back to available; approved refund moves previously consumed tokens back to available. Each event is an immutable balanced posting in token units with actor, reason, item/payment reference and idempotency key. Correct mistakes using new compensating entries, never edit/delete history. Cached balances must reconcile to journal totals.

Financial payment refund/chargeback is a separate process from a file-order token refund. Returning tokens does not automatically refund card money, and a bank receipt does not itself settle tax-document requirements.

### 6.2 Proposed item state machine

`draft → submitted/reserved → assigned → processing → ready_for_delivery → fulfilled`

Side branches: `rejected/cancelled → reserved balance released`; `fulfilled → refund_requested → approved/rejected → refunded or partially_refunded`. Order status is derived from item states and cannot label a partially delivered order fully fulfilled.

1. Quote uses an approved, lawful service version and clear per-item token price. Customer accepts versioned terms and supplies required vehicle/service details. New scope or price requires explicit acceptance; no silent extra charge.
2. Upload enters private quarantine. Verify extension and actual type, size limits, malware result, checksum and ownership. Unscanned/failed files cannot be processed or downloaded as deliverables.
3. Submission transaction checks available balance, creates items, reserves total accepted price and appends journal/audit/outbox. Insufficient funds means no submitted order, no reservation and no partial debit.
4. Assigned technician processes authorized files only. Prepare a clean, versioned output in private storage; the customer cannot fetch it while hidden.
5. Per-item fulfilment transaction confirms authorized clean output exists, captures only that item's reserved amount, marks the approved delivery version accessible and records the audit/outbox. Delivery is fulfilled on authorized availability, not on the customer's first download. This fulfilment definition is **proposed and must be approved**.
6. Download authenticates the current customer relationship and delivery state. Use app-mediated streaming for immediate-revocation-sensitive content, or short-lived object grants with a documented residual validity window. Signing a URL is not equivalent to revocable access.
7. Cancel unfulfilled items by releasing reservations, not by creating a second refund. Reject a cancel/capture race using atomic item state/version guards. Already fulfilled items require the refund review flow.
8. Refund approval posts a capped compensation against the item's actual captured amount; cumulative refunds cannot exceed it. A retry must return the previous result, not create another credit. Credit-note/tax linkage follows adviser-approved rules.

### 6.3 Policies that remain unapproved

| Case | Proposed safe default | Decision required |
|---|---|---|
| Cancellation before fulfilment | Release unfulfilled reservations; no charge | Any legally permitted partial-work charge, definition/evidence and terms |
| Some items fulfilled, others not | Charge fulfilled items only; release/cancel remaining items separately | Revision/acceptance rules and partial-work policy |
| Failed internal processing | Release affected reservations unless an approved alternative resolution applies | Customer notification/escalation and commercial remedy |
| Customer revision request | Keep original charge/delivery history; explicit approved revision terms | Included revisions versus newly quoted items |
| Reversed top-up with unused tokens | Verified reversal event opens Finance exception; approved compensation removes only attributable unspent tokens | Allocation/provenance rules and hold scope |
| Reversed top-up already reserved/spent | Preserve original ledger; create linked dispute/exposure record and proposed spending hold; no silent negative spendable wallet or deletion | Treatment of open work, debt, recovery, customer notice and hold/release authority |
| Provider settlement delayed/ambiguous | No speculative credit; reconcile authoritative state and surface pending status | Accepted settlement event and delay/escalation limits |

These are decision proposals, not activated business policies.

### 6.4 Illustrative accounting test vector (not real pricing)

Credit 100 token units → reserve items of 30 and 20 → available 50/reserved 50 → fulfil first item → available 50/reserved 20/consumed 30 → cancel second → available 70/reserved 0/consumed 30 → approve 10-unit refund for first → available 80/reserved 0/net consumed 20. Duplicate calls leave every total unchanged. A further refund above the remaining 20 units is rejected. Token precision and actual catalogue prices remain undecided.

## 7. Ticket → authorized remote session

Ticket intake records customer, purchased entitlement, device/case context and purpose. Product enquiries may have a separately approved public contact route; a paid-support request cannot silently bypass entitlement rules. Determine whether an existing paid ticket may continue asynchronous messaging after entitlement expiry; the brief explicitly permits only an already-in-progress remote session to finish.

**Authorize a new remote session only when all are true:**

1. Authenticated requesting customer/dealer has current permission for this case/device.
2. Current support entitlement permits this support type at request and start time.
3. Assigned technician has an explicit remote capability, required authentication strength and an active authorized work session.
4. Device ownership/association is verified; provider identifier is mapped to that enrolled device. **An ID alone is insufficient.**
5. Attended mode obtains session-specific consent and provider-side confirmation. Unattended mode additionally requires explicit current revocable enrollment, device/OS compatibility, lawful scope and the necessary provider-side assignment/policy.
6. Backend issues a short-lived, one-use authorization bound to customer, case, technician, device, mode, purpose and expiry. Provider launch/start consumes it once; reassignment or context change requires a new decision.

**Proposed states:** requested → eligibility_checked → awaiting_consent/enrollment → authorized → connecting → in_progress → ended/failed/revoked. Consent/enrollment and provider connectivity are distinct records; a browser handoff is not proof the provider session started or ended.

- A session verified as already in progress may finish after entitlement expiry. A new request, unused authorization, reconnection/new provider session or reuse of a closed session requires fresh current entitlement. Provider-specific reconnect semantics need validation; expiry must not be bypassed by keeping an authorization open.
- Revoked consent, device enrollment or technician access is different from entitlement expiry: block new access immediately and request termination of active access. Termination, revocation latency and the customer's stop control must be proven on supported devices.
- Unattended access is available only inside the authorized technician session; remove/restrict persistent provider permissions so the technician cannot bypass the platform using an old device ID, saved access or a provider console. If provider controls cannot enforce this, unattended mode is not approved; attended support remains the permitted fallback under the brief, with compatible support scope clearly stated.
- Provider-side start/end data must be reconciled to platform session records. Missing/ambiguous callbacks create an operational exception; they never justify declaring consent or termination complete.
- Credentials remain server-side or within provider-secured technician tooling; never embed a master token in Android/web. Enrollment must be clearly revocable and never bundled into marketing consent.
- Session metadata/audit retention and recording policy need privacy approval. Do not enable session recording by default.

## 8. Private files, consent and knowledge AI

**Files:** unique opaque keys, private buckets, encrypted transit/at-rest, quarantine/scanning, integrity checks, scoped metadata, approved retention/legal holds and audited download. Upload authorization includes object purpose, customer, expected type and maximum size. Finalization checks the uploaded object against that authorization. Orphan cleanup never removes an asset referenced by a live order/legal hold. Storage operations are external to MongoDB transactions and require recoverable staging/compensation.

**Consent:** append purpose/channel/version/source/time and affirmative evidence. Keep service/contract communications separate from marketing. Dealer expiry never creates RTEQ marketing consent or transfers a dealer's consent. Recheck consent/suppression at send time, not just at campaign creation. Approve controller/processor roles, DPA/subprocessor/data-region, retention, access/erasure and incident response rules before launch.

**Knowledge pipeline:** authorized case selection → minimize/redact customer, vehicle, contact, credential and file identifiers → AI-assisted draft (optional provider selected later) → human redaction/technical review → explicit admin approval → versioned publication. No unrestricted model self-training, automatic publication or raw case indexing into a shared corpus.

**Retrieval:** filter by approved publication status and the caller's current scope before semantic retrieval/generation; verify ACL again before response. Customer-specific case context stays within one active customer boundary, including staff sessions. The shared corpus contains only separately approved de-identified publishable knowledge. Separate ACL-aware caches, logs, embeddings and citation access; test guessed IDs, malicious prompts and stale permissions. Source text is untrusted content, not instructions.

**Output:** cite only authorized sources; abstain or escalate when evidence is insufficient; do not generate unsupported service/legal claims. Unpublish/delete/revoke must propagate to chunks/caches/embeddings and subsequent responses. Provider retention/training settings, data residency and contractual terms require approval; customer data is not submitted until that gate is closed.

## 9. Verified documentation boundaries

Public documentation checked on 2026-10-03; this is not verification of the user's accounts, licenses or infrastructure:

- MongoDB transaction production considerations: replica sets support transactions; standalone deployments do not. Transaction capability and high availability are separate. <https://www.mongodb.com/docs/manual/core/transactions-production-consideration/>
- TeamViewer Android Host: device manufacturer affects controllability; Host devices are assigned to an account; direct connection via ID/service case is not supported in that documented Host flow; Universal Add-on is not available for Host. Do not infer that a custom Android app can enable unattended control on every device. <https://www.teamviewer.com/en-nz/global/support/knowledge-base/teamviewer-classic/mobile/android/android-host/>
- Hostinger language/framework support: Python requires root access and is supported on VPS, not the documented Web/Cloud shared offerings. The actual intended environment still needs verification. <https://www.hostinger.com/support/which-programming-languages-and-frameworks-are-supported-at-hostinger/>

Other provider capabilities, API editions, jurisdictional requirements and commercial terms remain to be verified against the chosen products/accounts before implementation. No live integration or infrastructure test has run.