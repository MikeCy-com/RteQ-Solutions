# RTEQ event registration and CRM leads

## Scope

Public, published events receive a stable registration path, `/events/{slug}/register` (Greek: `/el/events/{slug}/register`). The CMS stores the same path automatically and the public event page exposes it.

Administrators configure zero or more event sessions. With no explicit sessions, the event's standard start/end and venue become one default session. With multiple sessions, the public form provides the location/time selector. Each session can set a capacity (zero = unlimited).

Registrant data: full name, email, phone, optional business name, selected session, explicit registration privacy acknowledgement, and a separate *optional* marketing-interest checkbox.

## Contact history

The `crm_contacts` collection holds pre-customer contact IDs. Interactions remain in their original source records and gain `crm_activities` timeline references. Current ingest sources:

- Event registrations
- Website chat starts
- Website contact enquiries
- Public appointment requests
- Staff notes, lead qualification, follow-ups and Sales opportunity creation

One normalized email matches a CRM contact. Phone-only chat contacts are not automatically merged into email-based records; staff should review uncertain duplicate identities rather than incorrectly combining personal data.

`crm_contacts.customer_id` links the contact to an existing or newly created customer. Conversion does not replace the CRM ID, registrations or activities. New customer creation delegates to the existing CRM customer creation service and its onboarding flow.

## API

Public (no login):

- `GET /api/v1/public/events/{slug}/registration`
- `POST /api/v1/public/events/{slug}/registration`
- `POST /api/v1/public/appointment-requests`

Authenticated staff, permission-scoped:

- `GET /api/v1/crm/leads`
- `GET /api/v1/crm/leads/{id}`
- `PATCH /api/v1/crm/leads/{id}`
- `POST /api/v1/crm/leads/{id}/notes`
- `POST /api/v1/crm/leads/{id}/follow-ups`
- `POST /api/v1/crm/leads/{id}/marketing-consent` (withdraw only)
- `POST /api/v1/crm/leads/{id}/convert` (link existing customer)
- `POST /api/v1/crm/leads/{id}/create-customer`
- `POST /api/v1/crm/leads/{id}/opportunity` (existing Sales pipeline)
- `PATCH /api/v1/crm/appointment-requests/{id}`
- `GET /api/v1/cms/events/{id}/registrations`
- `PATCH /api/v1/cms/event-registrations/{registration_id}`

## Security and marketing

Public registration endpoints are rate-limited and validate published event status and session selection server-side. Registrations use a unique event/email index and a capacity counter guarded by atomic MongoDB updates. Cancelled registrations release tracked capacity.

Marketing interest is **not** proof of email ownership. It is saved as `marketing_opt_in_pending`, never automatically treated as confirmed marketing consent. Staff can remove marketing consent; a separate verified double opt-in workflow is still required before sending unsolicited promotional email.

Sales managers and administrators can review and assign leads. Sales representatives see only leads assigned to them. Customer creation and conversion require customer-write permissions. Event rosters require CMS permissions.

## Remaining before production rollout

1. Email delivery for event registration confirmations and double opt-in verification; link expirations and unsubscribe endpoint.
2. Contact merge/review tooling for ambiguous identities, CRM historical backfill and consistency repair.
3. Direct targeted campaign/offer delivery integration and audit of marketing consent/retention obligations.
4. Security review for public abuse prevention and capacity/payment policies as applicable.
5. End-to-end browser checks in staging and deployment/rollback verification.

## Verification

The CI suite executes backend contract tests, frontend tests/build, mobile/desktop checks and disposable MongoDB integration tests for capacity races, duplicate submissions and cancellations. All feature work is in draft PR #20 until required checks and review are complete.
