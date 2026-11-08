# RTEQ OS – Revolut Business Merchant integration

## Current scope
The **Settings → Payment Providers** workspace at `/workspace/payments` can select **Stripe** or **Revolut Business** for new customer checkout. Old transactions retain their recorded provider. The Revolut adapter uses Merchant API **2026-08-17** and supports Revolut-hosted checkout, signed webhooks, payment-state reconciliation, and a retriable event queue. It **does not** ask customers to enter card details into RTEQ.

Revolut Business account access alone does not provide card acquiring; you need an **approved Merchant account** and Merchant API credentials. Generate sandbox and live keys only inside the Revolut Business dashboard.

## Secure configuration
Configure credentials on the VPS in Hostinger Docker Manager's **private environment variables**, never in the CMS, browser, commit, screenshot, or support message.

```dotenv
REVOLUT_MODE=sandbox
REVOLUT_SECRET_KEY=<private Merchant API secret key>
REVOLUT_WEBHOOK_SECRET=<private webhook signing secret>
```

For production switch to `REVOLUT_MODE=live` and use matching production keys. The API container must be recreated when you edit Compose environment. `docker restart` alone cannot inject changed variables into an existing container. Do not recreate the MongoDB service or remove `rteq_mongo_data`, `rteq_source_data`, or `rteq_source_keys`.

Register HTTPS webhook `https://rteqsolutions.com/api/revolut/webhook` in Revolut's Merchant dashboard; subscribe to `ORDER_COMPLETED`, `ORDER_CANCELLED`, `ORDER_FAILED`, `ORDER_AUTHORISED` and `ORDER_PAYMENT_DECLINED` where available. Use the signing secret returned for that webhook.

## Safety limits and provider choice
- Only **EUR digital/non-shippable online checkout** is currently enabled through Revolut. Physical product shipping collection and courier address verification need a separately certified checkout flow. **Physical orders remain on Stripe.**
- Revolut Merchant API does not calculate RTEQ VAT automatically. Choose **Externally calculated VAT** and explicitly confirm responsible tax calculations before enabling. Treat prices as tax-inclusive only after a verified accounting/tax integration and the launch approval gates are met. For unattended live checkout, verify country-specific VAT requirements separately.
- Existing **invoice payment links** remain Stripe-only until their dedicated provider-neutral verification/accounting pathway is built.
- Provider keys are never sent to browsers. The hosted checkout URL is validated against Revolut-controlled hosts.
- Do not mark a transaction paid on browser redirect or webhook payload alone. Signed webhook events are queued and processing retrieves the authoritative Revolut order; `completed` with exact approved amount, currency, mode and linked customer/order is required. `authorised` is not enough for automatic capture.
- `REVOLUT_WEBHOOK_SECRET` is mandatory for enablement. The signing check uses HMAC-SHA256 with 5-minute replay tolerance and supports overlapping rotated signatures.
- Stripe and Revolut event retries use the same admin permission and queue. Payment provider switching never mutates old payment rows.

## Go-live checklist
1. Obtain approved Revolut Merchant account, sandbox credentials and separately a sandbox webhook.
2. Reimport/update `docker-compose.hostinger.yml` in Hostinger Docker Manager, preserving secrets and persistent volumes. Restart/recreate **API only** to apply environment variables; rebuild frontend as needed.
3. Verify `GET /api/health`, HTTPS login, and `/workspace/payments` lists Stripe and Revolut Business. Keep checkout **disabled** until tested.
4. Run real **sandbox** test transactions for success, decline, cancellation, webhook signature rejection, duplicate/out-of-order webhook delivery, network timeout, restart, and provider switch. Ensure no inventory fulfilment or financial posting on failure.
5. Have the responsible accountant approve the VAT/tax handling; provide mandatory launch approvals before using live keys.
6. Test checkout on desktop and mobile, compare Revolut settlement reports with RTEQ orders, and keep off-server MongoDB backups.

Official docs: https://developer.revolut.com/docs/api/merchant ; https://developer.revolut.com/docs/guides/merchant/accept-payments/online-payments/hosted-checkout-page/api ; https://developer.revolut.com/docs/guides/merchant/monitor-and-observe/webhooks/verify-the-payload-signature

**Do not paste production API keys in ChatGPT.**
