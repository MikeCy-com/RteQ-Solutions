# Customer 360 implementation — 2026-10-11

## Inspection and approved sequence

User approved Customer 360 independently of the separate Shop overhaul. Full requirements: `CUSTOMER360_REQUIREMENTS.md`. Existing React/FastAPI/MongoDB, HttpOnly sessions/TOTP/CSRF, CRM, catalogue, shared support/file services, ledger, private storage and portal messages are reused. Existing black/white interface and orange accent are preserved.

Inspection found:
- One real customer and one purchased tool; no existing update licenses, support entitlements, standalone devices, invoices, payments or wallet entries in inspected collections. No real records were deleted or reset.
- `Customers.tsx` contained duplicate Tools & Licenses tabs, a standalone Devices editor and a second structured-asset editor. `ai_data.py` was another write path into tools, licenses and devices.
- `entitlements` mixed license types; `devices` was independent of tools. `customer_tools` remains authoritative, support stays in `entitlements`, update licenses use `update_licenses`; other subscriptions use `subscriptions`.
- MongoDB is standalone: transactional financial posting is intentionally unavailable. TeamViewer provider verification and malware scanner remain unconfigured; failures must not claim success.

Controlled implementation plan executed:
1. Reuse existing CRM identity/catalogue, support/file/message routes and secure object storage. Preserve IDs and existing valid records.
2. Add typed Customer 360 records and versioned edits, domain-specific backend permissions, aggregate-only summaries, separate license lifecycles and embedded remote endpoints.
3. Add repeatable additive migrations with manifests, preserve legacy devices/ambiguous licenses in staff-only review metadata, and remove duplicate navigation/writers.
4. Replace customer detail with 15-domain bilingual responsive workspace; wire forms to real APIs. Reuse canonical file workspace and shared support messaging.
5. Persist invoice drafts/payment/token-credit review requests without posting financial balances. Add scoped private documents and platform-scheduled in-app expiry notices.
6. Verify frontend/backend, cross-customer/dealer isolation, permission denials, lifecycle independence, accurate blocked states, responsive layouts and regressions.

## Implemented scope
- Persistent customer header, summary metrics derived from records, recent audit events, business edits and separate billing/shipping addresses.
- Contacts with independent roles/language/preferences; linking existing portal members with per-contact backend access restrictions, never duplicate customers or invented invitations.
- Multiple purchased tools, catalogue selection/manual registration, serial checks, embedded Windows/Android remote endpoints, unknown provider state, versioned editing and history.
- Update licenses, support licenses and subscriptions; independent dates/statuses, expiry summaries, registration, editing, renewal, suspension/reactivation/cancellation with history and duplicate checks.
- Customer-scoped tickets, assignment/status/priority, internal versus visible replies; actual support entitlement enforcement; scoped portal conversations and replies.
- Vehicle registration/edit, including make/model/year, engine, transmission, fuel, ECU/TCU identifiers, registration country, mileage, modifications and technical notes; vehicle links to existing tickets and file orders; customers request file services through the portal, and staff continue work in the shared order workspace. VIN and registration plates are encrypted at rest, masked in ordinary API responses, and revealed only through an audited owner or permissioned-staff action. Legacy plaintext identifiers are moved to encrypted fields during the repeatable startup migration; audit entries contain field names, never identifier values. Audit log endpoint preserves actor/order/asset associations.
- Private note add/edit/soft-delete/pin/priority/category with preserved edit history; a workspace-wide quick action; optional clean scanned document attachment, UTC reminder, and authorized staff mention. Mentions alert the selected staff member; reminders alert the note author through a recipient-scoped staff notification feed. Notes and alerts are never returned to customer APIs.
- Financial ledger-derived wallet summaries and CSV; invoice line drafts, unverified payment review requests and token-credit requests with separate source/method, invoice decision, audit and idempotency keys. No posted credits, fabricated payments or issued invoices.
- Private document upload with category/visibility and authorized downloads only after clean malware scan; quarantine blocks unavailable scanning safely.
- Sender/channel/purpose-specific consent history. Customer settings restrict existing portal/support/file/wallet operations; status/ownership changes audited.
- Daily UTC in-app expiration alerts and five-minute due private-note reminders via `.emergent/crons.yml`; bearer-authenticated scheduled envelopes and deduplicated run/notice keys. Customer expiration alerts respect the in-app preference; private-note mentions and reminders are delivered only to their staff recipients. Customer transactional notices use the durable SMTP outbox when configured and only for verified portal members with customer/contact settings and personal email opt-in enabled; private-note reminders remain in-app and staff-only.

