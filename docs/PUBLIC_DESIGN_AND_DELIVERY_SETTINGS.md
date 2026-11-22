# Public design consistency and managed delivery providers

## Website typography and layout

The public layout applies the existing CMS Design Studio theme tokens consistently to all public H1–H6 headings and body text. It unifies heading and body font *families* and reuses the existing content width, responsive gutters, section-spacing and accent variables across homepage, event, blog and other pages. It intentionally **does not change existing font sizes** or responsive heading-size rules. The site typography is still managed through **Website CMS → Design**, including the existing heading and body font choices.

Review home, blog/article, event detail, event registration, product and category pages at desktop/tablet/mobile before deploying. Retain image layouts, brand graphics, responsive breakpoints, and existing hero text hierarchy.

## SMTP and Twilio settings from the back end

Administrator UI: **Settings → Integrations → SMTP & Twilio**. Requires `settings.write`, administrator role, verified MFA session, and password+MFA step-up for mutations/tests.

### SMTP

1. Enter public SMTP hostname, secure port (465 SSL or 587/2525 STARTTLS), sender, username and password, and save.
2. The password is encrypted with the existing server-side encryption key and never returned from any read API.
3. Use **Verify connection** to test DNS-public-only host routing, TLS and SMTP authentication without sending an email.
4. Use **Send test email to my account** to deliver a test to your *own verified administrator email address*. Event sending cannot be enabled without both tests.
5. After controlled staging/browser review, enable **Event registration emails** in the same settings. This toggles the event-policy database flag. The delivery worker rechecks actual registration and session details immediately before each send.
6. Any change to SMTP settings resets verification and disables event sending until re-verified. The prior VPS configuration remains supported as legacy fallback for account notifications.

Deployment safety: Docker Compose now defaults `EVENT_AUTOMATION_EMAIL_ENABLED=managed`. This enables **only** the administrator-controlled policy, whose database state defaults OFF. Set `EVENT_AUTOMATION_EMAIL_ENABLED=0` in the VPS environment for an immediate external hard stop. Do not store provider credentials in environment files in source control.

### Twilio

1. Enter Twilio Account SID (AC…), E.164 sender number or Messaging Service SID, and Auth Token.
2. Save securely; secrets remain encrypted. **Verify account** checks Twilio's official Account API without sending any messages.
3. SMS sending is **not activated**, even after verification. Build verified phone consent, unsubscribe/opt-out support, carrier restrictions, SMS template approvals and opt-in audit trail before any production dispatch. No fake contacts are generated or included in marketing audiences.

### Security & verification

- No provider password or token is returned by the API or logged in audit entries.
- Settings use revision-aware updates, staff MFA, step-up password verification, and rate-limited provider verification/test delivery.
- SMTP hostname must be a publicly routable DNS name; TLS is required. The server checks for private/nonpublic DNS results before performing a test connection.
- Twilio API address is fixed to `api.twilio.com` and account verification is read-only.
- Never use marketing-interest checkboxes as verified double opt-in. Promotional emails and SMS remain disabled pending explicit consent and unsubscribe workflows.
- Both initial provider configuration and changed secrets must be re-verified before enabling event messages.

**Release gate:** Green CI is necessary but not sufficient. Test SMTP/Twilio integration using controlled staging credentials and authorized inboxes, confirm correct name/event/location/time personalization, verify cancellation behavior, and test the external hard-stop. Production is not deployed or enabled by this PR.
