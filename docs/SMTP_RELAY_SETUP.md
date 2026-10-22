# Transactional SMTP relay

RTEQ uses a server-side SMTP relay for account email verification, password reset and opt-in transactional customer portal notices. Configure these values in the backend deployment environment, using the platform's secret store for credentials:

| Variable | Required | Purpose |
| --- | --- | --- |
| `SMTP_HOST` | Yes | Relay hostname |
| `SMTP_PORT` | Yes | Relay port; defaults to `587` |
| `SMTP_SECURITY` | Yes | `starttls` for port 587 (default) or `ssl` for implicit TLS, commonly port 465 |
| `SMTP_FROM` | Yes | Verified sender address, optionally with a display name |
| `SMTP_USER` | Optional | Relay username; must be supplied together with a password |
| `SMTP_PASSWORD` | Optional | Relay password; never commit or paste it into chat |
| `PUBLIC_APP_URL` | Yes for deployment | Public frontend origin used to create verification/reset links; for example `https://rteqsolutions.com` |

SMTP connections require TLS with certificate validation. Plaintext SMTP is not supported. Public account-action links require HTTPS; HTTP is accepted only for local loopback development. Authentication is used when both relay credentials are supplied; a trusted network relay may omit both. The configured sender and relay must permit the application to send transactional mail.

The public account endpoints use generic password-reset request responses. Reset and verification tokens contain 256 bits of randomness, are stored only as SHA-256 digests on users and are consumed once. The mail outbox temporarily stores account-action tokens encrypted with the application's Fernet key; a leased worker retries relay failures with bounded exponential backoff and removes ciphertext when a job completes or expires. Portal notices use the same durable worker and send generic links without order or license details. Delivery requires active portal access, a verified email address, the customer-level notification setting, the linked contact's transactional-email preference when a contact exists, and per-user email opt-in. Action links expire after 30 minutes. Tokens are placed in URL fragments so browsers do not send them in HTTP requests or referrer headers before the user submits the action.

`GET /api/v1/admin/capabilities` reports `email: true` only when the relay and public app URL configuration are valid. The profile verification control is disabled if delivery is not configured. Marketing campaign publication remains separately gated; configuring transactional mail does not enable bulk campaign delivery.

## Deployment check

After adding settings in the deployment secret store, restart the backend and confirm the authenticated capabilities response reports email delivery available. Then use a controlled account to verify a delivered email, one-time link consumption, expiry, password reset and sign-out of existing sessions. SMTP credentials and live delivery cannot be validated in this source checkout without the deployment's relay settings.
