# Event registration automations (per-event, registration-linked)

The website CMS creates an event automation configuration as soon as a real event draft is created. Authorized marketing staff can edit the same workflow at **Website CMS → Events → open event → Automations** or at **Marketing → Automations → Event registration workflows**. Workflow templates are separate for each event (identified by the immutable event ID).

## Personalization and scheduling

Each accepted public event registration stores its exact `event_id`, `contact_id`, submitted `full_name`, language, `session_id`, and a snapshot of the selected published session/location/time. No demo contacts are ever inserted or eligible for delivery. The delivery queue uses a unique `event:{registration_id}:{step_id}` key and is populated **only after** an actual registration has been accepted in the production database.

Editable message variables: `{{name}}`, `{{event}}`, `{{location}}`, `{{date}}`, `{{time}}`, and `{{business}}`. The worker resolves the actual registrant from the registration and CRM contact, and uses the published event to confirm the identity and current session. Events marked cancelled/postponed/completed, cancelled registrations, changed venue/times, or changed recipient email are suppressed or flagged for review; nothing is invented. Names, sessions, and email addresses are **not** copied into queued job documents.

The default operational workflow has:
- Immediate **registration receipt/confirmation** after successful event registration (not payment or guaranteed attendance).
- **24-hour reminder** before the specific selected session (only if the registration occurs before the reminder is due).
- A separate **pre-event sales tips** draft, **disabled** by default. Promotional steps cannot be enabled until a verified email opt-in + unsubscribe mechanism and reviewed marketing sender exist.

Staff can edit EN and EL subject/body text, timing in hours, and operational step enablement, add/removes reminders (up to 10 steps), and preview placeholders. No AI content, fake event names, prices, offers, or session details are invented.

## Delivery and privacy gates

The system's existing SMTP delivery adapter is reused. Even with a configured SMTP relay, event delivery is OFF by default. Only after staff approve staging provider tests should an administrator enable the event email policy in **Settings → Integrations → SMTP & Twilio**. The managed database policy defaults **OFF** and is gated by verified SMTP and a successful self-test to the administrator's verified address. For an emergency hard stop, set the **private** environment variable:

```dotenv
EVENT_AUTOMATION_EMAIL_ENABLED=0
```

This also requires valid `SMTP_HOST`, `SMTP_FROM`, `SMTP_SECURITY`, `SMTP_PORT`, credentials as applicable, and `PUBLIC_APP_URL`. Do not put secrets in Git. Recreate **API only** when changing container env, preserving all MongoDB volumes and production state.

The event worker atomically claims due messages, revalidates recipient/email, registration status, event publication, and session time immediately before delivery. A failed or ambiguous SMTP attempt is marked `needs_review`, never blindly retried; manual inspection must establish provider acceptance first. Outbox receipt status and send history are kept in the event automation queue.

On an explicit acceptance of a revised schedule, the worker may create a second set of revision-specific operational jobs using a unique schedule fingerprint. Previous jobs are never reopened, and stale-revision jobs fail sender-side validation. A durable pending flag means accepted revisions recover after a worker crash. The operations monitor alerts when confirmation work or uncertain schedule-offer delivery needs staff review.

**Phone/SMS delivery is NOT implemented or enabled here.** Marketing's Twilio settings are still advisory and no consented sender is available. The registration's optional marketing-interest checkbox is **pending only**, not verified double opt-in; therefore all promotional email/SMS remain prohibited by the backend and cannot be enabled through UI/API.

## Acceptance tests before rollout

1. Create two **real, unpublished test events** with different titles, dates, and locations. Verify configurations and per-event edits remain isolated. Use authorized testing addresses only.
2. Publish one test event and register a controlled recipient. Verify the exact name, event ID, selected session ID, city/date/time and preferred language reach the queue; verify no other event's contacts are selected.
3. Disable worker sending; verify queued jobs remain unsent. Enable only in staging with a sandbox SMTP mailbox and verify receipt + correct timing once.
4. Cancel registration, withdraw event, or change the selected session venue/time, and check queued reminders are cancelled or marked for review before send.
5. Verify no promotional job and no Twilio/SMS action is created even when marketing_interest is checked. Do not use real customer emails to test without consent.
6. Verify multiple app replicas do not claim the same job; reconcile any `needs_review` rows manually before enabling live email.
7. Review GDPR purpose notice, notification preference controls, unsubscribe/double opt-in, email domain authentication (SPF/DKIM/DMARC), rate limits, retention, monitoring and ability to stop the worker. Promotional lifecycle remains blocked pending separate acceptance.

**Status:** Source integration and CI coverage only until staging SMTP and real user/browser acceptance complete. No production delivery approval is implied. See `docs/EVENT_MESSAGING_STAGING_ACCEPTANCE.md`.
