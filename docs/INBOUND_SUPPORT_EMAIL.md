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

No automatic retention or deletion is configured for inbound messages because an approved retention period and deletion process have not been provided. Provider selection, mailbox/domain verification, production secret provisioning, attachment handling, outbound support replies, and the combined Customer 360 communication timeline remain release work.
