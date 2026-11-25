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
