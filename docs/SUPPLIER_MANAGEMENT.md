# Supplier management

Implemented against Sales & Commerce specification sections 4.1 and 11. The workspace is **Shop → Suppliers** (`/workspace/shop/suppliers`).

Supplier profiles live on the existing `organizations` records. Staff can link an existing company or create a company with its initial procurement profile. Adding supplier status to a dealer company preserves its identity, type, account relationships and company status. Deactivating a supplier does not deactivate the company or delete its catalogue links.

Profiles contain a unique code, procurement contact, default quote currency, estimated lead time, payment terms and internal procurement notes. The directory supports search, status filters and pagination. Company and product selectors provide searchable bounded results. No supplier emails are sent by these operations.

Supplier catalogue links reference the authoritative product and optional variant IDs. They contain the supplier SKU, optional estimated lead time, minimum order quantity, active/inactive state and an optional quoted unit cost/currency. Archived products and mismatched or archived variants cannot acquire active links. Supplier SKUs and product/variant associations are unique within each supplier. Product names and RTEQ SKUs are read from the existing catalogue.

`shop.suppliers.view` permits staff to view the directory and links. `shop.suppliers.manage` permits changes. The existing `shop.cost.view` capability independently controls quoted costs and their currency/timestamp; metadata edits by users without that capability preserve the stored costs. Portal principals remain denied even if mistakenly assigned these staff capabilities. Default Shop managers gain supplier management; Finance and Auditor profiles gain read access, with cost access still governed separately.

Quoted costs are procurement reference data. They never update the central retail price, product cost, inventory, payment, financial ledger or tax treatment. Cost input supports currency fraction digits without silent rounding, and unchanged costs retain their original cost-update timestamp. Automatically generated audit details omit cost amounts and internal request hashes.

Creates require a stable request key. Writes use revision checks and MongoDB transactions with their audit records. Concurrent duplicate creates return the existing result; conflicting payloads, duplicate codes/SKUs and stale edits are rejected. Supplier and product lifecycle changes serialize with active link writes. A standalone database refuses writes. No Finance approval is consumed or inferred for this non-posting registry.

The database initializer installs supplier indexes and the strict `shop_supplier_products` validator before application startup. Existing deployment profiles already run that initializer; updates must retain that order. Tests start their own isolated loopback replica set and create/drop only randomly named test databases. CI runs the same integration cases against a disposable MongoDB container.

Validation: 73 frontend suites / 224 tests and the production build pass. The supplier, inventory and pricing backend checks pass on a disposable replica set. Tests cover canonical company identity, concurrency/replay, lifecycle checks, permission denials, hidden-cost preservation, strict database validation and rollback when audit recording fails. Browser verification and VPS installation of this increment have not been performed; the user stopped computer control.

## Supplier-linked stock receipts

Shop Inventory's Receive stock action can optionally select an active supplier catalogue item matching the exact received product and variant. Its company/SKU search is paginated and exposes no quoted costs or contact/internal notes. Supplier access is independently required; inventory-only staff retain the existing manual receiving workflow.

The stock transaction rechecks the selected supplier/item revisions, their active states and product/variant relationship. It saves the supplier company/code/SKU snapshot on both the receipt and movement, together with the stock count and audit event. Later supplier renames and SKU edits do not rewrite delivery history. Inventory history discloses the snapshot only to staff with supplier access. The snapshot's strict database schema excludes quoted costs and other unexpected fields.

The receiving form retains one request key across retries. The server checks committed receipts before revalidating current catalogue/location state, so a lost response can be recovered without receiving the same stock twice. Requests without supplier references preserve the historical manual-receipt hash. Conflicting payloads, stale stock or supplier revisions, wrong variants and inactive supplier references are rejected. Audit failure rolls back stock, receipt, movement and supplier locks together. Receiving partial deliveries does not impose a supplier's minimum order quantity on the delivered quantity.

The local supplier/receipt and inventory checks pass (31 tests), and TypeScript checking passes. The existing GitHub workflow runs the UI suite, production build, backend unit suite and disposable replica-set integration checks. Browser verification and VPS installation of this increment have not been performed.

Purchase orders, incoming stock and historical purchase-cost/valuation workflows remain outstanding. The user selected Super Admin or Manager as purchase-order approvers; whether the creator may approve their own order is awaiting clarification. Receipts do not create a purchase order, invoice, payment, tax determination or financial valuation. This remains an implementation increment, not completion of the entire Sales specification or production approval.
