# Security incident response

This runbook covers session containment and the currently implemented AI provider key replacement workflow. Operations should record each exercise in the security incident log and schedule recurring exercises under the approved operations calendar.

## Revoke active sessions

1. Assign an incident owner, record the incident reference, preserve relevant audit and application logs, and identify the affected users and systems.
2. A Super Admin signs in with verified staff MFA and opens **Administration → Security → Revoke all active sessions**.
3. Enter the incident reference and confirm. The backend revokes every unexpired web and mobile session, including the administrator's current session, and writes `security.emergency_sessions_revoked` to the audit trail with the reason and count. All users must authenticate again.
4. The administrator returns to sign-in. If an account is compromised, disable it under **Administration → People & access**; changing account status also revokes that account's sessions.
5. Preserve the audit entry and relevant request IDs. Review affected customer data and financial activity, contain the source at the edge when appropriate, then document recovery and corrective actions.

The authenticated API operation is `POST /api/v1/admin/security/emergency-revoke-sessions`. It requires `users.write`, the Super Admin role, a verified staff MFA session, and a reason of at least five characters. The active-session query includes web and mobile sessions and excludes already revoked or expired records.

## Replace an AI provider key

For an exposed AI provider key, revoke it with the provider immediately, then configure a replacement through **Administration → Integrations → AI provider settings**. Provider configuration changes require Super Admin AI access, settings permission, and step-up authentication. The backend stores the key encrypted, never returns it in the settings response, marks the provider unvalidated and, if it is the active provider, disables generation until the replacement is validated and the gateway is explicitly re-enabled. Confirm successful validation, review the corresponding audit events, and verify generation with an approved test prompt.

Other deployment secrets must be rotated in the deployment's managed secret store and the service restarted or redeployed as required by the hosting platform. Do not put secret values in incident notes, audit reasons, source control, or support messages. The application does not yet provide a general integration-key rotation console for every provider.

## Exercise and remaining controls

Run the automated emergency-revocation tests and a staging exercise with test accounts. Verify the active web and mobile sessions stop authorizing requests, the initiating session returns to sign-in, and the audit entry contains the incident reference and count without credentials. Verify the AI replacement flow using a non-production provider key. Record the date, owner, results, and follow-up work.

Security log retention periods, independent tamper protection, provider-specific secret inventory, and a recorded periodic exercise remain operational requirements; they are not configured by this change.
