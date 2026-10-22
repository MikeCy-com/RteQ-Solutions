# Sales implementation status

This document tracks the Sales increment against the user-provided Sales & Commerce specification. It reuses the existing RTEQ OS customer, product, pricing, order, payment, invoice, and licensing systems.

## Existing systems and boundaries

- FastAPI services under `/api/v1`, React/TypeScript workspace, and MongoDB storage.
- `customers`, `organizations`, CRM search, and Customer 360 are the customer/company authority.
- `products` and `brands` are the catalog authority; Shop presentation is managed in the CMS presentation area.
- `shop_pricing.py` resolves central retail/dealer/customer price rules. Current online checkout still prices from the published product snapshot.
- `checkout_orders` is the current online order store; `invoices`, `payments`, `payment_allocations`, and `credit_notes` remain in Finance.
- Licenses remain in the existing update-license, entitlement, and subscription collections.
- Existing roles are extended with `sales_manager` and `sales_rep`; Super Admin controls role assignment. Sales representatives are scoped to opportunities assigned to them and can view only their own target progress. Organization-wide actual collection summaries require `sales.reports.view` and are not granted to sales representatives by default.

## Implemented in this increment

- The dedicated Shop catalog management workspace supports filtering the shared product catalog by status/type, brand, category and sales channel. Pricing-authorized users can filter currency and price range; inventory-authorized users can filter by current tracked-stock status. Price and inventory filters are separately permission-checked on the API.
- Product bundles reuse the catalog and can contain published non-bundle products or selected active variants with quantities. The product page displays the saved component snapshot and links to each included item; dynamic collections and CSV import/export recognize the bundle type. Publishing is rejected when components are missing or invalid. Bundles stay enquiry-only pending grouped pricing, stock reservation and fulfilment.
- Dedicated Sales workspace and navigation entry for direct-sales opportunities.
- Sales Managers can review public website contact enquiries in the Sales workspace and convert an enquiry into one website-sourced opportunity with the original message in its activity history. The manager assigns its owner and can edit the lead title, organization, priority and next step; conversion keeps the contact details, begins with a zero estimate, marks the enquiry read and is idempotent. It does not create a customer, quote, order or payment.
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
- Sales Managers, administrators and users granted Sales report access can review an aggregated follow-up report by salesperson. It separates current open/overdue/next-seven-day workload from tasks created and currently completed in the selected UTC month; reopened tasks are not reported as completed. The API returns aggregate counts and owner labels, not task descriptions or customer details.
- Sales managers can configure the ordered pipeline, maintain English/Greek stage labels and add open stages. Won and Lost remain reserved outcomes; a stage with active opportunities cannot be removed. Changes use optimistic revisions and audit history.
- Pipeline dashboard reports each stage's estimated values separately by currency and keeps an explicit weighted open-opportunity estimate, calculated by probability. Won and lost outcomes remain reported by currency but are excluded from the open forecast; these estimates are not actual revenue.
- Dashboard win rate is the count of currently won opportunities divided by currently won plus lost opportunities. It is an all-time status ratio, not revenue, a payment metric or a date-filtered result.
- Sales Managers and administrators see all-time verified online-shop order collections by currency, with verified order count, gross merchandise, provider-confirmed refunds, net collected, units and average gross merchandise per verified order. The monthly target view reports the same metrics for the selected team or salesperson scope and counts unique new/returning customers in that scope based on prior provider-verified Shop payment history. The audited CSV includes those aggregate customer counts in a separate all-currency summary row. Average gross merchandise is the immutable order subtotal before tax, shipping and refunds; units sum line quantities and are not adjusted for product returns. Net collected includes tax and shipping. POS and direct/partner orders are explicitly excluded until those source links exist.
- Sales Managers can explicitly attribute a provider-verified paid Shop order to a Won opportunity for the same customer. The opportunity owner is snapshotted as the credited salesperson; one order has at most one active attribution. Managers can reassign or remove attribution with optimistic revision checks and audit history.
- Sales Managers can set revised monthly team or individual salesperson targets per currency. Team attainment uses all provider-verified online-Shop orders. Individual attainment uses only orders explicitly attributed to a Won opportunity owned by that salesperson. Both use payment verification month, include tax and shipping, and subtract current provider-confirmed refunds from the original payment month. Sales representatives can view only their own individual progress; POS sales are not connected. The current team or salesperson month can be exported as an audited CSV with currency-separated order counts, gross merchandise, refunds, net collected and target attainment; the export reuses the report's owner authorization.
- The target uniqueness index is migrated from month/currency to month/owner/currency so team and per-salesperson targets can coexist without duplicating a target for the same owner and period.
- The monthly target panel includes paginated attributed Shop order history with verified date, payment status, gross merchandise, current provider-confirmed refunds and net collected. Reps see only their own credited orders; managers can filter by owner or review the team. It omits customer data and includes only provider-verified paid orders attributed to an active Won opportunity.
- Public product cards and detail pages provide copy-link, email, WhatsApp, Facebook, LinkedIn and native Web Share actions. Generated links carry channel-specific UTM campaign tags. First-party measurement requires explicit opt-in to version 2 of the notice; older page-only consent does not authorize expanded events. The tab-scoped session tracks allowlisted campaign tags, public page views, product share clicks, add-to-cart actions and checkout starts. A separate attribution link connects an active consented session to the checkout order and expires at the session's 30-day deadline; order and session documents remain free of each other's identifiers. Withdrawal deletes the link. Social Commerce reports campaign/source totals, share clicks, cart actions and checkout starts, and joins active sessions to provider-verified paid/refunded orders for eligible order counts and net collected amounts including tax/shipping. Campaign session records do not store customer/order IDs or order amounts; withdrawals delete the session and remove its link from associated orders. Records expire after 30 days. Direct social publishing APIs remain unimplemented.
- Salesperson target progress counts provider-verified paid Shop orders assigned to Won opportunities, net of current provider-confirmed refunds; refunds adjust the original payment month. POS sales remain excluded until POS finalization and attribution are implemented.

