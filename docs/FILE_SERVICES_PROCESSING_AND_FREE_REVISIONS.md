# File Services — processing engine, closure and free aftercare

**Branch:** PR #39 (draft; not approved for production). This design reuses the existing RTEQ File Services order, private file storage, scanning, wallet, assignment, and MFA quality-review workflow.

## Customer order animation

The same signal/packet visual language as RTEQ's established no-connection network indicator is used as an **inline File Processing Engine** on the individual file order. It has four persisted stages: Received, Technical Processing, Quality Control, Complete. Nodes are connected by moving packets when the order is actively being processed, with a dark branded card using the global accent token. The display is responsive and obeys `prefers-reduced-motion`. On hold, packets stop. On completion, animation stops and the panel reports that the order is closed.

Animation reflects **server-reported order status**, never made-up percentages, fabricated live WinOLS data or a fake completion countdown. Customer status text is provider-neutral. Staff have the same stage visual on the technical detail page, with their separate internal controls.

## Completed / closed orders

A technician may upload an output and submit it to QA, but **that action alone does not close the order**. Independent MFA-reviewed QA checks the scanned return file and confirms its service-item assignment. The existing `file_workflow.quality_review` then marks each item `fulfilled`, snapshots the delivered output, and sets the order `fulfilled` only once all items are done. This release records `closed_at` on that completed transition. The portal labels `fulfilled` as **Closed · Delivered** without breaking existing database/status contracts.

Customer File Services history keeps a permanent order link, and closed orders additionally show **Report a problem**. The order detail retains the download of the last clean, previously QA-approved delivery.

## Free problem revision (delivered file only)

A customer selects the delivered service, clicks **Report a problem · Free revision**, selects an issue category (performance, read/write/checksum, vehicle fault, other), and describes the problem.

The API `POST /file-orders/{order_id}/items/{item_id}/revision-requests` confirms:
- authenticated customer ownership and file-write permission
- a previously fulfilled item with a recorded delivered output
- an existing, clean, non-deleted, service-linked approved output asset
- no existing open revision request and no pending refund review
- optimistic record version to block duplicate simultaneous requests

After these gates, this **specific file-problem** request is automatically created as an included, zero-token revision: `kind=delivered_file_problem`, `status=approved`, `included=true`, `billing_status=included`, `additional_charge_tokens=0`. The selected service item transitions to `revision_requested`, its revision counter increments, the order's previous `closed_at` is cleared, and the existing assigned technician plus managers receive the standard file-order event notification. The original delivered file and its audit trail are kept; unreviewed technician outputs are **never** shown to customers.

No wallet reserve, refund or capture is performed at reopen. The existing `quality_approval_capture_plan` must also return **zero additional tokens** when the replacement is independently approved. The replacement must undergo scanning, technician submission and independent MFA quality review before it can be delivered and the order becomes closed again. New customer file-problem requests cannot be sent to a paid quote flow.

Older already-created quoted revision records remain available so existing accepted financial contracts are not silently discarded. They are **not** used for new delivered-file problem requests.

## Release checks

1. Customer order closes only after the final independent QA approval; no unscanned output or single technician action bypasses QA.
2. Customer can locate a closed order through File Services history, download the previously approved file, report a problem and see the free/no-token message.
3. Two simultaneous problem requests cannot duplicate a revision; new requests are blocked while one is open.
4. An open revision retains existing charged tokens and requires zero additional tokens on the next QA approval.
5. A reopened order cannot reveal unreviewed outputs, private storage paths or provider matching metadata.
6. A failed replacement keeps the free revision open and actionable for technical staff.
7. Test mobile/desktop, EN/EL copy, reduced motion and accessibility.
8. Verify CI + staging, plus the existing PR #36/#37 upload, scanning, revisions, wallet and MFA QA flows, before merging PR #39.

## Live stage refresh (customer order)

The open customer order polls the scoped server order detail every **30 seconds**
while the page is visible, automatically reflecting technician assignment,
processing, QA, closure and free revisions. Polling stops when the component is
unmounted or route changes. A failed refresh pauses the packet animation,
marks the stage as temporarily unavailable and withholds a stale historical
ETA instead of pretending an old response is fresh. Recovery restores the
server-confirmed stage. No artificial percentage or scheduled progress
animation is allowed.

The client continues to use its authenticated order scope; status refresh
never calls internal WinOLS endpoints or exposes technical matching details.

## Historical approved output versions

When a reopened item is delivered again, the customer retains access to
previously approved output versions recorded in the order's revision request
history, as long as the objects still exist and pass their download-time
scanner/sha checks. The same `customer_approved_delivery_ids` allowlist
is used for both the customer order response and protected download endpoint.
Intermediate uploaded files, technician drafts and pending QA outputs are not
included. This is independent of whether the order is open or closed.

The staff technician page also labels a completed `fulfilled` order
`Closed · Delivered` without changing legacy persisted status values.
Historical fulfilled orders created before `closed_at` was introduced
remain closed based on their persisted `status`.
