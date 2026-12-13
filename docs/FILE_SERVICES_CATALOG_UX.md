# File Services: managed catalogue, read methods and customer order entry

## Intent
Use the supplied reference screenshots as an interaction reference, not as copied website assets or a new payment processor. Keep the RTEQ layout, typography, routing and global theme tokens. Use the current order, private upload, malware scan, pricing snapshot, balance reservation, technician work and independent QA flows.

## Routes
- Customer: `/portal/files` orders; `/portal/files/services` searchable active services and token prices.
- Staff: `/workspace/files` unified queue; `/workspace/files/services` managed service catalogue; `/workspace/files/read-methods` read-method editor for `catalog.write`; `/workspace/files/vehicles` existing vehicle database when permitted.
- All views share the existing File Services top tabs. Individual orders retain `/portal/files/:id` and `/workspace/files/:id`.

## Service catalogue
The existing `file_services` collection remains the sole source of service titles, categories, descriptions, service-specific dynamic questions, technician skills and `token_price` (integer credits). The supplied service/credit list populates these same service records; it is not a separate price-list module, collection, product catalogue or checkout flow. Each supplied credit price is stored directly on its matching service record in `token_price`. Authorized staff with `catalog.write` can add, edit or **deactivate** services. The customer list shows active services only. Service removal is a status change, not deletion; completed and draft orders keep their immutable item and token-price snapshot. Changes only affect newly created orders. Availability, entitlement, verified fitment, payment reservation, allowed services and independent QA remain enforced on the server.

## Read methods
`file_read_methods` stores a stable code, bilingual names, sort order and active/inactive status. Startup seeds Alientech, FLEX, AutoTuner, PCM Flash, TOPDON and Other tool **only if absent**. Staff can rename, reorder, add, deactivate and reactivate; the stable code is immutable. Unique code index prevents duplicate catalogue entries. Inactive methods disappear from new customer requests, but old orders retain their `technical_intake.read_method` snapshot. Ordinary portal users only receive active, public fields. Changing a global method must not silently edit the verified read/write-method evidence attached to particular control units in the tuning vehicle catalogue.

## Customer request
- Customer can browse active services and credit prices, select a service, then provide vehicle/ECU details.
- Additional details now include hardware number, software number, ECU type, registration plate and an optional staff-managed read method; unknown methods can be left blank for technician review.
- Saving creates the existing customer-owned **draft**, then navigates to the existing secure order detail to upload an original file. Scanning and compatibility approval are still required before submission. **Do not create an unscanned uploaded file directly in the request modal.**
- The displayed total is an estimate; the server calculates and snapshots actual selected service prices from the database, never from client-supplied amounts.
- Screenshot deposit/PayPal interfaces are examples only. This change does not activate PayPal, card checkout, payment credentials, or automatic real-money credit purchases. Existing wallet/funding rules remain intact.

## Acceptance tests before merge or deployment
1. Add a new read method; bilingual label and order update should appear for customers, and only active methods should be selectable. Deactivate an existing method and verify historical order snapshots remain intact.
2. Create a service with a token price; search/filter as a customer, then select it into a draft. Change its price and verify the old draft keeps its original price and new drafts use the new price.
3. Confirm a customer cannot access staff endpoints or choose an inactive read method. Verify role changes revoke editing.
4. Select make/model/variant/ECU, fill HW/SW/license/read method, create draft, upload a clean original on its order page, then submit, assign, generate a technician revision, have a **different MFA-verified reviewer** approve and download the output.
5. Verify scanner unavailable/rejected remains fail-closed, duplicate submits and refresh do not create duplicate orders or uploads, and old File Service/vehicle routes still work.
6. Run backend targeted unit tests + frontend tests/build, then browser smoke in EN and EL on narrow and desktop viewports.
7. Because draft PR #36 changes the same File Services and private storage workflows, merge only after combined-head integration and staging validation; do not overwrite #36's progress-aware upload and scanner UI.

## Reliability follow-up (24 November 2026)

- Customers can specify the exact device name when selecting the persisted
  Other tool read method. The backend requires that name and rejects a stale
  custom name for any different method.
