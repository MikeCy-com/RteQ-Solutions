# RTEQ OS — Back-office dashboard and away briefing

Date: 25 November 2026. Draft branch: `feat/backoffice-dashboard-focus-20261125`.

## Design changes

The previous staff dashboard rendered a large greeting with a single orange period, a Support CTA in the welcome banner, top statistics and many full-height operational panels. The useful content was present but visually repetitive and difficult to scan.

The new back-office home uses the existing RTEQ dark hero, neutral surfaces, inherited typography, spacing and theme accent:
- A clean, white **Welcome back, FirstName.** greeting; the period is ordinary text, not an orange-styled span. No Support button in that header.
- Six small task counters for **unread website enquiries**, **recent unread live chats**, **unread portal/customer conversations**, **open support requests**, **open File Services work**, and **pending/active remote sessions**, each linked to the exact work area and shown only with permission.
- A **Since your last visit** strip with four scoped categories: new still-open support requests, new still-open submitted file requests, reopened revision work, and newly arrived still-unread website enquiries.
- A maximum of seven recent actionable items across support, files, website enquiries, customer messages, live chats and remote work, sorted by actual timestamps, with links to the relevant record. Newest first.
- Simple **Quick access** links and an optional Schedule appointment button. A compact **Business at a glance** line with current real counts. Secondary private-note and support-reply notifications are collapsed and lazy-loaded rather than occupying the main dashboard.
- Mobile-responsive, keyboard-focusable neutral styling. Old customer self-service dashboard remains a separate view.

## Source of truth

`GET /operations` is still the authoritative permission-scoped source of current counts and recent records. The existing endpoint now includes QA/held/reopened file work in its open queue and narrows its projection of recent tickets, file orders and website enquiries to the fields actually used in the dashboard.

`GET /staff/website-chats` supplies the most recent 120 permitted chat sessions, with a per-user unread flag. **The chat counter is explicitly labelled recent unread chats**, not the global number of all historical chats. When the chat service fails, show **—** and a visible sync warning, never zero. An outgoing staff reply now marks that same chat read for its sender, avoiding a false positive. A temporary read-marker failure cannot turn a successfully sent reply into a 500 and encourage a duplicate send.

`POST /operations/dashboard-visit` runs **once per dashboard visit after the first successful operations load**, never on the 30-second background refresh. It reads the previous per-user timestamp from `dashboard_visits` (`_id` keyed by authenticated user), counts **only current actionable items created/submitted or reopened after that checkpoint**, then advances the checkpoint with MongoDB `$max`. If any scoped query fails, the checkpoint is not advanced: no missed work is silently lost. The first visit has **no previous period**, and the UI says tracking starts now rather than inventing a zero-count history. Do not present historical counts as all events if they are now resolved; the copy says **new requests still requiring work**.

Role/relationship rules:
- Staff only, with existing `customer.read` gate for the overview and visit capture.
- Support and files use `customer_scope(user, permission)`; technician-only users see assigned records. Denied grants yield `null`, not a pretend 0.
- Website contact enquiries use the same staff `message.read` rule as the existing `/operations` endpoint. Live chats use the existing dedicated chat backend and its assigned-team rules.
- Customer portal never records a staff dashboard visit, never calls the staff live-chat API, and keeps its original self-service cards.

## Data safety and UX

- A failed dashboard refresh retains the last loaded snapshot but shows **stale** instead of presenting it as verified live data.
- A failed away-briefing call shows an unavailable message and does not erase current operational queues.
- Never expose unread chat bodies, private file assets, technical matching data, source paths, customer secrets, or complete ticket/order documents from the dashboard summary endpoint.
- Do not sum counters across categories into a single "tasks" total because one customer request may appear in more than one category.
- Keep all detailed ticket, file, remote, licence and finance workflows on their existing dedicated pages—this is a navigation and visibility surface, not a new control centre with duplicate mutations.

## Acceptance gates before release

