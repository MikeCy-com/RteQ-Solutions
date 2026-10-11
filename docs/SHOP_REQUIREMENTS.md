# RTEQ OS — Complete Shop Module Implementation Brief

Source: complete user-provided brief, received 2026-10-11. Preserved below as the authoritative Shop scope. Confirmed overrides: guest checkout remains disabled; financial posting and real provider operations remain gated pending approvals/configuration. User approved finishing the Customer 360 mapping fix first, then implementing Shop in the stated controlled phase order.

## 1. Objective
Build a complete, professional, production-ready Shop Management module inside RTEQ OS for RTEQ Automotive Solutions.
The shop must support automotive diagnostic tools, hardware, software products, digital products, update licenses, support licenses, subscriptions, accessories and other configurable products or services.
Before making changes, inspect the current application, database, CMS, customer profiles, dealer system, license management, invoicing, payments, roles and permissions. Identify what already exists, what is duplicated, and what is missing. Reuse existing components, tables, APIs and relationships where appropriate. Do not create parallel systems or replace working functionality unnecessarily.
Implement the module in controlled stages, test it and provide a final report of what was changed.

## 2. Correct the CMS and navigation structure
### CMS
The existing CMS Products area must become a shop presentation and styling configuration area, not the main place for creating and managing products.
CMS responsibilities:
- Shop homepage layout and content.
- Product listing page layouts.
- Product page templates and presentation.
- Banners, hero sections and promotional content.
- Featured products and manually selected product collections.
- Product category display and navigation presentation.
- Images, content blocks, descriptions displayed on landing pages, and visual merchandising.
- SEO page content, metadata, canonical URLs and social sharing metadata.
- Shop theme, colors, spacing and responsive layout.
- Landing pages and campaign pages.
- Preview, draft, publish and rollback workflows where supported.

CMS must reference actual products from the Shop module using product IDs. It must not create duplicate products or independent copies of prices, SKUs, inventory, license rules or product availability.
If the existing CMS Products screen currently creates products, refactor it into a presentation-focused interface. Migrate or preserve existing product data safely. Do not delete existing products or break live pages.

### New main navigation item: Shop
Add one dedicated Shop item to the RTEQ OS main navigation, with a shop-management dashboard and appropriate submenus.
Recommended navigation:
- Shop Dashboard
- Products
- Categories & Collections
- Brands
- Licenses & Subscriptions
- Pricing & Dealer Pricing
- Inventory
- Orders
- Customers & Sales
- Discounts & Promotions
- Shipping & Fulfilment
- Returns & Refunds
- Payments
- Shop Settings
- Reports & Analytics

Use a single authoritative menu entry for each function. Avoid duplicate Products, Licenses, Orders or Inventory sections in unrelated menus. Existing customer and finance pages can display related information and link to the corresponding shop record, but must not create separate editable copies.
If a feature is already handled by a dedicated existing module, integrate with it rather than building a duplicate. For example, invoice records must remain in the existing accounting system.

## 3. Shop dashboard
Create a professional management dashboard with date filters and permission-aware KPIs.
Display relevant metrics:
- Total sales and net sales.
- Orders received today and during the selected period.
- Orders awaiting payment.
- Paid, processing, shipped, completed and cancelled orders.
- Products published, draft and archived.
- Low-stock and out-of-stock products.
- Best-selling products.
- Sales by product category and brand.
- Sales by direct customer versus dealer/reseller.
- Sales by product, license and subscription.
- Refunds and returns.
- Discounts applied.
- Failed or pending payments.
- Outstanding shop invoices.
- License activations, renewals and upcoming expirations, where applicable.

Provide useful links from every KPI to its filtered underlying records.
All totals must come from real, authorized database records. Do not use mock figures or hardcoded statistics. Define how gross sales, discounts, taxes, refunds and net sales are calculated, and keep those definitions consistent with Finance.

