# Customer onboarding and self-service profiles

Updated 2026-10-03 (workspace UTC). This milestone addresses customer creation and authenticated profile management, not the outstanding platform launch gates.

## Requested behavior

The user reported being unable to add a customer and requested a choice popup: **Add via VIES automatically** above **Add manually**. They selected EU country + VAT → review returned details → complete missing information before saving, with explicitly unverified manual fallback when VIES is unavailable.

The user also requested editing their super-admin profile and clarified that self-service applies to **every role**. Sensitive changes require the current password plus a fresh authenticator code whenever MFA is enabled/required; users without MFA can edit ordinary details without an OTP. Email-address ownership verification remains a separate requirement.

## Customer flow

- `/workspace/customers` → **New customer** opens the requested VIES-first/manual-second dialog.
- Manual entry supports business/individual, contact name/email/phone, business/legal name, country, VAT, address/city/postcode, status and suspension reason.
- Required fields are marked, inline validation explains errors and focuses an invalid field. Generic silent-looking save failures are replaced by visible safe field errors.
- Successful creation clears a stale search filter, refreshes the list, persists the record and initializes a zero-token wallet. Duplicate submissions using the same request identifier return the same customer instead of creating duplicate records.
- The customer is hidden while its wallet is initializing. Failure during setup cleans only that new pending record/zero wallet; customer creation does not require financial transaction approval because it posts no money/tokens.
- Existing customer edits remain available. Changing VAT/country supersedes prior verification rather than carrying a misleading verified flag.

### VIES integration

Production adapter: official European Commission JSON API configured by server-only `VIES_API_URL`:
`https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number`.

Reference contract: <https://ec.europa.eu/assets/taxud/vow-information/swagger_publicVAT.yaml>; official help: <https://ec.europa.eu/taxation_customs/vies/help.html>.

- No VIES key or third-party paid service is required. Lookups require authenticated `customer.write` permission, CSRF and rate limits.
- Normalizes uppercase/spacing and optional country prefix; Greece uses `EL` for VIES and `GR` in CRM. `GB` is not a VIES selection; `XI` represents Northern Ireland and maps to GB in CRM while retaining the XI VAT prefix/evidence.
- Invalid VAT, provider outage/timeout and input errors are distinct. No timeout/outage is treated as valid or invalid by default.
- Returned `---`/missing name/address are left blank. VIES is not an email/phone/contact-name directory; those fields must be completed manually.
- Valid results prefill business/legal name and address where supplied. The operator reviews before saving. Lookup evidence is stored by the server with actor, country/VAT, checked time, outcome and provider consultation reference if returned.
- VIES-backed save requires the same actor's current valid matching evidence. The browser cannot submit its own `verified=true` flag or reuse another actor's lookup. Provider-returned name/address remain in the evidence even if the operator edits the CRM display details.
- Manual fallback is acknowledged and stays **unverified**, preserving the actual attempted lookup outcome. VIES validity does not automatically grant tax exemption or satisfy invoice/VIES policy approval.
- Calls are serial within the backend worker, bounded to 8 seconds and 64 KB, and cached per actor to respect EC service limits. Valid/invalid evidence can be reused within 24 hours; unavailable responses are cached briefly. The interface identifies cached results and shows the check timestamp.
- The official synthetic test endpoint is deliberately rejected as a source of production verification by the adapter.

## Profile access and controls

- Staff, including super-admin, Admin, Finance, technicians and Marketing: `/workspace/profile`.
- Customer/dealer context: `/portal/profile`.
- Header avatar, sidebar name/photo and **My profile** open the appropriate page. Access is authenticated and **self-only**, not dependent on CRM/settings permissions.
- Personal details: full name, phone, job title, bio, country/city/address/postcode, preferred language and timezone.
- Profile photograph: JPEG/PNG/WebP upload with bounded image decode/re-encode; private object storage, integrity hash, authenticated self-only download/removal. No shared public avatar URL or arbitrary user-ID download endpoint.
- Roles, permissions, organization/customer membership and security state cannot be modified through profile fields. Injected protected fields are rejected server-side.
- Existing customer marketing preference remains accessible and uses the original explicit consent event workflow.

