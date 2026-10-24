# Dealer contracts and customer access

The staff-only Dealer access workspace administers dated dealer/reseller contracts and explicit customer grants. Access is managed at `/workspace/dealer-access` and requires `dealer.relationships.manage` (assigned to the administrator roles by default).

## Implemented controls

- New contract records start as drafts. Activation and reinstatement require a signed-evidence reference and a different administrator from the creator or previous decision maker. Administrators can suspend or terminate an active agreement; those actions revoke every active grant on that contract.
- Grants bind one dealer organization, one customer, one permission, one effective contract, an expiry no later than the contract end, an evidence reference and an administrative reason. Grant creation is revision-locked against concurrent contract suspension/termination. Reinstating a contract does not restore old grants; each grant must be reviewed again.
- Expired grants stop authorizing access at their expiry. Staff can renew one only under a currently effective contract and with new customer-authorization evidence; revoked grants require an explicit reviewed reactivation.
- The grant allowlist covers customer, tool, license, support, file-read, message and customer-document-read access. It excludes file-work submission, financial access, remote control, wallet/token actions and other elevated capabilities. The existing server-side `customer_scope` remains the enforcement point for dealer data access.
- Contract and grant records retain actor/reason history and emit audit events. Lists load in pages; customer search escapes user text and excludes pending, blocked and archived customer records.
- Older dealer organization rows without a lifecycle status remain selectable unless they are explicitly inactive, suspended, disabled or archived. The contract is still required for all delegated customer access.

## Deliberate boundaries

- The feature records the signed agreement and customer authorization references; it does not store the underlying legal documents or decide whether a reference is legally sufficient.
- It does not create customer-to-dealer ownership transfers, grant `file.write`, enable token spending, or decide the unresolved file-service delegation rules in `docs/planning/02-data-security-and-flows.md`.
- Customer ownership changes continue to deactivate grants belonging to the previous owner organization. Transfer approval requirements remain unspecified.