## 4. Product management
Create a complete product list with search, filters, sorting, pagination, bulk actions and product creation.
### Product types
Support configurable product types:
- Physical hardware.
- Software or digital product.
- Update license.
- Technical support license.
- Subscription or recurring entitlement.
- Accessory or spare part.
- Service or other configurable product.

A product may have associated license entitlements, but selling a product must not automatically grant unrelated permissions or support coverage.
### Product fields
Each product should support the relevant fields for its type:
- Internal product ID.
- Product name.
- SKU.
- Barcode, if applicable.
- Brand and manufacturer.
- Product type.
- Category and subcategory.
- Short and full description.
- Product images and gallery.
- Technical specifications.
- Included accessories and package contents.
- Cost price and sale price.
- Currency.
- Tax category and applicable tax configuration.
- Direct-customer price.
- Dealer/reseller price rules.
- Promotional price and promotion dates.
- Stock tracking enabled/disabled.
- Stock quantity and low-stock threshold for physical goods.
- Weight and dimensions where shipping applies.
- Digital delivery or fulfilment configuration.
- Warranty terms.
- Product status: draft, published, archived or discontinued.
- Visibility and channel availability.
- Featured status.
- Related and compatible products.
- Cross-sells and upsells.
- SEO title, description, slug and canonical URL.
- Creation date, last modified date and responsible user.

Support product variants where necessary, such as model, package, bundle or regional variation. Each variant must have its own SKU and appropriate price, stock and availability settings.
Not every field must appear for every product type. Use conditional forms so a license does not show irrelevant shipping fields and a physical device does not require digital activation settings.
### Product creation and editing
Authorized staff must be able to:
- Create, edit, duplicate and archive products.
- Save drafts without publishing them.
- Preview a product before publication.
- Publish or unpublish a product.
- Manage product images and specifications.
- Configure prices, taxes, stock and availability.
- Associate the product with one or more license definitions.
- Configure compatible accessories and bundles.
- Import and export products with validation.
- View product history and audit events.

Use clear validation messages and prevent duplicate SKUs where uniqueness is required.
Archiving a product must not delete its historical order lines, invoices, payments, license assignments or sales reports.

## 5. Categories, collections and brands
Provide separate management for product taxonomy and merchandising.
### Categories
Allow authorized users to create nested categories, define names, descriptions, images, display order and SEO slugs, and assign products to categories.
### Collections
Support dynamic collections based on rules and manually curated collections. Examples include new arrivals, best sellers, featured diagnostic tools, accessories and promotions.
### Brands
Maintain a reusable brand directory with brand name, logo, description and related products.

Categories, collections and brands must be referenced by IDs, not duplicated as free-text fields throughout the system.
CMS controls how these categories, collections and brands appear on the website. Shop controls the underlying data and product assignments.

## 6. License and subscription management
This is a critical part of the RTEQ shop.
Build a dedicated Shop Licenses & Subscriptions section that integrates with the existing license system and customer profiles.
Support:
- Update licenses.
- Technical support licenses.
- Other software licenses.
- Recurring subscriptions.
- License renewals and extensions.
- Initial license activation.
- License assignment to the correct customer and, when required, a specific purchased tool.
- License status and validity dates.
- Renewal pricing and duration.
- Expiration reminders and notifications.
- Manual license assignment by authorized staff.
- Activation and renewal history.
- Revocation, cancellation and correction workflows with appropriate authorization and audit records.

Keep update licenses and technical support licenses separate. A customer may have an active update license while support has expired, or active support while updates have expired. Do not combine these into a single generic license status.
Each sellable license product must define what it grants, its duration, eligible tools or product models, renewal behavior and activation workflow.
The order system must trigger the correct fulfillment process after confirmed payment. If an external vendor API or activation service is required, implement an adapter and clearly show pending, successful or failed fulfillment based on actual responses. Never show a license as activated before confirmation.
If a license requires manual administration, create a clear fulfillment task for an authorized employee.
Prevent duplicate license issuance during payment retries, webhook retries or order processing retries. Use idempotent fulfillment operations.

