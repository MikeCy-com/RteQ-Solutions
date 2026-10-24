# Shop license records

The Shop Licenses & Subscriptions workspace now combines the Shop license-definition directory with a permission-scoped view of existing Customer 360 update licenses, support entitlements and subscriptions. The records view uses the existing collections and omits activation references, internal notes and renewal prices. Customer access follows the existing `licenses.read` relationship scope, including the technician's assigned customer scope.

License operators receive `licenses.write` through the existing Shop license-operator profile. They can use the customer link to assign or manage the same canonical records in Customer 360, where the existing date, duplicate, renewal, suspension, reactivation, cancellation, revision and audit checks apply. No second license ledger is created.

Manual assignment records an RTEQ entitlement through Customer 360. This view does not assert a vendor activation response. Automatic paid-order fulfillment and vendor API activation remain gated until order snapshots, verified adapters, operational approvals and production transaction support are in place.
