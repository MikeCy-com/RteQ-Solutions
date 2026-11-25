# Invitation-based activation for existing customer records

## Purpose
A customer may already exist in CRM / Customer 360° (imported or created by staff), with purchases, tools, licences, invoices, balance history and contacts, but have **no portal login**. The new invitation workflow attaches a customer-only login to the **existing customer ID** and contact. It never creates a second customer or wallet.

## Staff workflow
1. Open Workspace → Customers → [customer] → Business → Contacts. Ensure the customer is **active**, classified Individual/Business, has portal access enabled, and the contact has a valid personal email. Ensure the contact has at least `customer.read` in `portal_permissions` before inviting: this is required for a usable Customer 360° portal, and remaining permissions control which domains they can access.
2. Under **Customer portal invitations**, select the existing contact and press **Send invitation**.
3. This is available only after the existing managed SMTP configuration has been tested/enabled under System Settings. If email is not ready, the button remains disabled; no insecure secret link is generated for staff.
4. The server enqueues a single-use, 48-hour invitation bound to customer ID, contact ID and email. The email worker revalidates the binding before sending.
5. The staff UI shows queued/sent/activated/revoked/expired status. **Revoke** invalidates a pending invitation. Sending again replaces the old pending token, cancels pending old email jobs and removes their encrypted bearer material; links already sent are immediately invalidated.
6. Staff may not select an arbitrary destination email; the invitation goes only to the stored contact address. Staff still use the existing audited `customer.settings.write` permission and mandatory MFA.

## Recipient workflow
The email link uses `https://.../customer-invitation#token=...`: the token is in a URL fragment rather than HTTP request path/query (so it does not enter server request logs or Referer URLs). The activation page removes the fragment from browser history after loading.
- **First account:** provide exact invited email, name, strong password (12+ chars), confirmation; the backend creates one customer-only user, marks the email verified based on delivery of the mailbox invitation, and links it atomically to the existing contact/customer. Sign in normally.
- **Already have an RTEQ customer login:** choose the existing-account option, submit the current password and invited email. An existing active, verified, non-MFA customer account of compatible account type is reused. Its original memberships and user ID remain unchanged. Active sessions are invalidated via a security-version increment. Staff/admin/dealer identities and accounts with existing MFA or conflicting types require separate security review; never auto-convert them.
- Replays, expired/revoked invitations, changed contact email, deleted contact, suspended/disabled customer and contact already linked to another user are rejected.

## Data and security
- Collection: `customer_portal_invites` (indexed, unique pending invite per customer/contact). No plaintext token in DB or API responses; only HMAC digest in invitation and separately Fernet-encrypted token in existing managed `account_email_outbox` until delivery/expiry.
- `POST /api/v1/customers/{cid}/360/invitations` and listing/revoke require staff authentication, verified MFA, `customer.settings.write` and customer scope checks; request only accepts `contact_id`. Limits apply per staff/contact.
- `POST /api/v1/auth/customer-invitations/accept` is public, token-bound, IP- and token-rate-limited, and requires MongoDB transactions. A token is atomically consumed with user + customer-contact linkage. Fail closed if transactions are unavailable. The customer and finance records are never inserted/modified.
- Existing `customer_scope`, `customer_contacts.portal_permissions`, `portal_enabled` and normal RTEQ login/session controls remain authoritative.
- Registration now rejects an address already owned by an existing customer or customer contact; the user must request staff invitation rather than create an accidental duplicate.

## Release acceptance
- CI unit tests: invite eligibility, expiry/revocation, no token leakage, bilingual email content and input validation.
- CI disposable MongoDB replica-set tests: real first-time activation, no duplicate customers or wallets, replay rejection, revoked/changed contact rejection, and linking existing verified customer login without a second user.
- Staging manual: with an authorized test contact and consented test inbox, enable managed SMTP in staging; send invitation; verify EN/EL email, access page, 48h expiry, second-use rejection, CRM contact role scoping, logout/login and reset path. Verify that disabled portal / wrong email / stale invite do not link. Confirm MFA for staff and normal customer authentication, plus backup and rollback.
- No invitations are emailed until staff actively send them with managed SMTP configured; no production messaging is activated by this PR. Do not deploy without SMTP staging, independent review, backups and rollback.

Known limitation: company contacts that do not yet exist in `customer_contacts` must be added by staff before inviting. Highly privileged existing identities are intentionally not linked through this self-service process.

## Audit and permissions review

Activation transaction commits the user/contact membership and the acceptance audit record together; an audit write failure rolls back the linkage. A revoked or superseded invitation clears its token digest and cancels non-inflight email-outbox entries. Messages already being handed to an SMTP provider might still arrive after revocation, but such tokens cannot be redeemed. The Customer 360° panel displays eligibility blockers for disabled, unclassified or pending customers, and for contacts lacking the minimum `customer.read` permission. These are UX checks only; the backend enforces the same requirements.
