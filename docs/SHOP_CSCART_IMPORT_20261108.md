# RTEQ Shop — CS-Cart import, updated prices, licence linking and product deletion

## CSV analysis (uploaded products_general_11062026.csv)
- Original CS-Cart export: **47 rows**, including 13 one-year update/software licence entries. All source rows are English only.
- V2200Plus appears under both Battery Testers and Jump Starters at the same price. These are **two categories for one product**, not two distinct items.
- The manager supplied **19 price-list lines**. Four physical products already exist in the source (Phoenix Max, Phoenix Remote, AutoTuner Master and AutoTuner Slave). Two corresponding legacy TOPDON update products are repriced.
- Combined draft catalogue: **67 records**, including **21** additions (missing priced physical products, six new 1-year software update products, and 1-year RTEQ support). Existing licence products are separate from physical tools.
- A second amount provided on a price-list line is treated as **an annual software-update price**, not a cost, automatic entitlement, service fee, or included vendor licence.
- All prices are EUR catalogue selling prices as supplied, **VAT inclusion has not been specified**.
- Do not migrate image paths as hosted images, claim physical inventory based on legacy Quantity, or create wallet tuning points from CS-Cart Pay by points.

## Files generated
- `rteq_product_catalogue_draft_20261108.csv` — normalized 67-row import file
- `rteq_price_reconciliation_20261108.csv` — additions and overrides
- `rteq_tool_update_links_20261108.csv` — update ↔ purchased-tool matching and unresolved cases

## Import workflow
1. Deploy the Shop backend/frontend to an authorized staging environment and sign in with staff rights to create/edit/publish catalogue, edit pricing and assign licenses.
2. In **Shop → Products → Import**, upload the normalized catalogue CSV; the CS-Cart semicolon export is also accepted but does **not** contain the separately supplied new price list. Use the enriched file for price updates.
3. Inspect the preview of creates/updates and validation errors. No records are changed during preview.
4. Confirm once. Imported products are created or updated as **drafts**, with saved brands, category hierarchy and source metadata. Existing products are updated only when the same SKU, slug and import source match to avoid overwriting unrelated items. A partial import displays per-row results, and retry must use a new preview.
5. The system creates manual-activation 365-day license definitions and eligible-product links for update products. Unmatched licence targets remain blocked from publication until linked.
6. Complete Greek descriptions and titles, verify VAT/tax classification, upload actual images (the original file has paths only), verify prices against current supplier terms, and record real stock through inventory workflows before publication.
7. Publish products individually after all review gates. **No automatic vendor licence activation or live checkout is implied.**

## Licence and support packages
- **Update licence**: type `update_license`, eligible purchased tool(s) and an `updates` license definition with duration 365 days; product can only publish when a tool eligibility definition exists.
- **Support licence**: type `support_license` with coverage **Tool**, **Customer**, or **Both** and a duration. Support entitlement definition must use the same scope. The supplied **€250/year** is the customer-support product; tool-only/both pricing was not supplied and must be set by administrators.
- **Update + support bundle**: create type `bundle`, add the update and support products, choose Tool/Customer/Both coverage. The backend validates matching support-component coverage. Bundles remain **enquiry-only** until grouped checkout, payment verification, stock reservation and vendor entitlement activation are ready.
- Assignments and renewals continue through the existing Customer 360 authorisations and the Shop licence definition workflow. A product offer is not proof that a vendor licence has been activated.

## Product fields imported
RTEQ now stores list/sale price, category hierarchy, saved brand, imported source ID, original image reference, old quantity as *unverified metadata*, search words and meta keywords, legacy tax label, shipping charge and free-shipping flag, popularity, source options/features, downloadable flags, pay-by-points flag, source date, and source provenance. Public image uploads and inventory remain separate controlled processes.

## Delete instead of archive
A dedicated **Delete** action is granted via `shop.products.delete`. The UI requires the exact SKU and a written reason, and the backend verifies revision, role and references. Permanent deletion is allowed only when no order, invoice, payment history reference, stock ledger, licence entitlement, linked bundle, quote or other operational dependency exists. Deletion is audited and its final historical revision retained. If dependencies exist, **Archive** is the correct safe option; historical accounting/customer records must not be destroyed.

## Release note
This change is not a data import into a live database. It is the import workflow and a prepared file to use after deployment, and requires live staging review prior to production release.
