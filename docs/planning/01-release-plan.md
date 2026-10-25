# 01 — Release plan and navigation

> Historical stage plan. Implementation was subsequently authorized and PDFs supplied. Current source/build status: [implementation ledger](../IMPLEMENTATION_STATUS.md). All original launch gates remain in force.

**Date:** 2026-10-03 · **Status:** proposed planning baseline; all launch gates unapproved.

## 1. Product boundary and users

RTEQ OS is one bilingual Greek/English automotive platform: public website/shop, staff workspace, customer and dealer portals, and a React-based Android support application. A public launch is permitted only when the complete reconciled release scope is usable end-to-end. There is no proposed public “wallet-only MVP” or disconnected module demo.

| User | Primary outcome | Mandatory boundary |
|---|---|---|
| Public visitor | Read approved services and content; browse tools/licenses/token offers | Published, lawful, approved material only |
| Customer | Register/buy; manage wallet, file orders, invoices and support | Own customer account and explicitly authorized memberships only |
| Dealer | Serve permitted customers and manage its own commercial relationship | Active contract plus explicit customer/resource/action grants; no implicit access to every customer |
| Operations/admin staff | Work queues, CRM, orders, CMS and controlled administration | Explicit capabilities, customer context and audit; admin label is not unrestricted access |
| Finance | Verify receipts, issue compliant documents, reconcile and approve adjustments | Segregation of duties; cannot rewrite journal history or self-approve exceptions |
| Technician | Process assigned work and eligible tickets; conduct authorized sessions | Relevant case/files only; no blanket finance, marketing or remote-device access |
| Marketing staff | Prepare consent-eligible campaigns and approved content | Minimum contact fields, independent consent and suppression rules; no private case/financial retrieval |

Role combinations, approval thresholds, staffing and escalation coverage are not approved. Roles are capabilities with explicit scope rather than an assumed hierarchy where every senior role inherits everything.

## 2. Release-wide modules

1. Identity/session management, customer organizations, CRM and dealer relationships.
2. Product/service catalogue, tool sales, license activation/renewal and support entitlements.
3. Checkout/payments, Finance-verified bank/cash receipts and payment reconciliation.
4. Immutable token wallet with reservation, per-item capture, release, token refund and dispute handling.
5. File Services: safe upload, specification/quote, order items, assignment, processing, delivery, revisions and refund review.
6. Support: entitlement decisions, ticket lifecycle, authorized attended/unattended remote-session orchestration.
7. Invoicing, credit notes, accounting/reconciliation, approved tax treatment and accountant handoff.
8. CMS/shop operations, communications, consent-based marketing and delivery/suppression handling.
9. Dealer experience, scoped reporting and audited exports.
10. Approved knowledge publication and permission-filtered knowledge AI.
11. Android support app, complete EL/EN journeys, private storage, audit, backups and monitoring.

This is the complete inventory of the supplied brief, not a certification that the missing V1–V5 contain no other modules. Additional discovered modules remain pre-launch scope until explicitly resolved by the owner.

## 3. Internal stages and exit criteria

### Stage 1 — Reconcile, decide and make the build spec approvable

**Work:** obtain V1–V5/images; reconcile all modules; approve service legality and image rights; appoint Cyprus tax adviser; resolve invoice/VAT/VIES and token treatment; define permissions and dealer boundaries; agree consent/privacy rules; validate provider capabilities; choose Hostinger topology/data region; approve recovery targets, budget and timeline.

**Deliverables:** source traceability matrix, acceptance baseline, SQL-to-Mongo replacement mapping, role/action/resource matrix, state machines, signed decisions, provider feasibility evidence, bilingual terminology inventory, cost/resource estimate and risk register.

**Entry-to-build exit:** approved source reconciliation and security/data design, approved legal/tax/service rules, viable provider/hosting choices, approved financial and remote policies, nominated owners and an explicit instruction to start implementation. Merely drafting this pack does not satisfy the exit.

Live-account verification and final operational proof may be completed later within the internal programme if the owner accepts that sequencing, but all remain public-launch gates. No implementation authorization is currently present.

### Stage 2 — Establish foundations and prove two complete operational flows

**Dependency order:** identity/customer context → dealer scope/CRM → audit and private uploads → approved products/entitlements and invoice primitives → payment receipts/wallet → File Services; identity/entitlements/consent → tickets → remote-session authorization.

**Priority flow A:** customer registration/purchase → CRM/invoice linkage → verified top-up → available tokens → safe file submission and token reservation → technician work → authorized delivery and per-item capture → approved cancellation/refund or exception handling.

**Priority flow B:** customer/app ticket → current entitlement decision → technician assignment → explicit attended consent or valid unattended enrollment → one authorized provider session → audit/closure; expired entitlement blocks a new request but not continuation of that already-running session.

**Exit evidence:** both flows operate through real internal integrations against approved test accounts; concurrency, replay, financial reconciliation, cross-customer denial and consent/revocation tests pass. Invoices and credit notes follow approved rules. Account/role revocation changes actual API access, not just navigation.