1. GitHub CI starts and runs Python compilation, backend tests, Jest/React tests and the complete frontend build (Actions has an unresolved startup failure tracked in issue #38).
2. Stage with admin, technician, customer-support and limited roles; verify denied categories are invisible, dealer scope cannot leak and staff-only dashboard visit endpoint returns 403 to customers.
3. Verify 30-second refresh never resets the user's last-visit checkpoint, first-time handling, activity during a database outage and fast repeat visits.
4. Verify opened/QA/held/reopened file records count as active work without counting completed files; verify contact enquiry read state, portal unread conversations and website-chat agent read markers.
5. Confirm every recent item link selects the correct support ticket, file order, live chat, website enquiry or customer conversation. Test mobile widths and reduced motion.
6. Confirm customer portal has no new staff-only API calls and that Support remains accessible from Quick access, not the greeting header.
7. Do not merge/deploy until executable checks and an authorised staging browser smoke pass.

Related independent drafts: #39 File Services workflow; #40 Customer 360 licence simplification. This branch does not bypass their release gates.


## New registrations and Shop orders — 25 November addendum

This draft now implements two administrator-first action queues, without replacing the existing CRM, account/VIES, Shop payments or fulfilment modules.

### Registration approval

**All newly created public website signups, including individual Shop accounts, start with `registration_review_state=pending`.** The provisional website customer record is created with `source=website`, `record_version=1` and a pending state; its new portal user also has `registration_source=website`. Existing customers with no review marker are not retroactively blocked. Server authentication denies protected Shop, customer inbox, service, remote and account APIs for a pending/rejected signup. Only own session/status inspection and logout remain available. The portal redirects to a bilingual pending-approval status page that also prompts email verification.

The **Registration Reviews** page at `/workspace/registrations` is a staff-admin-only queue requiring `customer.read`, `customer.write`, `customer.settings.write` and an administrator/super-administrator role. Each entry has a stable, directly addressable review URL `/workspace/registrations?review={provisional_customer_id}`.

- **Approve:** requires the registered user to have verified their email; business registrations additionally call the existing live-VIES/verified-email business approval endpoint, then records the general registration approval. A security-version increment revokes previous sessions, requiring new login.
- **Reject:** reasoned, version-checked decision; the signup remains blocked.
- **Link existing customer:** requires email verification, positive administrative identity attestation and an audit reason; admin searches the existing CRM by business name, email or VAT. The provisional account must have **zero wallet balance and no existing financial, file, order, ticket, licence or tool history**. Linking requires a transaction-capable MongoDB installation and updates the provisional record plus portal-user customer association atomically; no wallets or financial histories are merged. The provisional customer stays as an inactive, linked audit reference. Existing target permissions and any outstanding business/VIES approval still apply.

A notification `customer.registration_requested` is generated on signup, with a specific review target. The dashboard shows counts and recent pending records for approved administrators; unreviewed signups are excluded from normal active-customer KPIs and CRM search.

### Paid Shop orders to prepare

The **Paid orders to prepare** dashboard card is calculated from the existing `checkout_orders` collection through `shop_policy.order_scope`. An order only enters this queue when **`payment_status=paid` AND `verified_source=provider_api`**, its fulfilment state remains not started/pending/processing/partially fulfilled, and it is not cancelled/expired/review-required. Thus clicking a redirect or creating an unpaid checkout cannot fake readiness.

When the verified payment transitions an order from pending to paid, an idempotent `shop.order_paid` staff notification targets the **specific order**, notifying Shop managers and administrators. The action route `/workspace/shop/orders?order={order_id}` fetches the exact order with the existing Shop order-scope checks, even when it is not on the first table page. The existing `ShipmentPanel` remains the only preparation/dispatch/shipment-tracking workflow, with provider and finance launch approvals still enforced.

The dashboard and last-visit briefing share `operations_dashboard_policy.shop_orders_to_prepare_query`; the same applies to registration review counts. Recent paid orders and pending signups appear in the short actionable feed with exact deep links.

### Event-linked notification safety

The staff bell now opens exact registration, paid Shop order, support ticket, file order, website chat, customer note, customer profile and related supported record routes. A notification kind without a supported entity detail route **never redirects to the Dashboard**. Instead, it opens `/workspace/notifications?event={notification_id}`, which fetches only that staff recipient's event metadata via the scoped `GET /staff/event-notifications/{id}` endpoint. Cross-recipient or customer reads fail. No private message bodies or files are returned on the fallback page.

### Expanded staging gates

1. Test both individual and business registration, verification email, admin queue, approval/rejection, login after approval and API access denied before approval (including mobile).
2. Business approval must still fail without current valid VIES verification and a verified email. Linking must fail without an explicit attestation, with non-zero wallet/history, on stale customer versions, or on standalone MongoDB. After successful transactional link, verify only the confirmed existing profile is accessible.
3. Confirm new signup and first verified-paid Shop order notifications are persistent and lead to the exact record; no duplicate event on webhook replay. Test the safe exact-event fallback for other notification types.
4. Verify Shop counts **do not** include pending/failed/unverified/refunded/completed orders. Check partial shipments and fulfilment gates against approved test orders; no unauthorised shipping.
5. Reconcile Customer 360 PR #40's licence/profile relationships and File Services PR #39 after both have passed their independent release gates. Do not merge these drafts simply because source-level checks pass.
6. Repair GitHub Actions startup failure (issue #38), then execute Python compilation/tests, frontend build/Jest and staging browser/role checks. No production change has been made.


## Existing CRM customer detection and first-time activation

Added the duplicate-safe path in `backend/registration_match.py`, `backend/auth.py` and the registration form:

1. The public register endpoint normalizes the applicant email and VAT/VIES number. It first checks for an existing login (including case-insensitive legacy addresses), then checks CRM customer email, contact email and normalized VAT. The public VIES preview returns only a generic `existing_customer_possible` flag; it never exposes existing CRM account identity, contacts, balances, orders or passwords.
2. If an existing account or customer record matches, the public registration form shows **An existing customer profile may already be registered** with links to Sign in, Recover access and First login. It never creates a second customer or wallet. Applicants are not linked solely because they know a VAT number.
3. If the mailbox is already an active portal login, the applicant uses its existing sign-in/password recovery. If the CRM customer exists but has no login for this email, the platform saves an idempotent `registration_match_requests` review record. It emails the applicant a 48-hour verification link through the existing managed SMTP/outbox pipeline; a rate-limited generic resend is available. The admin receives an event bell notification linked to the exact match request, and another alert when the applicant verifies the email.
4. The **Existing customer matches** tab in `/workspace/registrations?matches=1` shows each applicant and permitted matching CRM candidates. Approval requires a verified applicant email, administrator identity/authority attestation, a matched existing active CRM customer ID, a written reason and an unchanged review version. A VAT match alone cannot pass these checks. Rejection requires a written reason.
5. First-time approval uses a transaction-capable MongoDB deployment to atomically store the reviewed match, create an inactive `pending_activation` portal user linked only to the chosen existing customer, and enqueue an **invite** email containing a one-time 48-hour token in the URL fragment (`/first-login#token=...`). It does not add a new CRM customer, move a wallet, merge orders/invoices or set a password on the applicant's behalf.
6. The applicant chooses a password through `POST /auth/first-login/complete`. Only an unexpired matching token on a pending-activation account can activate the user; the consumed token is removed and security version advanced. Existing accounts still use the normal password-reset mechanism. The first-login page has a rate-limited generic email resend if the invitation expires.
7. The administrator dashboard **Registrations to approve** queue and its since-last-visit briefing include these pending existing-profile match requests, and recent rows open `/workspace/registrations?matches=1&match={id}`. Notifications from this workflow never return the user to the dashboard as a catch-all destination.

**Security / operational constraints:** Managed SMTP must be configured and healthy to actually deliver either verification or first-login emails. The first-time linking action intentionally fails closed with `TRANSACTIONS_REQUIRED` if MongoDB lacks replica-set/transaction support; a failed action must not silently link a login to another customer's profile. All web responses about possible duplicates remain generic to reduce unauthenticated customer enumeration. Existing established accounts and their financial histories are unchanged.

**New acceptance checks:** test normalized email and VAT matches against existing and legacy records; verify no duplicate wallet/customer creation; verify unknown emails are never confirmed by the public resend endpoint; test verification expiry/replay, administrator identity confirmation and unique target selection, invitation outbox retry and 48-hour expiry, first-login password activation, nonactive-account login denial, invitation resend, limited-staff isolation and exact match-approval deep links. Current Actions still fails at workflow startup; this source branch remains a draft until tests run and pass.


### Existing email, VAT/VIES and first-login hardening

The public signup checks for existing **portal users** using a case-insensitive email comparison and checks existing **CRM customers and customer contacts** by normalized email and normalized business VAT. It deliberately detects inactive, onboarding-pending and previously rejected records as possible duplicates too; the administrator must resolve those states before approving access. Public responses disclose **no existing customer name, ID, account status or invoice information** and never create a second customer/wallet on a match. The registration page offers sign-in, account recovery, first-login and email-verification options.

An approved `pending_activation` portal user with `account_setup_pending=True`, no previously established login and no recent invitation may receive an **automatic** first-login email upon another public registration attempt at the same address. A 30-minute conditional database gate prevents repeated registration from invalidating an already recent link. Existing active logins never have their passwords replaced or an invitation minted through this route. An email-outbox insertion failure clears the new token for a safe retry. This is a re-invitation to an **already approved** account, not automatic approval of a VAT/email match.

On first-login completion, the one-use token must match the exact pending-activation user and the account's review state must not be pending/rejected/linked; activation atomically stores the applicant's own password hash, marks the verified mailbox as verified and consumes the invitation. The emailed link has a 48-hour expiry. It never changes the customer's relationship, wallet, orders or entitlements. Invite resend and the email-delivery worker use the same review gate. Any existing login with different email capitalisation also blocks staff from creating a second login during CRM matching.

**Operational acceptance before merge:** Test email, VAT, customer-contact, inactive and pending profile matches; first-login automatic retry/cooldown; approval and inbox delivery under working SMTP; an email-worker failure; invitation expiration and replay; mixed-case email collision; the admin's exact match-notification deep link; and first-login login/logout on both desktop and mobile. GitHub Actions must execute the tests successfully before promotion.

## Integration note
The older alternate registration/matching and sign-in flow in this branch is superseded by merged PR #43. Dashboard registration counts use only unexpired pending `customer_registration_requests`; exact review links point to `/workspace/registrations/:id`. Notification detail is restricted to the existing authorized feed projection; no new customer data is exposed. Staff notification policy hardening in #37 remains separate. The former invite/account changes are intentionally not reapplied.
