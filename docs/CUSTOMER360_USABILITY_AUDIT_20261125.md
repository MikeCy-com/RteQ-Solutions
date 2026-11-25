# Customer 360 usability, licensing authority and permission audit
**Date:** 25 November 2026
**Scope:** RTEQ Solutions React Customer 360 / CRM / customer portal and associated FastAPI services.
**Change branch:** `refactor/customer360-licence-hub-20261125`. Draft, not deployed.

## Source of confusion: evidence from code

1. `frontend/src/pages/Customer360.tsx` has **16 independent primary sections**. The original persistent navigation presented every section equally, obscuring the main daily tasks.
2. `frontend/src/components/customer360/RecordsPanel.tsx` displayed tool-specific **update/support status** and a generic licence-assignment button in the tool detail; `Customer360.tsx` independently exposed the `licenses` section with 3 tabs and a separate add/renew/create workflow. Same assignment writer was reachable from different-looking screens.
3. The licence records panel did **not show which purchased tool a licence belonged to** in the main cards. This is especially misleading for customers with two or more tools.
4. Each licence record exposed up to four lifecycle actions plus Edit and History in a crowded row. For dates, backend correctly requires the `renew` action, but the generic editor still looked like a competing renewal option.
5. `frontend/src/components/customer360/RecordForm.tsx` correctly requires a tool on update licences; however, licence operators without `tools.read` had no minimal tool choices from `backend/customer360.py /options`. They might see an empty selector despite being allowed to work with licences.
6. `frontend/src/components/customer360/SettingsPanels.tsx` rendered a writable form and attempted a migration-management request even for users with access only to read the customer settings page.
7. `frontend/src/pages/Customers.tsx` showed customer-portal vehicle Edit/Add controls based solely on page type, not `tools.write`. Backend could then reject the action.
8. Initial loading in `Customer360.tsx` awaited options, tools, vehicles, documents and activity **sequentially**. An optional document API failure could interrupt other tabs' dependent data.

These are observed from source, not claims of successful production browser tests.

## One authoritative licensing map

| Task | Correct user-facing location | Authoritative collection / route |
| --- | --- | --- |
| Purchased tool, serial, warranty, remote endpoint | Customer 360 › Tools & Products | `customer_tools`; `/customers/{cid}/360/records/tools` |
| Software-update access for a purchased tool | Customer 360 › Licences › Update Licences | `update_licenses`; `/records/updates` |
| Technical-support entitlement, customer-wide or tool-specific | Customer 360 › Licences › Support Licences | `entitlements` filtered to support types; `/records/support-licenses` |
| Other subscriptions | Customer 360 › Licences › Other Subscriptions | `subscriptions`; `/records/subscriptions` |
| Renew, suspend, reactivate or cancel a customer licence | Same licence record's lifecycle actions | `POST /customers/{cid}/360/licenses/{kind}/{id}/action` |
| Define products or licence packages *for sale* | Shop catalogue; not Customer 360 assignments | Shop licence/product definition service and audited fulfilment |
| Customer's own licence status | Portal Tools view, read-only | Existing scoped Customer 360 record API |

**Update and support coverage remain independent.** An active update licence is not proof of active technical support, and vice versa. Shop package definitions are templates/saleable products, not proof of actual customer entitlement. Customer 360 never creates a second shop product or separate entitlement ledger.

## Changes in this draft PR

- Group primary navigation into **Customer & Assets**, **Service Operations**, **Finance**, and **Administration**; keep existing section URLs and test selectors; use an accessible collapsible group on desktop and grouped select on mobile.
- Add quick links to Tools, Licence Hub, File Services and Support from the Overview; compact the metrics rather than repeating another large dashboard.
- Make the **Licences & Subscriptions** section the single canonical administrative entry point. Clearly label and explain update/support/subscription types. Persist selected type and tool filter in the URL so staff can share/reopen the correct context.
- In Tools, replace the second licence-creation route with **Manage licences in Licence Hub**, scoped to the selected purchased tool. Tool details retain read-only licence status and expiry. Include customer-wide support when showing eligibility.
- Display the purchased-tool name on each licence card, with a customer-wide label where appropriate. Show Renew as primary; move suspension/reactivation/cancellation into an explicit secondary action area. The same backend lifecycle API remains authoritative.
- Clarify that registering/maintaining customer entitlements does not execute a Shop purchase or wallet payment, and that existing expiry/status changes use dedicated lifecycle actions rather than generic field edits.
- Scope licence tool choices to the requested customer in `/options`, with only ID/name/serial/status. Licence readers without a Tools grant can select a tool without gaining remote endpoint secrets or global catalog access.
- Customer Settings remains a permission-gated section (`customer.settings.write` in the current route policy). Its reusable panel has a read-only fallback when editing is not authorised, and the migration-admin endpoint is queried only for writers. Importantly, scoped Settings writers now receive the **actual saved service flags** (including explicit `false` values) in the customer projection even without broad `customer.write`, preventing defaults from silently replacing disabled services on save. The response does not grant internal notes or remote endpoint data. Portal vehicle mutation controls now require `tools.write`.
- Fetch optional overview data independently so a failed documents endpoint cannot block licence choices or activity history. Do not show the prior customer's profile during a route change.
- Add frontend tests for grouping, tool->licence deep link, tool filtering, scoped support, Settings permissions, document outage, and backend tests for licence tool-choice scope.

## Remaining work / acceptance tests

**P0 release gates**
- GitHub CI must actually run and pass; repository Actions has been failing at startup before job scheduling (tracked in issue #38).
- Browser-test all 4 navigation groups, mobile view, links and query-parameter reloads. Verify licence read/write permissions, direct vs dealer customer scope, more than one tool, customer-wide support and wrong/unknown tool IDs.
- Execute a licensed-tool registration and renewal against staging: only one backend record and one audit trail; no wallet charge or Shop order created by viewing or editing.
- Check backend `record_version` conflict behaviour, renewal date validation, existing licence overlap and independent support-vs-update expiries.

**P1 further simplification**
- Add high-signal licence-expiry and renewal queues using the already derived effective status, with accurate warning semantics and no duplicate billing.
- Improve the more specialised Support, Remote, Documents and Finance views one by one; do not collapse distinct accounting/remote permissions into a generic all-access Customer role.
- Upgrade record-card search from local filtering of fetched pages to bounded server-side search for customers with more than 200 records.
- Review customer-wide support rules against each remote-support eligibility gate, not simply the visual tag.
- Keep historical migration ambiguity visible for staff; never infer legacy devices, licence types or activation dates from missing data.

## Safety boundary

The PR changes customer navigation, projections and permissions—not payment capture, entitlement creation semantics, renewal accounting, shop prices, remote-authorization grants or financial ledgers. No production deployment is authorised by this document. This source audit must not be described as proof that frontend/build/backend tests passed.