## Provider validation

| Provider | Public capability documentation | RTEQ account validation |
|---|---|---|
| Stripe | Payment Links are shareable hosted pages, can be deactivated, and expose Checkout Session events; refunds support partial amounts; webhook signatures are documented. See [Payment Links](https://docs.stripe.com/api/payment-link), [refunds](https://docs.stripe.com/api/refunds/create), and [webhook signatures](https://docs.stripe.com/webhooks/signature). | Repository documentation says a Cyprus test sandbox exists. Local credentials are not present, so account-specific Payment Links/refund/webhook behavior remains unverified. Stripe Tax is still gated pending verified business address/configuration.
| Revolut Business | Merchant Hosted Checkout creates hosted payment URLs and tracks via webhook or polling; Merchant API refunds support full/partial refunds for completed orders, except Pay by Bank. See [Hosted Checkout API](https://developer.revolut.com/docs/guides/merchant/accept-payments/online-payments/hosted-checkout-page/api), [refunds](https://developer.revolut.com/docs/guides/merchant/operations/refunds), and [webhook signing](https://developer.revolut.com/docs/guides/manage-accounts/webhooks/about-webhooks). | User confirmed RTEQ has only standard Revolut Business, without Merchant access. Do not implement or claim Merchant API support until the account is upgraded and credentials/capabilities are validated.
| Payable | No capability claimed. | Exact product/provider and intended use are pending user clarification.

## Remaining Sales work

- Quote sending, customer acceptance, e-signature, and idempotent quote-to-order conversion.
- POS-to-Sales order attribution (POS sale finalization is not implemented yet).
- Payment request/link records attached to quotes, orders, invoices, renewals, and deposits; provider integration and event/reconciliation workflows.
- Partner, reseller, affiliate and commission workflows; direct social publishing; inventory/warehouse, fulfilment, return, and expanded sales reports.
- Provider sandbox verification, full role-scope tests, and end-to-end acceptance tests before declaring the module complete.

## Current safety limits

- This increment does not initiate payments, issue invoices, reserve inventory, or grant licenses.
- Quote tax is explicitly `pending_review`; only a subtotal is calculated. The quote workspace is internal-only, with send, accept, payment-request and order-conversion actions disabled pending verified tax and provider setup.
- Opportunity and weighted forecast values are estimates, not collected sales. The dashboard keeps each currency separate and does not add won or lost opportunity estimates to the open forecast.
- Verified online-shop collections are actual cash-collection records for managers only. Net collected includes tax and shipping less provider-confirmed refunds; it is not tax-exclusive net sales, POS collections, or representative-attributed revenue.
- Salesperson target progress is online-Shop-only and counts manager-attributed orders on Won opportunities. Team targets retain all verified online-Shop orders. Current refunds adjust the original payment month because refund settlement dates are not tracked in this report. Amounts include tax and shipping and are not tax-exclusive revenue or commission calculations.
- Attributed order history is a payment-month view of current active credits, not a refund-settlement timeline, tax-exclusive revenue report or commission calculation. It exposes order/payment figures without customer details.
- Campaign reporting uses only the separately opted-in version 2 session scope and expires after 30 days. It includes first-party share clicks, cart actions and aggregate verified paid order/refund totals, and withdrawal deletes the session and unlinks the order relation. It is not a consent record for marketing email.
- Opportunity create currently accepts only the configured Shop currency. Existing records with other three-letter currencies remain separated in summaries and are never combined. Tax treatment and provider configuration must be approved before sending payable quotes or live payment requests.