These flows use minimum working portions of shop/accounting/communications, expanded—not replaced by separate prototypes—in Stage 3. Any test doubles are confined to automated testing and do not count as integration acceptance evidence.

### Stage 3 — Complete all modules and authorize one launch

**Work:** finish CMS/shop, physical fulfilment/returns as applicable, license lifecycle, accounting handoff, communications/marketing, dealer workflows, reporting/exports, knowledge review/AI and Android support. Close every newly discovered V1–V5 requirement. Complete bilingual UX/content and accessibility review.

**Exit evidence:** every acceptance ID passed; real provider paths validated; all release gates signed; restore and incident exercises passed; representative users approve complete EL/EN journeys on web/mobile/Android. Zero unresolved critical/high defects; lower-severity defects fixed and retested rather than waived as unfinished documented features. Product, Finance, legal/privacy, technical/security and operations owners sign the same release record.

**Launch:** one controlled public opening after signed go/no-go. A failed gate means no-go, not a smaller unapproved public launch.

## 4. Navigation and visual contract

The supplied written direction is binding. Actual image fidelity remains unreviewable until reference assets are supplied.

| Surface | Proposed navigation |
|---|---|
| Public website | Home; Approved Services; Shop; approved public Knowledge/Content; Contact/Support; language selector; Account; Cart |
| Customer portal | Overview; **Wallet**; **File Services**; My Products/Licenses; Support; Orders; Invoices; Communications; Knowledge; Profile/Privacy |
| Dealer portal | Overview; Permitted Customers; **Wallet**; **File Services**; Products/Licenses; Support; Orders/Invoices; Reports; Contract; Profile/Privacy |
| Staff workspace | Operations Center; CRM/Customers; Dealers; **File Services**; Support/Remote Sessions; Shop/Orders/Licenses; Accounting; CMS; Communications; Marketing; Knowledge Review; Reports; Access/Audit; Settings |
| Android support app | Support; Ticket Detail; Session/Consent; Device Enrollment; Notifications; Account/Language/Privacy |

- Dealer Wallet refers to the dealer's own wallet by default. Viewing or acting on a customer's wallet requires an explicit grant and policy approval; no pooled wallet, transfer right or customer-spending authority is inferred.
- Operations Center is task-first: assignments, queues, due work, blocked orders and support status. **Detailed revenue charts belong in Accounting**, shown only to permitted staff. Operational counts must still be scoped.
- Preserve cinematic black automotive public imagery, restrained orange accents and a compact dark sidebar. Portals use clean, light operational tables/cards with the dark navigation identity.
- On mobile, the sidebar becomes an accessible drawer/compact navigation with focus management, an obvious close action, and persistent account/language access. All required links remain reachable.
- Use approved logo/photography only; keep an asset-rights register. Reference images inform styling/navigation, never fictitious customer names, prices, testimonials or business claims.
- Target WCAG 2.2 AA: tested contrast, keyboard and screen-reader access, visible focus, non-colour status indicators, readable Greek glyphs, reduced-motion behavior and meaningful error messages. Orange alone is not proof of accessible contrast.
- EL/EN covers navigation, forms, validation, product/CMS content, consent, checkout, invoices where legally permitted, email, ticket updates, AI output policy and app/system messages. No English-only critical failure path.
- Store dates in UTC; present account-local dates with an approved business timezone (proposed Europe/Nicosia). Currency/tax formatting, legal entity details, invoice language requirements and translation approvals require sign-off.
- Translation keys and typed shared domain contracts are proposed for reuse; human review of Greek legal/financial/technical terminology is required.

## 5. Android boundary

**Proposed, not yet selected:** React Native + TypeScript with shared API/domain types and localization resources. A React/Capacitor wrapper is an alternative only after validating TeamViewer handoff/native integration, secure storage, Android permission behavior and delivery requirements. Web UI reuse alone is not a reason to assume remote-control capability.

Release app scope includes sign-in/session revocation, eligible ticket creation and attachments, ticket history/messages, notification preferences, device enrollment/revocation, attended session handoff, visible session state and EL/EN. Critical commands are server-authorized and require connectivity; offline drafts may never replay a wallet spend or remote authorization silently.

The Expo customer/dealer app and Expo Push integration are implemented. EAS project setup, FCM credentials, signing-key custody, supported physical-device acceptance and privacy/store declarations remain release decisions. Full shop functionality inside Android is not implied by “support app”; revisit when V1–V5 are available. Portal links must not strand users in an unauthenticated or inaccessible flow.

## 6. Planning estimates and ownership

No budget, staffing, hosting inventory or launch date has been supplied. Calendar dates and cost figures would be invented; no completion date is promised. After source reconciliation, estimate every acceptance group with dependencies, implementation effort, bilingual content work, provider approval lead time, testing and recovery exercises. Product owner approves the baseline budget/date and any changes.

**Critical path:** missing sources → tax/legal and financial policy → provider/hosting feasibility → approved data/auth design → Stage 2 proof → all remaining modules → complete regression/restore/sign-off.

No feature from the known first-release brief has been moved into a post-launch backlog. Post-launch ideas, if any, must be additive and cannot be used to defer an unimplemented release requirement.
