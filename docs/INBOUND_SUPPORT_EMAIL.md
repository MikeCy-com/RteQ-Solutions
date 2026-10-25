# Inbound support email

Inbound email intake is a customer-originated path into the existing Support queue. It is separate from the SMTP relay used for account verification, password resets, and transactional notices.

## Deployment contract

The receiving mailbox/provider integration is not selected yet. Until one is configured, the intake route returns `503` and the Support workspace shows that it is inactive. A provider adapter or mail gateway must deliver a normalized JSON request to:

```text
POST /webhooks/inbound-support
Content-Type: application/json
X-RTEQ-Email-Signature: sha256=<lowercase hex HMAC-SHA256>
```

Set `INBOUND_SUPPORT_WEBHOOK_SECRET` to a deployment secret with at least 32 characters. The signature is HMAC-SHA256 over the exact UTF-8 request body. Use TLS and configure the ingress proxy to enforce the same 256 KiB request-body limit. Do not put the secret in source control or in browser settings.

Example payload:

```json
{
  "provider_message_id": "<unique-provider-message-id@example.test>",
  "sender_email": "workshop@example.test",
  "sender_name": "Workshop",
  "subject": "Diagnostic support request",
  "text_body": "The scanner shows code P0300.",
  "received_at": "2026-10-25T10:30:00Z"
}
```

`provider_message_id` must be stable across provider retries. The endpoint stores plain text only, rejects attachments and other unrecognized fields, limits the message to 20,000 characters, and safely deduplicates provider retries. The provider adapter should extract plain text and omit attachment bytes; attachment scanning and retention are separate requirements.

## Staff workflow and boundaries

Only staff with `support.assign` can read the inbox. Exact email matches against scoped customer and contact records are suggestions only. Staff must select the customer and then create a ticket or link the message to an existing open ticket. Unwanted or unmatchable messages can be rejected with an audited reason. Creating a new technical ticket still passes the normal support entitlement checks. A sender address is not proof of account ownership. No ticket or reply is sent to a customer by this workflow; the message becomes visible in the existing ticket record after staff review.

No automatic retention or deletion is configured for inbound messages because an approved retention period and deletion process have not been provided. Provider selection, mailbox/domain verification, production secret provisioning, attachment handling and outbound support replies remain release work.

## Unified communication timeline (COM-003)

Customer 360 → Communications now opens a newest-first timeline. Messages → Communication timeline exposes the same history to staff, customers and dealers, with an account selector populated only from their current `message.read` scope. The existing portal conversation/reply views remain available.

`GET /api/v1/customers/{customer_id}/360/communications` returns `items` and `next_cursor`; `limit` defaults to 50 and is bounded to 1–100. Pass `cursor` to fetch older messages. Each source is limited before the global merge, with timestamp/id tie breaking. A newly arriving message does not shift older pages; refresh to see new arrivals or newly reviewed older emails. The cursor is a navigation position, not an authorization credential, and every request rechecks permissions.

The timeline combines non-internal portal conversation messages, customer-visible support replies and reviewed inbound emails linked to readable support tickets. Emails are ordered by received time, rather than review time. Their imported ticket-message copy is suppressed. Pending, processing, rejected, orphaned and customer-mismatched email records are excluded. Support messages and emails additionally require `support.read`, including contact-level restrictions, dealer grants and technician assignment limits. Parent records must belong to the selected customer. Internal notes, review tokens, provider IDs, payload hashes and request hashes are never included in the response.

Opening a timeline item leads to the existing conversation or support request, where existing reply permissions apply. The timeline does not send email, verify sender identity, mark support messages read or change mailbox-retention policy. The Customer 360 overview communication count continues to count portal conversation threads; it is not a count of timeline interactions.

Regression coverage is in `backend/tests/test_customer360_communications.py`, `backend/tests/test_inbound_support.py`, `frontend/src/components/customer360/CommunicationsPanel.test.js` and `frontend/src/pages/Messages.test.js`. Database timeline tests start a disposable localhost-only MongoDB when `RTEQ_TEST_MONGOD` points to a `mongod` executable; they do not use the deployed application database.

Validated locally on 2026-10-25: all 13 timeline tests passed against disposable MongoDB 7.0.15, including real aggregation queries, equal-time cursor paging, new arrivals, parent/customer mismatches, restricted contacts, disabled portal access, dealer grants, technician/custom-role assignment scope and HTTP query validation. Another 25 related backend regressions passed. The complete frontend suite passed (64 suites, 165 tests), and the production frontend build compiled successfully. Startup adds a non-unique customer-history index for ticket messages. These checks do not validate a receiving mailbox provider, production SMTP credentials or a full production release.