## 7. Pricing and dealer/reseller management
RTEQ sells through both direct customers and dealers/resellers. Pricing must accommodate both without compromising customer ownership or privacy.
Support:
- Standard retail prices.
- Dealer-specific price lists.
- Dealer groups and pricing tiers.
- Customer-specific prices where authorized.
- Quantity-based pricing where relevant.
- Promotional prices.
- Product and category discounts.
- Currency and tax configuration.
- Effective dates for price rules.
- Minimum permitted prices or approval workflows if configured.

Define deterministic price precedence. For example, an approved customer-specific override may take precedence over a dealer tier, which takes precedence over the standard retail price. The exact precedence must be configurable and documented.
Calculate prices and totals on the server. Never trust prices, discounts, taxes or totals supplied by the browser.
### Dealer permissions
A dealer must only see its own permitted commercial data and the customer accounts it is authorized to manage.
Dealer users may be allowed to:
- Browse eligible products.
- See their authorized dealer prices.
- Place orders for themselves or eligible customers.
- Review their own orders.
- Access customer information needed to fulfill an authorized transaction.
- View permitted invoices and sales information.

Dealer users must not see another dealer's customers, orders, negotiated prices or financial information.
Do not automatically grant dealers permission to market to customers merely because they purchased a product or manage a customer profile. Preserve the existing RTEQ customer-ownership and marketing-consent rules.

## 8. Inventory and stock management
For physical products, implement:
- Current available stock.
- Reserved stock.
- Available-to-sell calculation.
- Stock movements and adjustment reasons.
- Low-stock thresholds.
- Stock receiving.
- Manual adjustments with authorization.
- Returns and restocking.
- Inventory movement history.
- Optional warehouse or location support if the existing architecture supports it.

Avoid overselling. Use transactional stock reservation and release during checkout, payment, cancellation and order expiration.
Digital products and licenses must not be forced through physical inventory workflows unless explicitly configured.
Every stock adjustment must record the actor, timestamp, product or variant, quantity change and reason.

## 9. Order management
Build a complete order management interface with filters for order number, customer, dealer, date, product, payment status, fulfilment status and assigned staff member.
Each order should contain:
- Unique order number.
- Customer and purchasing account.
- Dealer or reseller attribution, where applicable.
- Order date and channel.
- Product and variant snapshots.
- SKU and product name at the time of purchase.
- Quantity and unit price.
- Discounts.
- Tax breakdown.
- Shipping charge and address, if applicable.
- Billing details.
- Currency.
- Subtotal, total and refund totals.
- Payment status.
- Fulfilment status.
- Related invoice and payment records.
- Related licenses and activation records.
- Customer-visible and internal notes.
- Full status history.
- Staff actions and audit events.

Preserve historical order-line snapshots. Changing the current product name or price must not rewrite old orders.
### Order lifecycle
Support an explicit, configurable lifecycle such as:
- Pending payment.
- Payment processing.
- Paid.
- Processing.
- Partially fulfilled.
- Fulfilled or shipped.
- Completed.
- Cancelled.
- Partially refunded.
- Refunded.

Do not use a single status to represent both payment and fulfilment. Keep those states separate.
Authorized staff should be able to open an order, review its details, update permitted fulfilment information, add internal notes, issue permitted refunds, resend relevant notifications and access linked customer, invoice and license records.
Order cancellation, refunds, invoice corrections and stock release must follow consistent transactional rules.

## 10. Checkout, payments and invoices
Integrate the shop with the existing RTEQ customer accounts, accounting system and payment provider.
Support:
- Guest checkout only if enabled by Super Admin.
- Registered customer checkout.
- Dealer checkout under authorized rules.
- Billing and shipping details.
- VAT/tax information where applicable.
- Shipping options for physical goods.
- Digital fulfilment for eligible digital products.
- Discount codes.
- Order review and confirmation.
- Payment initiation and provider confirmation.
- Customer order history.
- Order and payment notifications.