- The service price list and customer total consistently say **tokens**.
  Prices are still snapshotted on the server, not trusted from the browser.
- Read-only WinOLS job candidates are customer-order scoped, even when the
  account holds tuning-management permissions. The licensed agent is opt-in.
- Windows WinOLS search tickets use a unique per-lease folder with strict
  expiry; success, failure and timeout clean the original file. Old
  abandoned folders are swept without touching unrelated files.
- These are code and static contract improvements, **not live acceptance**.
  GitHub Actions must execute the frontend/backend builds and integration
  tests before the PR can leave draft.

## Provider-neutral customer progress and conservative delivery estimates

Customer order detail includes an API-produced `customer_progress` view:
received → technician processing → quality check → ready. Additional review
appears as a neutral technical state. Neither WinOLS names, project-match
scores, no-match alerts, internal technician notes nor agent metadata are
included in the customer projection. Customer UI deliberately hides the
internal `sla_due_at` target and displays a distinct **estimated delivery
window**, clearly not a guarantee.

ETA policy (file_delivery_eta.py):
- Real observed `submitted_at` → `items[].fulfilled_at` durations for
  completed orders, from the last 365 days; excludes missing or invalid
  timestamps and unusually long/inconsistent samples.
- A particular technician and service with at least eight samples takes
  precedence; otherwise require at least sixteen service samples.
- The *90th percentile* rather than the mean, plus 35% buffer and 12 hours
  QA time. Multi-service orders sum unfinished service estimates.
- Never show a speculative deadline with sparse data. Never slide an old
  deadline forward on page refresh. An elapsed due window is replaced with
  a clear 'team is updating the delivery estimate' message.
- A candidate similarity from the WinOLS agent **cannot accelerate ETA**.
  A scoped manager must verify HW, SW, flash layout, checksum, ownership,
  fitment and a technical note. Even then, an accelerated window requires
  at least 8 technician-matched or 12 general matched completed service jobs;
  a 24-hour minimum remains. The customer never learns which search provider
  was used.
- A manually verified candidate changes ETA eligibility only. It **never**
  uploads, publishes or delivers ECU calibration binaries, charges a wallet,
  or bypasses independent MFA QA. If no reliable history exists, show
  'estimate being confirmed', not a made-up short time.

## Staff actions when no matching project is found

WinOLS agent results with `no_match` or `failed` set
`action_required=true`, `action_status=open` atomically on the search job.
Authorized staff see a high-visibility alert at the File Services dashboard
and relevant technical order page, refreshed every 45 seconds. Alerts remain
open until an assigned technician or authorized manager acknowledges or
resolves them with a mandatory reason. Resolved means only *manual action
handled*, not file delivery or payment approval. Audit events preserve the
actor and action, not private file contents. Alert queries scope results to
customer orders the staff member is authorized to handle.

A no-match result does **not** change the customer status and does **not**
generate a customer notification about internal providers. Customers continue
to see the RTEQ technician-processing workflow while staff investigate.

## Acceptance additions

- Regression-test both real and sparse completion histories, overdue
  estimates, multi-service delays, and verified/unverified match cases.
- Verify customer API/UI never expose WinOLS, source refs, no-match alerts or
  technical-worker paths and do not mistake internal SLA targets for ETA.
- Verify assigned technician and scoped manager alerts, mandatory action
  notes, alert acknowledgement, auditable resolution, and no wallet/file
  side effects.
- Run staging browser tests for customer and staff in EN/EL; validate ETA
  against actual prior service outcomes before choosing any customer-facing
  prediction policy. Estimates cannot guarantee an upper-bound finish time.

### No-match ETA recovery

When an internal match fails, the portal keeps the usual RTEQ processing
stage, but suspends the previously projected window. While a staff action
is open, customers see a neutral 'delivery timing under review' message.
After staff resolves the action, any subsequent ETA uses **only completed
historical jobs with resolved manual-path exceptions**, not successful
fast-path jobs. If that cohort lacks eight same-technician samples or
sixteen service samples, the UI continues to say the estimate is being
confirmed. This avoids pretending that an automated search failure is an
ordinary fast delivery.
