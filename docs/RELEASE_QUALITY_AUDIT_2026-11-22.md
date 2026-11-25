# RteQ OS — Quality and release audit, 22 November 2026

## Scope and confidence

This is an evidence-based **risk-prioritized audit, not a claim that every function in the repository has been individually verified**. The repository's main tree contains approximately 968 entries, including 248 backend Python files and 291 frontend JS/TS/TSX source files. The audit used GitHub source inspection, targeted endpoint/permission scans, new regression tests and CI results. The repository has separate draft PRs for changes under review.

### Reviewed paths and flows
- Authentication/account activation: `backend/auth.py`, `customer_invites.py`, `email_delivery.py`, `email_tokens.py`, `customer360_records.py`, `customer360_policy.py`, registration forms, customer 360 profiles and contact permissions.
- Media: `backend/media_storage.py`, `media_image.py`, CMS and Shop upload endpoints, media-asset reads, existing legacy storage and both Docker Compose variants.
- Events: `frontend/src/event-location-schedule.ts`, `EventLocationScheduleEditor.tsx`, CMS EntryEditor, public slot choices, editorial session validation and booking tests.
- Navigation/UX: `workspace-navigation.js`, `Layouts.tsx`, customer invitation administration and activation page.
- Selected risk-sensitive read-through: Accounting, POS, Sales, Shop, finance files, marketing consent, remote workflow, Customer 360 documents, notification center, delivery settings and their selected handlers. The apparent missing-authorization matches in selected multiline route declarations were false positives; the inspected handlers include authentication and domain permission guards.

### Corrected issues

| Area | Defect and correction | Branch |
|---|---|---|
| VPS media | The real Hostinger image-only Compose file did not mount the new media volume; non-root API could not initialize a root-owned volume. Added media-init, volume mount, environment and dependency. | PR #34 |
| Media conversion | CMS accepted non-JPEG/PNG/WebP Pillow inputs and lost transparent PNG alpha; Shop and CMS differed. One sanitizer now restricts formats, pixels and bytes, applies EXIF rotation, strips metadata, keeps transparency and runs off the event loop. | PR #34 |
| Media concurrency | Existing file check then os.replace could overwrite a concurrent upload with the same ID. Atomic link-without-overwrite and regression test. | PR #34 |
| Event editing | Globally interleaved venue sessions prevented adjacent same-venue hours grouping; fixed grouping with stable session IDs. | PR #34 |
| Event time zone | Browser-local datetime interpretation differed from the Europe/Nicosia slot editor. Unified conversions and marked derived primary event details read-only. | PR #34 |
| Event UX | Cloning a location reused the same date, causing immediate overlap; copied schedules now start on following date. | PR #34 |
| Account invitations | Outbox and invitation/audit issuance could be partially committed. Moved resend, outbox insertion and audit into one MongoDB transaction. | PR #35 |
| Invitation expiry | Sent but unused invitations were not transitioned from pending on expiry. Periodic sweep and status/expiry index added; revoked links clear token digests. | PR #35 |
| Customer duplicates | Public signup checked only account emails; now blocks imported customer emails, linked CRM contact emails and matching business VAT numbers, directing users to existing-account activation instead. | PR #35 |
| Invitation UX | Added a delivery-status refresh, explicit resend wording and a direct link to the contact editor when a customer has no contact to invite. | PR #35 |

### Verification expectations

1. PR #34: backend image and deployment contract tests; frontend hourly scheduling/Jest tests; production build; staged Hostinger Compose validation. **Actual remote Docker volume read/write and image persistence after container recreation are not proven by GitHub CI.**
2. PR #35: backend invitation unit and disposable MongoDB transaction tests, including stale/revoked links, same-customer reuse, verified existing account, resend, expiry and duplicate registration protections; frontend activation tests/build. **SMTP, account email delivery and portal login must be verified with authorized staging test accounts.**
3. Run merged-branch integration validation after both PRs are reviewed to detect any interactions with the shared auth, CMS and customer models.
4. Do not enable production marketing, SMS, live payments, or invoice/stock posting through these fixes; their existing release and approval gates remain in force.
5. Do not deploy with `docker compose down -v`; back up both MongoDB and the `rteq_media_data` volume before media deployment.

### Remaining system-wide audit coverage

This review does **not** certify every repository function, every role or every responsive screen. Further independent passes should inspect the entire Sales and POS state machines, refund/payment idempotency, data export permissions, AI prompt/data boundaries, mobile API compatibility, CMS global-style overrides, keyboard accessibility, responsiveness, operational alerts and recovery drills. Promote changes only with a reproducible issue or test and keep risk-sensitive behavior behind existing approval gates.

### Pull requests
- [PR #34 — Multi-location events, CRM navigation and persistent uploads](https://github.com/MikeCy-com/RteQ-Solutions/pull/34)
- [PR #35 — Existing-customer invitation and profile linkage](https://github.com/MikeCy-com/RteQ-Solutions/pull/35)


## Continued audit: additional integrity fixes

The continued review added these checks after the initial report:

- Existing customer invitation acceptance writes its audit event **inside the same MongoDB transaction** that links the user/contact and consumes the token. Failure of the audit write must roll back all three.
- Resending or revoking a pending invitation atomically invalidates its token and cancels old, unsent email outbox jobs with sensitive token data removed. In-flight SMTP cannot be recalled, but such links cannot be redeemed.
- Contact eligibility now requires the baseline `customer.read` portal permission; the invitation panel explains disabled customer portal, incomplete classification and insufficient contact access before allowing Send.
- Hostinger image-only API dependencies are reinstalled when the contents of `backend/requirements.txt` differ from the last successfully applied file. The comparison uses `cmp` so Docker Compose does not interpolate unescaped shell variables.
- Event publication and the follow-up reconciliation are now connected by an atomic revision-bound pending field. A dedicated bounded worker replays incomplete reconciliations after exceptions or API restart, and an internal operational alert exposes remaining work to staff.
- Publishing an event with appointment capacity below the number of already accepted bookings is rejected rather than silently overbooking it.
- Tests were added for these behaviors, including transaction rollback, portal revocation, event recovery, changed capacity, and Hostinger configuration.

**Follow-up before release:** both draft branches share initialization, server startup and CI configuration. They need a merged-head integration check and authorized staging acceptance before any production deployment; separate passing CI runs are necessary but not sufficient.
