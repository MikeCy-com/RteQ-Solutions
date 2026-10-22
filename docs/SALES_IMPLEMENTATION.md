# Sales implementation status

This document tracks the Sales increment against the user-provided Sales & Commerce specification. It reuses the existing RTEQ OS customer, product, pricing, order, payment, invoice, and licensing systems.

## Existing systems and boundaries

- FastAPI services under `/api/v1`, React/TypeScript workspace, and MongoDB storage.
- `customers`, `organizations`, CRM search, and Customer 360 are the customer/company authority.
- `products` and `brands` are the catalog authority; Shop presentation is managed in the CMS presentation area.
- `shop_pricing.py` resolves central retail/dealer/customer price rules. Current online checkout still prices from the published product snapshot.
- `checkout_orders` is the current online order store; `invoices`, `payments`, `payment_allocations`, and `credit_notes` remain in Finance.
- Licenses remain in the existing update-license, entitlement, and subscription collections.
- Existing roles are extended with `sales_manager` and `sales_rep`; Super Admin controls role assignment. Sales representatives are scoped to opportunities assigned to them. Organization-wide actual collection summaries require `sales.reports.view` and are not granted to sales representatives by default.

## Implemented in this increment

- Dedicated Sales workspace and navigation entry for direct-sales opportunities.
- Opportunity create, edit, search, stage filtering, owner assignment, pipeline totals, and notes.
- Lead source, company/contact, linked customer, product interest, value, probability, expected close, next action, competitors, and loss reason fields.
- Additive `sales_opportunities` and `sales_activities` collections with indexes; existing customer/product records are referenced by ID.
- Revision checks on edits, server-side authorization and owner scoping, audit events for changes, and activity records for notes.
- Super Admin role assignment for Sales Manager/Representative. Role updates revoke the target user's current sessions.
- Internal sales quote drafts with published catalogue products, customer-specific central pricing, optional variants, contact and commercial terms, validity date, and immutable decision/version snapshots.
- Negotiated unit prices are held for separate-manager approval; the person who last changed a quote cannot approve that version. Approved/rejected quote versions are immutable, and a subsequent draft can be created as a new family version.
- Quote access follows the opportunity/customer relationship and Sales representative ownership. Quote changes use revision checks and produce audit events.
- Sales quotes are surfaced in the workspace with draft, approval, rejection and version history actions.
- Sales follow-up tasks support manager assignment and representative ownership, optional opportunity links, due dates, priorities, overdue filtering, completion/reopening, revision checks and audit events. Task visibility is scoped to the representative and currently assigned opportunities.
- Sales managers can configure the ordered pipeline, maintain English/Greek stage labels and add open stages. Won and Lost remain reserved outcomes; a stage with active opportunities cannot be removed. Changes use optimistic revisions and audit history.
- Pipeline dashboard reports each stage's estimated values separately by currency and keeps an explicit weighted open-opportunity estimate, calculated by probability. Won and lost outcomes remain reported by currency but are excluded from the open forecast; these estimates are not actual revenue.
- Dashboard win rate is the count of currently won opportunities divided by currently won plus lost opportunities. It is an all-time status ratio, not revenue, a payment metric or a date-filtered result.
- Sales Managers and administrators see all-time verified online-shop order collections by currency, with verified order count, gross merchandise, provider-confirmed refunds and net collected. Net collected includes tax and shipping; POS and salesperson attribution are explicitly excluded until those source links exist.
- Sales Managers and administrators can set revised monthly team targets per currency. Target attainment compares each target with provider-verified online-shop orders for the payment verification month; current refunds reduce the original payment month. Amounts include tax and shipping, and exclude POS and salesperson attribution.
- Public product cards and detail pages now provide copy-link, email, WhatsApp, Facebook, LinkedIn and native Web Share actions. Generated links carry channel-specific UTM campaign tags. These tags support compatible analytics, but this change does not add internal click/session/order attribution or direct social publishing APIs.

## Provider validation

| Provider | Public capability documentation | RTEQ account validation |
|---|---|---|
| Stripe | Payment Links are shareable hosted pages, can be deactivated, and expose Checkout Session events; refunds support partial amounts; webhook signatures are documented. See [Payment Links](https://docs.stripe.com/api/payment-link), [refunds](https://docs.stripe.com/api/refunds/create), and [webhook signatures](https://docs.stripe.com/webhooks/signature). | Repository documentation says a Cyprus test sandbox exists. Local credentials are not present, so account-specific Payment Links/refund/webhook behavior remains unverified. Stripe Tax is still gated pending verified business address/configuration.
| Revolut Business | Merchant Hosted Checkout creates hosted payment URLs and tracks via webhook or polling; Merchant API refunds support full/partial refunds for completed orders, except Pay by Bank. See [Hosted Checkout API](https://developer.revolut.com/docs/guides/merchant/accept-payments/online-payments/hosted-checkout-page/api), [refunds](https://developer.revolut.com/docs/guides/merchant/operations/refunds), and [webhook signing](https://developer.revolut.com/docs/guides/manage-accounts/webhooks/about-webhooks). | User confirmed RTEQ has only standard Revolut Business, without Merchant access. Do not implement or claim Merchant API support until the account is upgraded and credentials/capabilities are validated.
| Payable | No capability claimed. | Exact product/provider and intended use are pending user clarification.

## Remaining Sales work

- Quote sending, customer acceptance, e-signature, and idempotent quote-to-order conversion.
- Broader follow-up reporting and representative-level target attainment after sales attribution is linked to actual order records.
- Payment request/link records attached to quotes, orders, invoices, renewals, and deposits; provider integration and event/reconciliation workflows.
- Partner, reseller, affiliate and commission workflows; internal click/session/order attribution and direct social publishing; inventory/warehouse, fulfilment, return, and expanded sales reports.
- Provider sandbox verification, full role-scope tests, and end-to-end acceptance tests before declaring the module complete.

## Current safety limits

- This increment does not initiate payments, issue invoices, reserve inventory, or grant licenses.
- Quote tax is explicitly `pending_review`; only a subtotal is calculated. The quote workspace is internal-only, with send, accept, payment-request and order-conversion actions disabled pending verified tax and provider setup.
- Opportunity and weighted forecast values are estimates, not collected sales. The dashboard keeps each currency separate and does not add won or lost opportunity estimates to the open forecast.
- Verified online-shop collections are actual cash-collection records for managers only. Net collected includes tax and shipping less provider-confirmed refunds; it is not tax-exclusive net sales, POS collections, or representative-attributed revenue.
- Target progress is team-level and online-shop-only. Refunds known now adjust the original payment month because provider refund settlement dates are not tracked in this report. It is not a per-representative target or tax-exclusive sales measure.
- Opportunity create currently accepts only the configured Shop currency. Existing records with other three-letter currencies remain separated in summaries and are never combined. Tax treatment and provider configuration must be approved before sending payable quotes or live payment requests.
