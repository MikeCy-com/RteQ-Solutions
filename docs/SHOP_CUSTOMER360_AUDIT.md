# Separate Shop module and Customer 360° integration — audit and controlled plan

Inspection: 2026-10-11 UTC. Source code and live schema/counts inspected **before implementation**. No customer secrets, passwords, MFA seeds, provider keys or private file contents were needed for this inspection.

## Confirmed decisions

- Shop is a **separate main module**, not a subdivision or replacement of Customer360. Customer360 displays/manages permitted linked records through the same domain services.
- Registered customers and authorized dealers only; guest checkout remains disabled.
- Financial posting remains gated until documented Cyprus tax/invoice/wallet policy approvals and transaction-capable infrastructure exist. `1 EUR = 1 token` is the user's commercial default, **not tax approval**.
- Connect managed Resend transactional delivery; no personal Resend key is requested. Its platform sender domain is verified; provider acceptance is not delivery confirmation. Emails use first-party, fixed templates and server-selected record recipients, never an arbitrary open relay.
- Preserve unclear legacy device mappings in a staff-only review queue. Never invent a purchased tool or guess ownership to make a migration look complete.

## Observed live records

| Domain | Count / state |
|---|---|
| Customers / purchased tools | 1 / 1 |
| Products / published products | 1 / 1 |
| Brands | 3 |
| Knowledge/content categories | 1; not a product taxonomy |
| Update/support entitlements | 0 |
| Standalone devices / tool-device links | 0 / 0 |
| Checkout orders | 0 |
| Invoices / lines / payments / allocations / credit notes | 0 in each collection |
| Wallets / posted ledger entries / funding requests | 1 / 0 / 0 |
| Tickets / remote requests / file orders | 0 in each collection |
| Customer contacts / documents / private notes | 0 in each collection |
| Dealer contracts / customer grants | 0 / 0 |
| Notifications / delivery records | 0 / 0 |
| Transaction topology | Standalone MongoDB; no replica set |
| Financial approvals | None approved |
| Stripe | Existing adapter and test configuration; checkout disabled; tax calculation mode selected |

Counts are inspection evidence, **not seed data or hardcoded dashboard statistics**. Preserve the real owner account and existing customer/tool/product IDs, current publication, SKU, images, URLs and history.

## Existing implementation and gaps

### Customer360

- `Customers.tsx` offers overview/contacts/vehicles/tools/devices/entitlements. Both tools and entitlements are translated as “Tools & licenses”; these are duplicate management labels. Devices is independently editable.
- `customer_tools` holds a real purchased-tool record with name/brand/serial, but lacks complete purchase/warranty/catalogue links and embedded remote-endpoint management.
- `entitlements` has a discriminator (`support`, `updates`, `license`) but limited renewal/activation/history fields. Remote workflows and AI adapters currently read the standalone `devices` collection.
- The header has only a few counts/basic fields; full relationship/work/payment/history/contact-access controls are missing.
- Generic child-record APIs are too coarse for the new per-domain staff permissions. Finance should not obtain unrestricted technical/remote records merely through `customer.read`.

### Shop/CMS

- Public catalogue, product detail, cart and server quote exist. There is no dedicated staff Shop management area.
- CMS `/cms/entries/products` controls product fields, price/SKU and publication. Product authority must move to Shop, not be copied into another product table.
- `products` has bilingual content and publication snapshots, but no comprehensive type/variants/inventory/entitlement/shipping schema.
- Brand/category links include free text. `brands` is reusable; `content_categories` is currently knowledge taxonomy and must not be repurposed as a duplicate product category system.
- `checkout_orders` already persists immutable item prices/names and separate `payment_status`, but lifecycle, stock reservation, dealer beneficiary/payer separation and fulfilment orchestration are incomplete.
- Stripe performs server quote/session verification and signed callbacks. Verified order payment state is not yet integrated with a complete authoritative Finance posting/allocation/invoicing service.
- Dealer price rules, coupons/promotions, stock movement history, shipment/return flows, paid licence fulfilment and permission-aware sales reports need implementation.

### Reusable foundations

React TypeScript UI, Radix dialogs, server-side errors, English/Greek dictionary, FastAPI, MongoDB, stable UUIDs, VIES evidence, authenticated session/MFA/CSRF, central permissions/relationship scope, private storage/quarantine, audit/outbox, existing customer IDs, tools, licence/ticket/file domains, provider-independent Stripe interface and reviewed website publication/SEO.

## Ownership map — no parallel systems

| Authoritative domain | Owner | Other surfaces |
|---|---|---|
| Customers/contacts/relationship permissions | CRM | Shop selects authorized customer IDs; no shop-customer database |
| Purchased tools/serials/remote endpoints | Customer asset service | Shop fulfilment registers/links these; Customer360 owns the customer context |
| Update licences | Shared licence service, separate from support | Shop sells definitions/creates fulfilment tasks; Customer360 manages assignments |
| Support entitlements | Existing `entitlements`, support-only authority | Support/remote gates query this, never update licence status |
| Other subscriptions | Shared subscription service | Billing/Shop/Customer360 reference the same ID |
| Product, variants, price rules, product taxonomy | Shop | CMS stores product/category/collection **IDs**, not price/SKU/inventory copies |
| Stock movements/reservations | Inventory service | Product editor displays derived quantities |
| Orders/shipments/returns/fulfilment tasks | Shop | Customer360 shows authorized linked views |
| Invoice/payment/allocations/credit notes | Finance | Shop links IDs; no second ledger |
| Wallet journal | Existing wallet domain | Views derive balance and reconcile any cache; posted history is not editable |
| Email/in-app notifications | Communications | Domain events/templates reference real records, not caller-supplied recipients/HTML |
| Website look/merchandising | CMS | No commerce permission or entitlement can be granted by a layout setting |

