# RteQ release acceptance — schedule changes, consent, SMTP, SMS (2026-11-22)

This document is an execution checklist, **not** evidence of a staging or production pass. Never activate sending or deploy to production solely because offline tests pass.

## 1. Changed-event acceptance (transactional email only)
- Start with a real test event, a future published session, and an authorized test registrant who accepted the privacy notice.
- Change venue or date and publish. Verify the original booking snapshot stays unchanged, old pending reminders move to needs_review, the registration is marked pending acceptance and staff are prompted to contact the registrant.
- With verified operational SMTP and a staff admin session, approve and send exactly one offer to the authorized recipient. Verify the offer belongs to the current email, session, and schedule signature. Confirm a second approval conflicts.
- In a new browser, choose **Accept** deliberately (GET/link previews must not accept). Confirm the one-time token cannot be reused, session_snapshot updates, contact_required clears, and new revision-scoped confirmation and future reminders are queued exactly once. Confirm pre-change jobs cannot send after acceptance.
- Repeat with **Decline**. There must be no new confirmation/reminder jobs; the registration remains in staff follow-up. Also test cancelled bookings, removed sessions, expired offers, changed email identity, and reduced session capacity.
- Interrupt an offer email before a definitive provider response. After the quarantine threshold, its delivery_status must become needs_review, with **no automatic resend**. Staff must inspect provider logs, contact the person, and intentionally resolve the ambiguity.

## 2. Marketing verification and suppression
- Register once with the checkbox unchecked: no marketing opt-in should be queued. Register with it checked: confirmation remains pending, not verified consent.
- Open a confirmation link deliberately; verify single use, exact recipient email, event binding, expiry, unsubscribe before/after confirmation, and no automatic sales campaigns.
- For an approved user, preview a draft campaign. Only verified, current, unsubscribed=false, non-pending email identities should count; duplicates must count once. Confirm existing suppression, bounce, and complaint markers exclude contacts.
- The preview is a **sample** (maximum 500 source records), not an authoritative sending list; the response must not expose recipient addresses. If more than 500 records qualify for scanning, complete must be false.
- A live campaign sender is **not implemented/authorized** by this change. Before any activation, require send-time revalidation, atomic rate limiting (initial proposed maximum 50/hour and 200/day), durable suppression history, bounce/complaint handling, consent provenance, campaign approval, unsubscribe in every message, and legal/privacy review.

## 3. Twilio / SMS launch block
- Verify credentials only from MFA-protected administrative settings. Valid credentials must **never** enable customer SMS.
- The admin response must show sms_send_enabled=false and false release gates for phone ownership, verified SMS-specific consent, STOP/START webhook testing and sandbox delivery tests.
- Before implementing the sender, perform sandbox tests with explicit opted-in test numbers, demonstrate opt-out and re-subscription handling, sender registration/compliance checks where applicable, per-recipient throttling, provider-error quarantine, and log redaction. Keep disabled until signed off.

## 4. Staging browser checks
- Use a staging hostname reachable from an independent browser. Do not reuse the live production database, SMTP recipients, Twilio numbers, or cookies.
- Validate the homepage (responsive gutters/fonts), public event listing/details, registration (single/multi-venue and full capacity), accept/decline page on mobile and desktop, CMS registrations/approver action, operational email template editor, delivery settings and marketing audience preview.
- Use authorized test recipients only; check both Greek and English. Check unauthenticated, staff and admin roles; no secrets or schedule-offer token digests may be exposed in CMS list or network responses.
- Verify SMTP SPF/DKIM/DMARC and delivery logs; test confirmation and reminders with short-lived staging schedules. Observe quarantines/alerts on provider timeout and revoked consent. Keep campaign SMS/email sending disabled.
- Record exact staging URL, Git SHA, test actors, timestamps, screenshots, successful/failing cases and remediation in a signed acceptance report.

## 5. Merge and activation requirements
1. PR CI success at **latest head** across backend-unit, frontend, mobile-auth and desktop-pos-policy.
2. Human security review of changed-session token lifecycle, conditional updates, email privacy, role permissions, idempotence and escalation paths.
3. Controlled browser verification on a reachable staging environment, including actual authorized SMTP provider tests and failure handling.
4. Business approval of new email content and workflow; compliance review of promotional delivery and SMS regulations.
5. Backout, database backup and monitoring runbook; then a separate, explicitly authorized deployment.

**Production release remains blocked until steps 2–5 are completed.**

## Integration review note (PR #32 + #33)
- The combined branch preserves PR #32's durable `schedule_notification_pending` recovery and unique `schedule_response_id` delivery keys. An accepted response does not claim that SMTP delivery has already happened; an enabled worker creates the new confirmation and reminders idempotently.
- On an accepted schedule revision, every original-registration email job lacks the accepted revision ID and must be rejected by delivery validation. On a later revision, the prior accepted-revision jobs must also be rejected.
- An interrupted staff-approved SMTP schedule offer must be quarantined to manual review rather than automatically retried. Marketing and SMS sending remain disabled.
- CI and branch merging are separate from deployment. The staging/provider/security release gates above remain unresolved until independently verified and signed off.
