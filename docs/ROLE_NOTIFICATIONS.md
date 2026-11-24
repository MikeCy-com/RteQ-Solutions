# RTEQ OS — role-aware notifications

## Scope

All notification decisions are made on the server. A notification recipient is
**not automatically authorized to view a resource** just because they were
assigned to an event when it happened. The inbox, read actions and optional
email delivery recheck the user's current roles, effective permissions,
assignment/customer scope and preferences. Disabled users and revoked access
lose visibility; no notification is a shortcut around the underlying API
authorization.

Existing customer/dealer messages, file orders, shipment updates, license
expiry and support reply notices remain scoped to their own approved customer
accounts. Their web portal header now contains a notification bell. Existing
mobile portal notifications, mobile push opt-in and customer transactional
email flows are retained.

All staff roles get a shared RTEQ OS header bell and a preference editor in
**Profile → Personal details**. Each user sees only categories allowed by
the intersection of their role (including validated custom role scope
profiles) and their current permissions; a user cannot toggle a category for
another role. Super-admin and admin users may receive more than one category,
but still only if the corresponding capability is allowed.

## Staff notification recipient matrix

| Notification area | Eligible staff roles (subject to permissions) | Assignment and scope |
|---|---|---|
| Support tickets and replies | Customer support, assigned technician, permitted administrators | Only the assigned technician receives technician-specific notices; a former assignee loses access |
| Tuning orders and file-service decisions | Tuning manager, assigned technician, customer support for allowed order activity, permitted administrators | Technicians only see assigned work; customer scope is checked |
| Website chat and automotive key quotations | Customer support, Sales manager, Sales representative, permitted administrators | Chat access requires the communications capability |
| Sales opportunities | Sales manager, current opportunity owner, permitted administrators | Individual reps receive only their own opportunities; reassignment revokes old-owner access |
| Shop and returns | Commerce/Shop managers, Sales managers, staff with permitted commerce capability | Return requests are not broadcast to every sales representative |
| Product catalogue and inventory | Catalogue team, shop staff with relevant capabilities, permitted administrators | Commerce permissions checked on every read |
| Invoices, payments, wallet requests, finance exceptions | Finance team, finance managers, authorized read-only accountants, tuning managers for wallet-only tasks, super-admin with finance capability | Finance-read or wallet-read customer scopes enforced; no request payload included |
| CRM, customer records, tools and licenses | Customer support and authorized administrators | Customer read scope re-evaluated |
| Remote technical sessions | Support personnel, assigned technicians, permitted administrators | Live assignment and remote/support permissions checked |
| Website content and marketing | Marketing/content staff and permitted administrators | CMS/marketing/knowledge capability checked |
| AI and knowledge oversight | Authorized AI managers and administrators | AI review permission required |
| Security and operations | Authorized administrators/super-admins; audit/report domains to specifically authorized auditors | Mandatory **in-app**, cannot be muted; verified staff MFA required for viewing |

Custom roles inherit the **specific validated scope profile**, never arbitrary
permissions taken from their display name. Staff category opt-outs cannot
override an access denial or add new capabilities.

## Channels and preferences

- **In-app (web):** Default on. A staff member may disable optional work
  categories. Critical security/operations alerts continue to be shown to
  authorized MFA-verified administrators. Staff can filter unread notices,
  open the permitted workflow and mark a single visible notice or all visible
  notices as read.
- **Staff email:** Explicit per-user opt-in. Requires a verified email address
  and configured email delivery. A durable account email outbox stores a
  generic notification job with no customer name, message, file content,
  payment details or protected URL. Immediately before send, RTEQ rechecks
  permissions, assignment, preferences and unread status. Role revocation,
  opt-out or prior read cancels delivery. A configured SMTP service does not
  guarantee real email delivery; the integration must be tested in staging.
- **Customer/dealer web:** Their own portal bell and per-user mark-as-read,
  with bulk read restricted to the authenticated user's currently authorized
  active customer memberships.
- **Customer mobile:** Existing portal mobile in-app and opt-in push behavior
  is unchanged. Staff mobile push is **not** activated as part of this change
  and must undergo separate mobile-device token and permissions testing.

## Producer and reliability model

Existing sources include customer support tickets, file/tuning workflows,
customer records and licenses, catalogue publication, public website chat,
key quotations and operational alerts.

This change also wires **sales opportunity creation/reassignment/stage changes**,
**invoice drafts**, **finance expense drafts**, **wallet funding requests**,
**payment verification requests**, and **customer Shop returns** to the staff
event dispatcher. A record of work is saved before its notification is
attempted. Outbox-dispatched events are leased, deduplicated by source event
and retried; emailed staff notices use a unique delivery key per event and
recipient.

For legacy workflows with no shared business transaction, the notification
enqueue runs **best effort** after the business action commits: an event
enqueue failure is logged without turning an already-successful sale into a
500 and risking a duplicate action. Such rare failures will need a separate
reconciliation operation for guaranteed recovery; this is not a guarantee
of exactly-once notification delivery.

Never use a notification email or bell message as authorization to access an
order, customer, payment, protected asset or chat. The destination API checks
access independently.

## Backend API

- `GET /api/v1/staff/event-notifications`: sanitized current staff feed and unread count.
- `POST /api/v1/staff/event-notifications/{id}/read`: mark a currently visible/authorized notice.
- `POST /api/v1/staff/event-notifications/read-all`: mark only currently authorized visible notices; rate-limited.
- `GET/PATCH /api/v1/staff/event-notifications/preferences`: allowed staff categories only.
- `PATCH /api/v1/auth/profile/notifications`: self-service in-app/email/push master preferences.
- `GET /api/v1/portal/notifications`: own authorized customer/dealer notifications.
- `POST /api/v1/portal/notifications/read-all`: scoped customer/dealer bulk read.
- Existing `/customers/{cid}/360/notifications/{id}/read`, mobile and push APIs are retained.

Only server-resolved, authenticated staff accounts can access staff feeds.
Customer/dealer endpoints reject staff sessions and vice versa. Headers use
bilingual English/Greek labels, with mobile-friendly dropdown layouts.

## Acceptance before production

1. Run full backend notification, custom roles, portal isolation and staff
   email tests, and all frontend bell and preference tests in CI.
2. In staging, log in as: super admin, admin, finance manager, finance
   accountant/read-only accountant, sales manager, sales rep, assigned and
   unassigned technician, tuning manager, customer support, catalogue manager,
   marketing specialist, auditor and a custom scope-restricted role. Confirm
   that each sees only the correct notice categories and work assignments.
3. Change roles, deny a permission, reassign a ticket/opportunity and remove
   customer access while an unread notice exists. The old recipient must
   lose both inbox and read/open access.
4. Exercise SMTP opt-in, opt-out, invalid email, late role revocation, retry
   recovery and stale queued notices; verify emails never include private data.
5. Test multiple customer organizations, dealer account links and mobile push
   preferences against cross-customer leakage.
6. Confirm that security/operational alerts stay available to the proper
   MFA-verified administrators despite optional in-app category preferences.
7. Verify staff-outbox recovery and reconcile any best-effort event enqueue
   failures. Add further domain-specific event producers only where the
   corresponding business action and permissions are approved.
8. Inspect public web and admin mobile layouts and test logout/account switch,
   long notification lists, slow networks and keyboard navigation.

**Status:** On the draft development PR #37. CI execution, deployment,
merging and live delivery tests are deferred. No production notifications
are being activated by these commits alone.