Use the existing payment integration if one is already implemented. Otherwise, create a provider-independent payment interface so providers can be added or replaced without rewriting the shop.
Never store raw payment card details. Verify payment callbacks or webhooks, authenticate provider messages, protect against replay and duplicate events, and confirm payment status on the server.
### Accounting integration
Connect shop orders to the existing invoicing and finance modules.
Generate invoices according to configured business rules.
Link invoices and payments to the correct order and customer.
Show invoice status in both the shop order and the customer's existing Accounting & Invoicing section.
Keep payment records authoritative in the existing finance system.
Prevent duplicate invoices and duplicate payment or wallet credits.
Support permitted credit notes, reversals and refunds.
Keep tax calculations consistent with the accounting configuration.
Preserve a complete financial audit trail.
Do not create a second accounting ledger inside the Shop module. The Shop should orchestrate sales and link to authoritative financial records.

## 11. Shipping, fulfilment, returns and refunds
For physical products, support configurable shipping methods, shipment status, tracking references and customer notifications.
For digital products and licenses, use the appropriate electronic or manual fulfilment workflow.
Support return requests, return reasons, approval status, received items, inspection outcomes, restocking decisions and refund linkage.
Refunds must follow permission rules and the payment provider's actual outcome. Do not mark a refund as completed merely because a staff member clicked a button.
Record every material order, fulfilment, return and refund transition.

## 12. Discounts and promotions
Provide a controlled promotion engine supporting:
- Percentage discounts.
- Fixed-value discounts.
- Product-specific promotions.
- Category or collection promotions.
- Dealer-specific promotions.
- Coupon codes.
- Minimum order values.
- Start and end dates.
- Usage limits.
- Per-customer limits.
- Eligible customer groups.
- Product exclusions.
- Combinability rules.
- Approval for high-value discounts where configured.

Validate all promotion rules on the server at checkout. Prevent expired, ineligible or reused coupons from being applied contrary to their rules.
Record the discount rule and applied amount on the order so historical reporting remains accurate after a promotion changes.

## 13. Customer 360° integration
The shop must integrate with the existing single customer profile rather than create a separate shop customer database.
From a customer profile, authorized users should be able to view:
- Shop order history.
- Products purchased.
- Purchased tools and serial numbers where applicable.
- Related update licenses.
- Related support licenses.
- License renewals.
- Invoices and payments.
- Returns and refunds.
- Relevant communications.
- Dealer attribution.
- Customer-specific pricing eligibility.

From an order, authorized users should be able to open the customer's existing profile, invoice, payment and license records.
Use shared customer IDs and explicit relationships. If a guest checkout is allowed, link the order to an existing customer when verified, or follow a controlled process to create or associate a customer record without producing duplicates.
Purchased tools must remain in the existing Tools & Products area of Customer 360°. License assignments must remain connected to the existing Licenses & Subscriptions system.

## 14. Role-based access control — mandatory
Build permissions into the existing RTEQ OS authorization system. Do not rely only on hiding menu items.
Super Admin must have full access to all shop features, settings, data, reports and permissions. Other roles must only receive the access they need.
Create or map permissions for the existing roles rather than creating conflicting duplicate roles.

