# Security release gates — 25 November 2026

## Scope and evidence

Both repository Compose profiles already omit service port publication. MongoDB and its initialization job use an internal network, the API connects with a database-scoped readWrite account, and the application services run as non-root. The reverse proxy and host firewall are outside these Compose files. These are source observations, not evidence of the deployed VPS configuration.

This branch explicitly disables Traefik discovery for database, init and source-fetch services, removes Linux capabilities from non-root API/frontend containers, prevents privilege escalation and disables the public OpenAPI schema endpoint. Disabling schema discovery is defense in depth, not authorization. Do not apply these container restrictions to the MongoDB initialization entrypoint without verifying its required ownership changes.

## Registration and activation — release-blocking gap

The current registration handler (including invitation PR #35) immediately creates active customer/user records and issues a session. Pending business approval is not a universal registration gate. The invitation branch already checks some duplicate email/contact/VAT records and supports staff-issued single-use expiring links, but public duplicate responses reveal record existence. Do not release the approval requirement as complete.

Required follow-up (separate integration change, with #35):
- Public submission returns the same acknowledgement/status whether a plausible account match exists or not; rate limit, validate and bound inputs. Avoid response timing and delivery differences that expose CRM membership.
- Store a pending request, not an active identity, wallet or session. Verify mailbox control before activation; do not treat VAT, VIES or name matches as identity proof. No automatic merging of ambiguous contacts, shared company email, or existing privileged identities.
- Permission-scoped staff review and dashboard notification deep link. Explicit approve/link/reject with audit, revalidate normalized email/VAT and record state, prevent cross-customer link and duplicate requests with transaction/unique-index safeguards.
- Reuse #35's transactional, recipient-bound, hashed, expiring one-use invitation and encrypted outbox; resend invalidates previous credentials, retries are bounded, disabled SMTP is visible to staff. Do not return links in public/staff responses or log tokens. New account creation and contact linking must be atomic and fail closed, preserving existing wallet, tools and history.
- Existing verified login uses normal sign-in/reset and explicit linking only with appropriate authorization; never overwrite passwords or broaden roles as part of matching.
- Verify web/mobile login, API sessions, password reset, MFA, replays, concurrency, role/customer isolation, changed addresses, suspended accounts, invalid/expired tokens, and no pre-approval access. Test with authorized test inboxes, no real customer emails.

## Hostinger staging and production acceptance

- Inspect actual Docker port bindings, running containers, host listeners, IPv4/IPv6 firewalls and reverse-proxy config. Permit public HTTPS and HTTP redirect/ACME only where necessary; restrict administrative SSH to approved IPs or VPN. No public MongoDB, API/container frontend, management UI, Docker socket or staging port. Verify externally from an authorized network; Docker published ports can bypass some host firewall policies.
- Verify proxy exposes only explicitly labeled routes, trusted forwarded-header source is restricted to the actual proxy, and TLS, security headers, origin/CSRF checks and request limits work. Do not blindly change proxy allowlists before confirming topology.
- Render both Compose profiles with dummy secrets, run structural regression tests, start staging, verify application health, email worker, file transfers, scanner, and browser routes. Do not print resolved real secrets.
- Review MongoDB users/roles, key/credential separation, backup encryption, off-host retention, and restore to an isolated environment. Confirm disk encryption and backup access restrictions; rotate credentials on a controlled schedule or after exposure.
- Require MFA for privileged roles, review dealer/customer authorization and object ownership for every sensitive endpoint, revoke dormant sessions, test financial/file/order integrity and cross-account denial.
- Enforce protected branches, reviewed changes, working CI, dependency/container scanning and secret scanning; pin reproducible deployment images and dependencies in a follow-up. Maintain alerting for auth failures, suspicious access, privileged changes, delivery failures and backups.
- No production deployment, firewall edits, database migration, credential rotation or live SMTP sending in this branch. CI issue #38 and staging acceptance remain release blockers. No system can be guaranteed hacker-proof.
