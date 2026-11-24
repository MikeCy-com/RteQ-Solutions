# File Services: managed catalogue, read methods and customer order entry

## Intent
Use the supplied reference screenshots as an interaction reference, not as copied website assets or a new payment processor. Keep the RTEQ layout, typography, routing and global theme tokens. Use the current order, private upload, malware scan, pricing snapshot, balance reservation, technician work and independent QA flows.

## Routes
- Customer: `/portal/files` orders; `/portal/files/services` searchable active services and token prices.
- Staff: `/workspace/files` unified queue; `/workspace/files/services` managed service catalogue; `/workspace/files/read-methods` read-method editor for `catalog.write`; `/workspace/files/vehicles` existing vehicle database when permitted.
- All views share the existing File Services top tabs. Individual orders retain `/portal/files/:id` and `/workspace/files/:id`.

## Service catalogue
The existing `file_services` collection remains the sole source of service titles, categories, descriptions, service-specific dynamic questions, technician skills and `token_price` (integer credits). Authorized staff with `catalog.write` can add, edit or **deactivate** services. The customer list shows active services only. Service removal is a status change, not deletion; completed and draft orders keep their immutable item and token-price snapshot. Changes only affect newly created orders. Availability, entitlement, verified fitment, payment reservation, allowed services and independent QA remain enforced on the server.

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