## Intentionally blocked / remaining
- Real financial postings, issue/PDF/send invoices, payment allocations, refund/hold/reversal approval workflows require approved Cyprus tax/invoice/refund rules and transactional database infrastructure.
- Managed Resend and SMS are not implemented here. Customer/dealer mobile push uses the opt-in Expo Push integration documented in [Mobile push](MOBILE_PUSH.md); delivery stays disabled until EAS and backend push credentials are configured.
- Actual TeamViewer connection/start/completion remains provider-gated; consent/request/assignment metadata is not a connection claim.
- Staff-reviewed legacy-device mapping is implemented, preserves source/endpoint/tool IDs, uses conflict checks and keeps source records read-only for history. Ambiguous legacy licenses can now be explicitly classified by authorized staff as update licenses, support licenses or other subscriptions. Classification records the reviewer and reason, preserves the source as read-only history, requires a purchased-tool selection for update licenses, and holds incomplete/invalid coverage as suspended pending staff correction. Customer relationship ownership changes are revision-checked, require a reason, deactivate grants for the prior owner and are now visible in a staff-only history panel with organization names, actor and timestamp. Staff can administer dealer contracts and explicitly scoped customer grants in the dedicated Dealer access workspace; contract suspension/termination revokes grants and reinstatement requires grant-by-grant review. A dual-party transfer approval process is not specified and remains pending. No source records are destructively migrated.
- Signed mobile package and physical-device push acceptance remain deployment follow-ups; the app and opt-in Expo push path are implemented. Customer statement PDF/export, support response-time analytics and renewal usage reports remain follow-ups.
- Shop module work is separate and pending its complete brief. Guest checkout remains disabled.

## Verification
Backend compile and TypeScript/build checks pass. A startup index mismatch was fixed by preserving the existing `id_1` definition instead of replacing its sparse option. Preview health responds 200.

- Iteration13: 8/8 API regressions; actual UI MFA login, exact15 navigation sections, responsive smoke.
- Iteration14: 8/8 additional API checks plus baseline8/8 rerun; persisted browser CRUD across tools/endpoints, independent licenses/lifecycle, contacts, vehicles, private notes, invoice/payment/token review forms, settings, messages, support and documents.
- Iteration15: 6/6 focused security tests (remote permission separation, dealer active/revoked/expired grant scope, technician assignment isolation, cross-customer object IDs and per-user read states). Temporary active service verified the complete file-order form, required fields,123-token snapshot, canonical workspace and history; no permanent business service/pricing seeded.
- Iteration16: private-note editor now includes safe document attachment, timezone-aware reminders and permission-checked staff mentions. The five-minute reminder worker is separate from license expiry; staff notices are recipient-scoped and contain no note body. Frontend validation: 16/16 suites and 41/41 tests; production build and backend `compileall` pass. Direct backend `pytest` could not run because `pytest` and `python-dotenv` are missing from the supplied Python runtime; the reminder timezone validator was exercised with an isolated Pydantic probe.
- Found/fixed migration-dialog stale list: settings depended only on the customer record version, while mapping increments the tool version. Review now reloads on the workspace refresh version independently of the settings form. Main-agent Playwright retest confirmed immediate removal of the pending mapping action and persisted mapped state after reload.
- No runtime APIs mocked. Financial posting and TeamViewer start remain explicitly blocked; document uploads quarantine safely without malware scanning. Actual business file-service catalogue is empty and requires business configuration.
