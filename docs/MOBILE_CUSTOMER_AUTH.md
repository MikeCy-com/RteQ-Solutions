# Customer and dealer mobile authentication

The API supports native mobile clients for customer and dealer accounts. Staff roles cannot obtain or use mobile bearer sessions. Mobile authentication uses the same active-account, customer-portal access, MFA, and security-version checks as the web portal.

## Sign-in

Send credentials to `POST /api/v1/auth/mobile/login`:

```json
{
  "email": "customer@example.com",
  "password": "..."
}
```

An account without MFA receives a short-lived bearer session. An account with MFA receives a challenge instead:

```json
{
  "mfa_required": true,
  "challenge": "...",
  "enrollment": false,
  "remember_device_allowed": true,
  "recovery_available": true
}
```

Complete the challenge at `POST /api/v1/auth/mobile/mfa` with the challenge and a TOTP or unused recovery code. The response contains a bearer access token and expiry. Recovery codes are shown only when MFA enrollment creates them. Store them securely.

The access token expires after 30 minutes and is also rejected after 15 minutes of inactivity. There is no refresh token. The client should ask the user to sign in again after expiry. Send the token as `Authorization: Bearer <access_token>` on API requests. Store it in the platform's secure credential store; do not log it or place it in URLs.

Responses containing tokens or MFA challenges are marked `Cache-Control: no-store`. Mobile tokens are stored only as hashes in the session collection, have a `client_type` of `mobile`, and cannot authenticate through the browser session cookie.

## Trusted device opt-in

During mobile MFA, the user may opt to remember the device for 30, 60, or 90 days when the configured customer/dealer trusted-device policy allows it. The MFA response returns a one-time `trusted_device_token`; the client must store it in the platform's secure credential store. On a later sign-in, send it as `trusted_device_token` with the password to the mobile login endpoint. The server stores only its hash, and it is separate from browser trusted-device cookies. A recovery code cannot be used to enroll a trusted device.

## Session controls

- `GET /api/v1/auth/mobile/me` returns the current user's safe profile.
- `GET /api/v1/auth/mobile/sessions` lists the user's active mobile sessions without token material.
- `DELETE /api/v1/auth/mobile/sessions/{session_id}` revokes that user's selected mobile session.
- `POST /api/v1/auth/mobile/logout` revokes the current mobile session.

Password changes, account security changes, account deactivation, trusted-device revocation, and explicit session revocation continue to invalidate affected mobile sessions.