| Role | Expected shop access |
| --- | --- |
| Super Admin | Full access to everything, including configuration, permissions, pricing, orders, refunds, licenses, reports and audit history. |
| Shop Manager | Manage products, categories, pricing within granted limits, inventory, orders, fulfilment, promotions and shop reports. No unrestricted security or global permission administration. |
| Product/Catalog Manager | Create and edit products, images, specifications, categories and publication status as permitted. No access to payment credentials or unrestricted financial actions. |
| Sales/Support Staff | View authorized customer and order information, assist with orders and perform explicitly granted operational actions. Refunds and price overrides require specific permissions. |
| Technician/License Operator | View eligible product/license information and fulfill or manage license operations within assigned scope. No automatic access to financial administration. |
| Finance/Accountant | Access authorized order totals, invoices, payments, refunds, tax-related data and financial reports. Product editing and permission administration are not granted by default. |
| Dealer/Reseller | Access only their own permitted pricing, orders, customer relationships and relevant account data. No access to other dealers' records or RTEQ-wide financial information. |
| Marketing/CMS Editor | Manage shop presentation, CMS content, banners, collections and approved promotional content. No unrestricted payment, refund, inventory or license-administration access. |
| Read-only/Auditor | View only explicitly permitted data and reports. No mutations. |

These are permission profiles, not a requirement to create duplicate accounts or roles if equivalent roles already exist.
Implement granular permissions such as:
- shop.view
- shop.products.view
- shop.products.create
- shop.products.edit
- shop.products.publish
- shop.pricing.view
- shop.pricing.edit
- shop.pricing.override
- shop.inventory.view
- shop.inventory.adjust
- shop.orders.view
- shop.orders.manage
- shop.orders.cancel
- shop.refunds.view
- shop.refunds.create
- shop.refunds.approve
- shop.licenses.view
- shop.licenses.assign
- shop.licenses.revoke
- shop.promotions.manage
- shop.reports.view
- shop.settings.manage
- shop.permissions.manage
- shop.audit.view

Use these as a permission design guide and map them to the actual authorization framework.
### Authorization rules
Enforce authorization on the server/API for every read and write.
Scope dealer access by dealer ID and permitted customer relationships.
Restrict sensitive actions using approval thresholds where configured.
Record actor, timestamp, action, target record and relevant before/after changes in protected audit history.
Do not expose secrets, payment credentials or unnecessary personal data in logs.
Do not allow direct API calls to bypass UI restrictions.
Test both permitted and forbidden access for every role.

## 15. Shop settings
Create a dedicated Shop Settings section, visible only to authorized users.
Include configuration for:
- Shop enablement and storefront availability.
- Currency and permitted currency behavior.
- Tax settings through the authoritative finance configuration.
- Product SKU rules.
- Stock reservation and low-stock thresholds.
- Order numbering.
- Checkout and account requirements.
- Dealer eligibility and price lists.
- Shipping and fulfilment rules.
- Payment provider configuration references.
- Digital fulfilment and license integrations.
- Order and customer notification templates.
- Return and refund policies.
- SEO defaults.
- Shop email sender settings through the existing communications system.
- Integrations, webhook status and operational diagnostics.

Secrets and payment-provider credentials must remain server-side in secure secret storage. Never expose them in frontend code or to unauthorized users.

## 16. Reports and analytics
Provide filters for date, product, category, brand, customer type, dealer, sales channel, payment status and fulfilment status, according to the viewer's permissions.
Reports should include:
- Sales by period.
- Sales by product and category.
- Best-selling and slow-moving products.
- Product margin, where cost data and permissions allow it.
- Retail versus dealer sales.
- Discount performance.
- Returns and refunds.
- Inventory movement and stock valuation where supported.
- Order conversion and checkout performance where reliable event data exists.
- License sales, renewals and expirations.
- Outstanding payments and order-to-invoice reconciliation.

Use consistent calculations and avoid counting cancelled orders or refunded amounts as ordinary completed sales without clearly defining the metric.
Exported reports must respect the same row-level permissions as the UI.

