# RTEQ OS — Imported customer portal invitations and software distribution

## Why this exists

Previously, CRM customers imported from Excel were deliberately stored with `portal_enabled=false`, `mobile_enabled=false`, and `notification_email=false`. The public self-registration flow creates a **new customer ID**, so existing imported businesses must **not** use normal Register: their tools, licences, wallet, documents, tickets, invoices, history, and contact data would be tied to the original customer ID, not the new one.

This feature adds invitation-based login creation for the **existing CRM customer ID**. No CRM customer or wallet is created when accepting an invitation. The customer's original `customer_type` and any import provenance remain unchanged.

## Where to manage invitations

1. In **CRM → Customers**, find a company and click **Invite** in the Actions column. This opens the corresponding **Customer 360 → Settings** page, containing the **Customer portal invitations** panel.
2. Choose either the customer's main email address or a contact email that actually belongs to that same customer.
3. Select **Send by email**. Each customer gets a cryptographically random, unique link in a bilingual transactional email, expiring after the configured period (default **72 hours**) and valid only once.
4. If SMTP is not available, a **Super Admin** can instead choose **Generate manual link**, copy the one-time URL, and communicate it using a trusted channel. This link is displayed only once to the Super Admin and its revelation is audited; never paste it into a public chat or ticket.
5. The recipient follows the secure link, reviews the company name, and sets their own **display name and private password**. **Their verified email address is the login username.** The new user is linked to `customer_ids=[existing_customer_id]` and `organization_id=existing_customer_id`. There is no duplicate CRM company, customer, wallet or licence record.
6. The imported customer's disabled portal flag is changed to enabled **only inside the successful acceptance transaction**. The imported customer's mobile flag remains unchanged.
7. In Customer 360, review the sent/pending/accepted/revoked invitation history. Pending links can be revoked or reissued; reissuing invalidates the previous pending link to that same email.

In **CRM → Customers**, Super Admin/Admin can also select **up to 25** customers from the current filtered page and choose **Invite selected**, review a confirmation, and queue unique email invitations. Each record has a separate success or skipped result. If an imported CRM email is missing, invalid, duplicated with an existing user, or otherwise ineligible, it is skipped for manual reconciliation; emails are never invented and accounts are never merged based solely on an email match.

> **Strong safety rule:** A customer whose email already belongs to an existing portal user must be reviewed and linked by an authorized administrator through a separate procedure. This invitation process never silently attaches one login to a different organization's customer data.

## Invitation policy and readiness

**Administration → Integrations → Customer invitations**

- Enabled / paused
- One-time link expiration: 24–168 hours (default 72)
- Maximum bulk invitation size: 1–25 (default 25)
- SMTP relay readiness
- Only **Super Admin** can modify policy; Admin can invite and revoke.

The existing backend account email worker processes `portal_invite` jobs using an encrypted token, retries and delivery status. It stores only a digest on the invitation record and redacts token values from history. Email is operational, **not marketing**, but each recipient address and ownership must be verified before sending. For a high-volume batch of 400+ imported customers, use a single company as a test, verify the full journey including access to its original tools/licenses, then incrementally send additional 25-recipient batches after checking the email and business association for each batch. No automatic bulk sending runs during deployment.

**Precondition:** Configure SMTP credentials, valid `PUBLIC_APP_URL` and HTTPS on the production VPS. If SMTP is not configured, only individually reviewed **Super Admin manual links** are possible. Do not send manual invitation links through an insecure/public channel.

## POS and technician installation

**Administration → Integrations → App downloads** is the central directory, with separate release entries:

- **RTEQ POS — Windows**. A Windows Electron shell exists in `desktop/pos-shell/`, with NSIS packaging and signing safeguards. There is **no verified signed production installer** in the repository. No working downloadable binary is claimed.
- **Technician App — Android**. The current `mobile/` repository is a customer portal app; a tested technician release must be built, signed and verified separately.
- **Technician App — iOS**. An approved App Store/TestFlight or other verified distribution URL is not configured.

Each release has a status (Unavailable / Testing / Released), version, HTTPS download link, signature confirmation, device-test confirmation and bilingual release notes. Default is **Unavailable**. Only a **Super Admin** may publish release data; `Released` requires all fields, HTTPS URL on an RTEQ-approved host (or official GitHub release), signing and device verification. The system does not build an executable or cryptographically verify a provided binary on its own. Don't paste an arbitrary Dropbox/Drive URL or invent one.

**Administration → Integrations → Point of Sale** also has an **Install RTEQ POS on Windows** shortcut to the release settings page. This is a *navigation link* until a signed production installer has been independently published. POS checkout and statutory receipt production remain separately gated and should not be characterized as enabled merely because the shell installs.

## Permissions, audit, safety

- Invitations and lists: `customer.settings.write` + trusted `admin/super_admin` role, not ordinary customer users.
- Manual link reveal and invitation policy updates: **Super Admin** only.
- Public invitation preview/accept: rate-limited, valid hashed token, status pending, expiration in future; CSRF is not needed for a first-time unauthenticated account claim, while HTTPS is required by the browser UI.
- Claim runs within a MongoDB transaction; rechecks matching email, contact, customer status, token validity and preexisting user account. On success it creates one portal **user** and a scoped contact link, enables imported portal access and atomically marks token accepted; no customer data is rewritten.
- Passwords use the existing Argon2 hashing and policy, with the email considered verified by possession of the one-time invitation delivered to it.
- Normal /register refuses to create a new customer when the email belongs to an existing imported CRM customer.
- Existing contact portal permissions are preserved; new links get limited read permissions without finance access by default. Account-type privileges and business approval stay under existing authorization rules.
- Every invitation issuance, link reveal, revoke and accept has an audit event; raw invitation tokens are never stored on the invitation record.
- Software release editing: Super Admin + `settings.write`; release status and approved URL visible only to authorized staff.

## Deployment checks

GitHub CI runs frontend tests/build and backend unit plus isolated Mongo transaction tests. The branch merge alone is not a production deployment or a claim that SMTP or installers are working. After deploying updated source:

1. Verify the main site over HTTPS (both apex and www), authenticated CRM and `/auth/invitations/preview` endpoints.
2. Invite one verified imported business; inspect the email/manual link and claim it using a fresh browser profile.
3. Verify the claimed user sees the **existing** customer ID, tools, licences and history and no duplicate customer/wallet appeared.
4. Reopening the consumed link must fail. Check reissuing/revoking a pending link and use a stale email to verify it is blocked.
5. Check that customer-only users cannot invite, create manual links or edit app-release settings.
6. Validate approved software release links in a testing environment **before** marking Released. Confirm installers are genuinely available, signed and suitable for actual hardware.
7. Then migrate larger batches after verifying contact ownership and duplicates. No invitations are sent automatically on deploy.
