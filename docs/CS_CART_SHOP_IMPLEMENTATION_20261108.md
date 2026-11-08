# Shop consolidation and CS-Cart reference — implementation increment

Date: 2026-11-08
Status: code in review branch; do not assume live deployment or production acceptance.

## Product catalogue

The RTEQ Shop remains authoritative for product records. The existing Shop workspace already provides products, categories, collections, brands, variations, SKU/barcodes, bilingual product descriptions, inventory controls, catalogue CSV import/export, bulk publish/unpublish/archive, pricing rules, and promotion administration. This increment does not create a second product database or CMS commerce writer.

- Public `/products` and `/el/products` listings redirect to the corresponding `/shop` route (query parameters retained).
- Old Products top-level navigation is hidden; legacy footer product links target Shop.
- Individual product URLs `/products/:slug` remain intact for SEO/deep links.
- Public comparison limits selection to exactly two products at once, with a comparison table.
- Signed-in personal and business customers can save published Shop products to an account-owned favourites list and review it in their portal. Favourites do not reveal internal cost, drafts, or other customers' selections.

## Customer account types

- Self-registration chooses Individual or Business in Greek or English.
- Individual registration is intended for product buyers and uses a Shop-focused portal.
- Business registration captures company name, VAT country and number. The server performs an official VIES request, stores the result as controlled evidence, and starts at `business_approval_state=pending`, regardless of the response.
- The public VIES preview is rate-limited and never creates staff-controlled approval.
- Staff can convert an individual to business, approve, reject, or convert back through Customer 360 with a required audit reason. Approval rechecks live VIES validity and requires a verified linked email.
- Unapproved business accounts cannot enter the business-management panel. The approved panel exposes scoped company details and links to existing orders/invoices/files/tools; this does not automatically grant dealer, reseller, partner, staff, or tax privileges.

## Preserved existing business workflows

Product options/variations, bulk product actions, price-target rules, quantity tiers, coupons, Shop orders, paid-status reporting, shipment tracking, return requests, and invoice/payment-link foundations already exist. They were not reimplemented in parallel.

## Still blocked or outstanding

- Full VAT/tax-approved billing and statutory invoice/credit-note issuance, actual payment processor onboarding and settlement reconciliation.
- Finalized online checkout, POS finalization/receipts and automated reserved/sold inventory movements.
- Automated refund initiation and financial ledger posting, purchase-order procurement and verified vendor licence activation.
- Enterprise-grade customer-group merchandising and end-to-end translated/filterable catalogue QA.
- Verified migration for legacy customer accounts that predate explicit individual/business registration.
- Full integration, security, accessibility, device, localized content and release-gate acceptance testing.

A verified signed tax decision, payment gateway credentials/provider checks, transaction-capable database and operational approvals are required before enabling financial posting. Do not set a live-operations flag merely because the UI is available.

## Acceptance tests to run before merging/deploying

1. EN and EL old product listing paths redirect to the matching localized Shop and preserve query strings; product detail and comparison URLs still work.
2. Personal registration creates only an individual customer record; no business panel is accessible.
3. Business registration requires company and VAT fields, persists the server VIES outcome, and remains pending until manual approval.
4. Unverified/invalid/unavailable VIES evidence cannot cause business approval. Live VIES verification and email verification are mandatory for approval.
5. Unauthorized staff/customer users cannot approve or change other customers' account type; all accepted changes create audit entries.
6. Favourites are isolated per signed-in account and only reference currently published website products.
7. Non-finalized Shop, POS and financial workflows remain gated. No test creates live charges, statutory receipts or entitlements.
8. Full frontend/backend CI and manual two-language browser journeys pass.
