# RTEQ event messaging — staging acceptance gate

**Status:** checklist for a controlled staging exercise, **not** approval to use customer email/SMS or deploy production. Complete each item with a dated result, staging commit SHA, authorized test addresses, and reviewer initials. Do not put credentials, tokens, phone numbers, or recipient email addresses into issue comments or logs.

## Preflight: isolate and identify staging

- Confirm the deployment is separate from `rteqsolutions.com`, uses a non-production database, and references the exact reviewed Git commit. Take a staging snapshot or establish a tested rollback point.
- Set `EVENT_AUTOMATION_EMAIL_ENABLED=0` while preparing events. Check managed event email policy is OFF and marketing/SMS sends remain disabled. Keep legitimate customers and phone numbers out of all test records.
- Confirm staging HTTPS origin, certificate, `/api/health`, same-origin API requests, and that browser cookies and CSRF work. A reachable homepage alone is insufficient.
- Review GitHub CI for backend unit, frontend, mobile auth, and desktop/POS policy. Fail this gate on any red or cancelled required job.

## Browser and API acceptance matrix

| Area | Controlled action | Expected result |
| --- | --- | --- |
| Public website | Open homepage, event list/detail and event registration on desktop and mobile sizes | Existing typography, page widths, nav and bilingual content remain consistent; no browser console errors |
| CMS access | Log in as an authorized admin with MFA, then attempt the schedule-offer action as a non-admin | Admin action visible/authorized only to eligible roles; non-admin API request denied |
| Registration | Publish a future test event with two slots, register an owned test inbox, then repeat registration | One real registration, no duplicates or overbooking, correct original slot snapshot |
| Rescheduling | Change session date and venue, publish twice | Affected registration is marked pending once; original snapshot preserved; earlier reminders marked for review |
| Staff offer | Enable staging-only tested SMTP and managed policy; approve one offer to an authorized inbox | Exactly one individualized email with correct new time/location, not a broadcast; second approval rejected |
| Recipient accept | Open offer URL, refresh without clicking, then click **Accept** | GET/preview does not accept; deliberate POST records acceptance once; repeat/replay rejected |
| Recipient decline | On a separate fresh registration, click **Decline** | Original snapshot retained, follow-up visible; no changed-session reminder sent |
| Recipient identity | Change test contact email between offer and click; reuse an expired token | Changed identity and expired token rejected without applying a schedule update |
| Publication race | Republish a changed/cancelled event while an offer is pending; test simultaneous accepts on one link | Stale offers rejected, no duplicate acceptance, no erroneous notification |
| Accepted revision queue | Accept a future revised booking with controlled SMTP policy ON | New signature-scoped operational confirmation/reminder jobs queued once; old jobs are never reopened |
| Failure and recovery | Interrupt worker after acceptance; simulate ambiguous SMTP response, then restart | Pending revision work recovers once; ambiguous sends stay `needs_review` and require human reconciliation, never blind retry |
| Monitoring | Trigger the controlled pending-review conditions above | Aggregate operational alerts appear for uncertain offers and unprocessed accepted-revision work, with no personal data |
| Marketing consent | Register with optional box unchecked, then checked in a separate test | Unchecked queues no consent email; checked remains pending until deliberate verification, then can be unsubscribed |
| Marketing preview | Create a draft campaign with mixed eligible, invalid and duplicate test contacts | Sample-only distinct eligible address count; no recipient list; email `send_enabled=false`; SMS count=0 |
| Twilio settings | Validate account with sandbox credentials, without sending any SMS | Only the account credentials are verified. Sender ownership, mobile opt-in/STOP/START and carrier approval remain NOT verified; all SMS sends OFF |
| Settings protection | Test SMTP/Twilio settings reads and writes across roles and revoked MFA | Credentials never returned; non-admin or non-step-up writes denied; configuration changes disable old verification |

## Required gate evidence

- Export CI run URLs and reviewed commit SHA; record screenshots for homepage, booking, CMS event roster, email automation editor, and SMTP/Twilio settings, with any personally identifiable data redacted.
- Compare the live staging activity history against the expected one-time states: `pending`, `accepted`, `declined`, `needs_review`, `sent`, and `expired`.
- Confirm one test receipt in an **owned** mailbox and its personalized date/time/location; inspect SPF/DKIM/DMARC and safe message headers.
- Record failures as reproducible issues, rerun CI after code corrections, and rerun all affected browser steps after each staging change.
- Confirm rollback restores only the staging services and preserves its database. Do **not** overwrite production volumes, change production DNS, or activate customer communication as part of this checklist.

## Explicitly blocked even after passing CI

**Promotional email and all SMS sending are not release candidates.** Verified audience previews and Twilio account verification are not mailing/sending authorization. Campaign delivery still needs send-time suppression/consent, unique-recipient enforcement, one-click unsubscribe in every message, atomic hourly/daily caps, bounce/complaint handling, explicit business approval, and applicable legal/privacy review. SMS also needs number ownership, channel-specific opt-in, STOP/START, regional carrier rules, webhook signature validation, and sandbox-to-production verification.

**Production promotion requires a separate sign-off** after the above staging acceptance. Merging a green branch is not deployment approval.
