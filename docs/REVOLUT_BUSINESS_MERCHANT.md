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
- **Shop checkout** supports digital and physical products; physical orders collect a customer-supplied delivery address in RTEQ and keep shipping review required until warehouse validation. Merchant-hosted checkout does not verify the shipping address. The shipping destination must be enabled in Shop settings; shipping/tax pricing must be approved.
- Revolut Merchant API does not calculate RTEQ VAT automatically. Choose **Externally calculated VAT** and explicitly confirm responsible tax calculations before enabling. Treat prices as tax-inclusive only after a verified accounting/tax integration and the launch approval gates are met. For unattended live checkout, verify country-specific VAT requirements separately.
- **Invoice payment links** support Stripe or Revolut on legally issued invoices with exact outstanding-balance checks, MFA, issuer permissions, provider verification, and Finance allocation. The current globally selected provider controls new links; old links retain their original provider.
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

## Refunds and accounting
- Provider-generated refund orders are asynchronous: no customer balance or invoice status is changed merely by a refund request. Revolut sends a refund-order `ORDER_COMPLETED` webhook, then RTEQ retrieves the refund and original order via Merchant API. A verified shop refund updates the original checkout order's refunded amount idempotently.
- For invoice payment refunds, the legally issued invoice and existing allocations are **not** silently changed. A finance exception is created to require credit-note and accounting reconciliation. Staff can inspect the provider-specific events in Accounting.
- RTEQ refund creation is not automatically activated; it requires a separately approved two-person flow, testing and reconciliation. Refunds initiated in the Revolut dashboard can be observed through signed webhooks.
- Revolut Merchant dispute management requires additional production credentials, API validation and finance workflow acceptance; do not infer a dispute from payment failure events.

## Hosted checkout supported currencies
The merchant's default allowlist is EUR. Modify `REVOLUT_ALLOWED_CURRENCIES` in private Docker environment only after merchant account and multi-country VAT/pricing configuration are verified. Do not accept currencies that the Merchant account does not support.

## Controlled live activation of expanded payment paths
For this expanded parity release, `REVOLUT_PARITY_LIVE_APPROVED=0` is the safe default. Sandbox checkout and test payment links are supported once test credentials are configured. Production Revolut **physical checkout, invoice payment links and refund initiation** fail closed until `REVOLUT_PARITY_LIVE_APPROVED=1` is deliberately set after completed merchant sandbox, accounting, tax, fulfilment and signature acceptance. This setting is not a substitute for the built-in finance launch approvals.
In-person POS hardware and wallet-funding settlement are separate workflows: neither is made equivalent to a hosted card checkout by selecting a Merchant API provider.

## Revolut Terminal / POS integration: controlled staging

RTEQ POS remains a **separate downloadable Windows application**, connected to RTEQ OS. The supported third-party Revolut payment device is **Revolut Terminal in Pay at Counter mode**, using Merchant API **2026-08-17** over HTTPS. **Revolut Reader** is not directly supported by the same external Merchant Terminal API; it is intended for Revolut's own POS app.

**What is implemented as a safe staging workflow:**
- In POS → Register settings, the manager can select an RTEQ register, provide the Merchant location ID, discover Revolut Terminals, pair exactly one approved terminal and check online/offline status.
- Discovery and pairing require POS management permission, MFA, an open-shift check, optimistic revision and audit history. Binding is forbidden while the register's cashier shift is open. The real terminal is identified by the merchant's UUID, never by a user-provided URL.
- The backend provides Merchant API adapter methods for creating a locked, tax-approved POS order, pushing a fixed-amount payment intent, checking terminal intent status and **independently retrieving the payment to confirm capture and the exact amount/currency**. A completed *intent* alone never issues a paid receipt.
- A separate card-provider label appears in POS terminal reports; it is **not** automatically counted as a collected payment.
- **No live POS card charge or paid receipt is permitted in this staging release.** The POS checkout and fiscal receipt workflow is intentionally blocked by `checkout_implementation`, `pos_cyprus_vat`, `pos_receipt_archive`, `pos_accounting`, hardware and inventory/stock gates. Do not bypass those checks by calling the adapter directly.
- Before release, complete the transactional POS sale/tender/stock/immutable receipt workflow, safe retry/duplicate suppression, negative transaction and reversal handling, credit notes, Cyprus VAT and merchant end-to-end sandbox acceptance. Card confirmation and a legally issued customer receipt are different records.

### Payment attribution in Shop, invoices and reports

Provider and card payment method are **different fields**. `provider="revolut"` means processed through Revolut Business; the **payment method** (card, Revolut Pay, bank transfer) must not be assumed from provider alone. Only display "Paid via Revolut Business" after the original provider has confirmed payment, with amount/currency and provider reference. For partial invoices, use "Received via Revolut Business" and the verified partial amount. The original legal invoice is not silently edited after issuance; add a derived verified-payment history to the screen and Finance CSV.

Finance and Shop reports now show provider-attributed online orders and confirmed invoice payment links separately, each by currency. POS collection figures remain unavailable until sale finalisation, receipt and reconciliation are implemented. Never add invoice receipt collections to Shop collections and claim they are the same transaction.

**Hostinger setup:** `REVOLUT_SECRET_KEY`, `REVOLUT_WEBHOOK_SECRET`, `REVOLUT_MODE`, `REVOLUT_ALLOWED_CURRENCIES` and the live rollout gate are server-side secrets or controls. The Merchant location UUID and Terminal UUID are configured by authorized POS managers through RTEQ OS after sandbox testing. Never put secret API keys in POS desktop source, frontend, exported reports, screenshots or chats. New environment variables need Hostinger Docker Manager API-container recreation, while preserving MongoDB data and source volumes.

**Not yet supported:** live in-person payments, printed statutory POS receipts, automatic refunds/chargebacks across POS, wallet top-up via physical reader, and live-verified merchant payouts/settlements. These are subject to separate acceptance and should not be represented as operational in RTEQ.