## 17. Technical and data integrity requirements
Reuse the existing database and authentication architecture.
Use proper foreign keys and relationships between products, variants, orders, customers, licenses, invoices and payments.
Keep the CMS separate from the shop's authoritative product and commerce data.
Use database transactions for critical order, stock, payment and fulfilment operations.
Implement idempotency for checkout, payment events, order creation and license fulfilment.
Validate inputs and prices on the server.
Prevent unauthorized access by guessing record IDs.
Protect uploads and digital files using private storage and authorization checks.
Apply rate limiting and appropriate abuse protection to public endpoints.
Keep secrets out of frontend code, logs and AI prompts.
Use safe database migrations and preserve existing records.
Add structured audit events for sensitive actions.
Make the interface responsive and consistent with RTEQ OS branding.
Use clear empty states, loading states, error handling and confirmation steps.
Do not ship mock buttons, fake payment confirmations or nonfunctional actions as completed features.

## 18. Acceptance tests — required before completion
Test the following scenarios:
1. Super Admin can access and manage every shop function.
2. A Catalog Manager can edit products but cannot issue refunds without the required permission.
3. A Finance user can review permitted financial records but cannot change global roles.
4. A dealer can see only its authorized prices, orders and customer records.
5. One dealer cannot access another dealer's order through a modified URL or direct API request.
6. A CMS Editor can change shop layouts and featured products without creating duplicate products.
7. A Shop Manager can create and publish a product with valid pricing and stock.
8. Archived products remain present in historical orders and reports.
9. A confirmed payment creates or updates the correct order and initiates fulfillment exactly once.
10. A pending or failed payment does not trigger paid-order fulfillment.
11. Stock is reserved and released correctly across checkout, payment failure and cancellation.
12. A license product grants only its configured entitlement after the correct confirmation or approval.
13. Update-license and support-license status remain independent.
14. An invoice is linked to the correct order and customer without duplicate billing records.
15. Refunds, credit notes and payment reversals are reflected correctly in order and finance views.
16. Product price changes do not alter historical order totals.
17. Reports respect date filters, status definitions and role permissions.
18. Unauthorized API access is rejected even if the user bypasses the interface.
19. Audit records exist for pricing overrides, stock changes, order cancellation, refunds and license changes.
20. Existing customer profiles, CMS pages, invoices and license records continue to work after migration.

## 19. Implementation sequence
Implement in this order:
### Phase 1 — Audit and architecture
Inspect existing modules, data model, navigation and permissions.
Identify duplicates and existing integrations.
Present a concise gap analysis and migration plan before destructive changes.
### Phase 2 — Navigation and CMS separation
Add the Shop menu.
Refactor CMS Products into presentation-only management.
Connect CMS collections and product displays to authoritative Shop records.
### Phase 3 — Product and pricing management
Build products, variants, categories, brands, collections and dealer pricing.
Implement product validation and role controls.
### Phase 4 — Orders and commerce
Implement checkout, order management, stock handling, payment integration and fulfilment.
Integrate with existing invoices and customer profiles.
### Phase 5 — Licenses and subscriptions
Connect product purchases to the existing license system.
Implement activation, renewals, notifications and failure handling.
### Phase 6 — Operations and reporting
Implement returns, refunds, promotions, shop settings and reports.
Add audit history and operational monitoring.
### Phase 7 — Security and acceptance
Run the acceptance tests.
Fix authorization, data integrity and workflow issues.
Verify responsive UI and error handling.

## 20. Final deliverables
When finished, provide:
- An audit summary of the existing implementation.
- A list of duplicated, reused and newly created components.
- A summary of database changes and migration safety.
- A map of the new Shop navigation.
- A role-and-permission matrix.
- A summary of CMS/Product separation.
- A list of integrations completed and any that still require credentials or external provider configuration.
- Acceptance-test results, including failures and fixes.
- Any remaining limitations, clearly identified.

Definition of done: RTEQ OS has one dedicated Shop module where authorized users can manage products, licenses, orders and the full shop operation; CMS controls presentation rather than product creation; customers, dealers, finance and licenses use the existing authoritative records; and every role sees and can perform only what its permissions allow, with Super Admin retaining full control.