## Safe migration requirements

1. Add fields/indexes and version markers without recreating current IDs. Retain old publication and source snapshots for rollback/audit.
2. Keep `products` and `brands`; normalize exact unambiguous brand/category references. Unknown classifications remain a review requirement, not guessed business facts. Existing public pages stay available.
3. Keep purchased tools in `customer_tools`. Add fields and nested remote endpoints; record explicit legacy-device mapping/history. Unmapped/ambiguous devices remain staff-only review data, not a second active Devices UI.
4. Support records remain authoritative in `entitlements`. Migrate only explicit update-licence types to the update domain with old-ID mappings and history. Ambiguous licence classifications require review.
5. Remove duplicate management navigation and block obsolete writer APIs or delegate to the same service. Redirect old routes where safe.
6. Reconcile pending CMS navigation/presentation drafts without discarding unrelated edits.
7. Before each migration, capture a non-secret manifest with schema version, counts and expected invariants; make the migration idempotent and verify original records/URLs afterwards.

## Controlled implementation sequence

1. **Audit/architecture:** this report, boundaries and capability gaps.
2. **Navigation/CMS separation:** dedicated Shop hub; CMS product presentation settings referencing Shop IDs; no product creation through CMS.
3. **Catalogue/pricing:** typed conditional product/variant forms, taxonomy, publication, history, scoped dealer/customer pricing and validated imports/exports.
4. **Shared customer/licence foundation:** independent update/support/subscription records, tool-owned remote endpoints, complete customer views and per-domain authorization.
5. **Commerce:** immutable order snapshots, stock/checkout state machine, authoritative payment/finance links, idempotent fulfilment, shipping/returns/refund requests. Critical posting remains gated where prerequisites are absent.
6. **Operations:** transactional templates, in-app notifications, configurable expiry schedules, reports and operational diagnostics.
7. **Acceptance:** permission matrix and cross-dealer/customer tests; duplicate/replay/race/stock and independent-licence tests; UI and exports; test all capabilities actually claimed complete.

## Permission design

Use existing roles plus explicitly assigned Shop permission profiles, not duplicate users or independent login roles. `super_admin` receives every Shop action but cannot bypass financial approvals, receipt verification, MFA, object ownership or external provider confirmation.

- Admin/Shop Manager: granted catalogue, stock, order, fulfilment and promotion operations; no automatic global security administration.
- Catalog profile: product/taxonomy editing/publication as granted; no payment credentials or refunds by implication.
- Finance: authorized commercial totals and Finance workflows; no product/technical/role mutation by default.
- Technician/licence operator: assigned technical/fulfilment scope; no automatic financial administration.
- Marketing/CMS: presentation and approved content; no price, stock, payment or licence grants through CMS.
- Dealer: active contract and explicit customer/action grants for new orders; own commercial records/prices only. Retaining own invoice history is separate from continued access to another customer after contract expiry.
- Read-only/auditor profile: explicit reads only; grant/deny rules enforced server-side, including exports.

Cost/margin, supplier details, activation references, finance and remote identifiers require separate field projections—not browser-only hiding.

## Financial and operational gates

Multi-product stock reservation, payment posting, invoice issue/allocation, token postings/refunds and paid fulfilment require a verified transaction-capable MongoDB topology. Global finance rules remain unsigned. Therefore no “production-ready shop”, successful card charge, issued tax invoice, posted token credit, confirmed TeamViewer connection or delivered email may be fabricated to satisfy a screenshot or test.

Drafts, quotes, catalogue management, approval requests and other safe non-posting actions must genuinely persist and accurately report state. Provider-dependent controls must state why unavailable rather than pretend success. Financial operations and invoice-free token credit requests must preserve actual source/method/status and cannot bypass tax obligations.

Managed Resend transport supports verified-platform-domain transactional sends. It does not expose arbitrary sender addresses or documented attachment/delivery-webhook interfaces in the current playbook; use authorized first-party document links and distinguish provider-accepted from delivered. No marketing blasts/open relay/freeform emailed HTML.

## Acceptance evidence required

Preserve current IDs/public product URL; no duplicate management areas; product snapshots stable after edits/archive; server pricing and dealer isolation; role/field denies; multiple tools/endpoints; independent update/support states; derived overview/report totals; private notes/files never leak; real customer restrictions; idempotent payment/fulfilment/stock actions; invoice/payment/wallet links; approved/gated financial boundaries; no fake provider states. Final reports must distinguish implemented, tested, gated and not-yet-implemented capabilities.