# Marketing consent: verified email opt-in and withdrawal

Event registration includes an **optional unchecked** marketing-interest box. This is not consent by itself. Only a successfully accepted real event registration with `marketing_opt_in=true` and an exact CRM email identity may queue a verification request. No demonstration/fake contacts are created.

## Lifecycle

1. Registration records immutable `event_id`, `contact_id`, `session_id`, and the exact submitted email. The marketing request is issued separately and never blocks the booking itself.
2. The contact remains `marketing_consent=false` with `marketing_opt_in_pending=true`. A 256-bit bearer token is generated; only its SHA-256 digest is stored on the contact. An encrypted copy is placed in the existing transactional email outbox with a 48-hour expiration.
3. The account email worker checks that the pending token, exact email identity and **actual opted-in event registration** still match before sending a bilingual consent verification email. The email includes a confirmation link with the token only in the URL fragment (not server URL/query), plus a self-service unsubscribe link. It contains no promotional material, offers or unverified event-specific claims.
4. The public consent page requires an explicit POST/button click; link previews or security scanners that only fetch a GET cannot grant consent. Successful confirmation writes `marketing_consent=true`, timestamp, source event ID, and an encrypted unsubscribe token. The one-time verification request is invalidated.
5. Self-service unsubscribe revokes consent (or a still-pending request), records the opt-out timestamp and an activity, and invalidates the token. Unknown or already-used unsubscribe tokens return the same generic success response to avoid contact enumeration.
6. Staff cannot grant marketing consent on someone's behalf. Previous opt-outs are not automatically re-enabled by later registrations.

## Release and compliance gates

**All promotional email and SMS sending remains disabled**. The existing marketing automation backend refuses enabled marketing steps and enabled SMS steps. Verified consent alone does not authorize outbound campaigns. Before enabling those, complete compliant sender implementation, suppression-list checks at send time, unsubscribe links in every campaign, GDPR notice/legal review, retention controls, SPF/DKIM/DMARC, delivery monitoring, rate limits, and real staging tests.

For test acceptance: register a controlled email with marketing unchecked (no opt-in job), then checked (one pending token, not consent). Ensure confirmation is sent only to that controlled email; verify the link via deliberate button click and ensure it cannot be reused; test opt-out both before and after confirmation, language, expiration, contact email mismatch, cancelled event-registration suppression, and no promotional outbound sends. The earlier Hostinger staging hostname is not presently verified reachable. No production deployment or live provider enablement is implied by merging.

## Read-only audience readiness preview

A draft campaign may request `GET /api/v1/marketing/campaigns/{campaign_id}/audience-preview` with `marketing.write`. The response contains only aggregate counts, conservative future rate-limit defaults (50/hour and 200/day for email), and an explicit `send_enabled=false`. It samples at most 500 matching CRM records and exposes `complete=false` if the result is partial; it is **not** an authoritative campaign audience or an approval to send. The same verified CRM eligibility predicate drives the marketing dashboard's preview count. Counts are deduplicated by normalized recipient email within the inspected sample (not a full or suppression-approved campaign audience). It excludes unverified email ownership, missing confirmation timestamps, pending consent, address mismatches, missing unsubscribe token material, and unsubscribed contacts. SMS preview deliberately reports zero eligible. No campaign sender, release activation, or Twilio dispatch is implemented by this preview.

Before any email marketing release: enforce eligibility and rate limits atomically **at send time**, use verified explicit scope per channel, include an actionable one-click unsubscribe in every campaign, review GDPR/legal retention, implement bounce and complaint suppression, and test sender/consent revocation under concurrency. Never use these preview totals as a queued send list.