## Sensitive-change rules

| Change | Required verification | Result |
|---|---|---|
| Ordinary details / photo | Current authenticated session + CSRF | Own fields only; UI identity refreshes |
| Email | Current password; current authenticator when enabled/required; acknowledgment that ownership verification is pending | New login email, uniqueness check, `email_verified=false`, other sessions revoked |
| Password | Current password; fresh authenticator when enabled/required; matching new password (minimum12) | New Argon2 hash; old password rejected; other sessions revoked |
| Enable/replace authenticator | Current password and existing authenticator if enabled, then verify the **new** secret's code | Old factor remains active until successful atomic replacement; cancelled/expired setup leaves it unchanged |
| Disable optional MFA | Customer/dealer only, current password + enabled authenticator | Optional MFA removed, sessions revoked/rotated |
| Disable staff MFA | Not permitted | Staff may replace, not disable, the required factor |
| Revoke another own session | Current authenticated session + CSRF and confirmation | Selected own session invalidated |

Sensitive account changes atomically increment the user's `security_version`. Every protected request checks its session's version, so old sessions stop working even before session-table cleanup. The initiating browser receives a rotated secure cookie/CSRF token. Pending login MFA challenges are version-bound and cannot survive credential changes. Temporary replacement secrets are encrypted, session-bound, expire in10minutes and have bounded attempts. Codes are replay-protected; a code just used for login may need to roll to the next30-second code before a sensitive change.

No password, existing authenticator secret, session hash or pending replacement secret is returned in profile/session summaries or audit data. A new setup secret is shown only during its authorized enrollment response. Audit events record the action/field names, not submitted passwords/codes.

## Explicit limitations

- Email ownership verification/delivery is **not connected**. The user chose password/MFA step-up without email verification for now; a changed address is explicitly unverified and the operator acknowledges it before saving.
- This is authenticated password change/authenticator replacement, **not** forgotten-password or lost-authenticator recovery. There is no bypass for a lost required factor.
- Personal profile edits do not silently rewrite historical customer billing/invoice contact data.
- Removing a photo revokes the app reference. The current object-store API lacks physical-delete support; production retention/erasure remains an original launch obligation.

## Verification and evidence boundaries

- Testing agent `iteration_7.json`: **12/12 API tests** plus actual manual-create browser flow; modal order, validations, idempotency/persistence, all-role profile edits, injection denial, sensitive change/session/MFA checks passed.
- Testing agent `iteration_8.json`: **8/8 targeted tests** including private avatar behavior, optional-MFA/non-MFA changes and stale-challenge guards. Browser verified stale-filter reset/new row visibility, profile and Greek/mobile layout. It fixed a malformed JSX handler introduced while preserving marketing preferences; subsequent TypeScript/build passed.
- Testing agent `iteration_9.json`: **1/1 targeted VIES evidence→create API test** passed using an actor-owned, clearly marked QA provider-evidence fixture. Its browser automation stopped on runner/timing/assertion limitations, not a reproduced application failure.
- Main-agent supplementary browser pass completed the remaining VIES cached-valid → autofill → blank contact fields → reviewed save → persisted-search-result flow. Screenshots: `/tmp/rteq-customer-choice-final.jpg`, `/tmp/rteq-vies-review-final.jpg`, `/tmp/rteq-vies-created-final.jpg`. This complements, rather than replaces, the testing agent's customer-creation/security results.
- Deterministic VIES valid/outage branches used **MOCKED/seeded test evidence only**. Runtime API calls the official production service; no mock endpoint or verification bypass exists. The official EC synthetic endpoint was smoke-tested separately, not saved as real business verification. No claim is made that a particular real customer's VAT was verified during development.
- All exact QA customers/users/lookup evidence/session records were removed after the final pass. The genuine owner account, its credentials, authenticator and existing sessions were not used or modified by tests. Audit history retained.

Next relevant enhancement: connect ownership-verification email and a separately approved recovery flow, without weakening the current MFA requirements.