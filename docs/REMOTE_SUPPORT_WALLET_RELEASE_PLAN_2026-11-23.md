# Support, TeamViewer remote assistance and customer wallet — release plan

**Scope:** RTEQ OS, 23 November 2026. These notes distinguish implemented RTEQ code from **provider activation not yet performed**.

## Current reality (audited in source)

- Support tickets: customers create a scoped request, add private scanned attachments, message technicians, and see assigned status and SLA where configured.
- Remote assistance: a customer must own the support ticket, register a tool-bound remote endpoint, have remote-eligible support entitlement, select a purpose and device, then consent. Staff claim/authorize with permissions and MFA. Authorization expires in five minutes. The `/remote/requests/{id}/start` API deliberately rejects live connection.
- File Services: customer created file order -> original input -> quarantined/scanned -> fitment and token reservation gate -> assigned technician output version -> independent MFA-approved QA -> delivered approved version of the same order. Version history is preserved.
- Wallet: `/funding` is an offline token credit **request**, not online checkout. Finance verifies external payment before crediting. An order reserves tokens and QA capture is a separate operation. File refund requests credit tokens **only after independent approval**; they do not automatically return bank/card money.

## Customer journey / UI

1. **Support**: select issue and tool, describe problem, attach screenshot/log, submit. Show ticket status, assigned technician, latest message, and an obvious reply action.
2. **Remote assistance**: from the ticket click **Request remote support** (ticket preselected). Select registered endpoint belonging to that tool. Default to attended support. Present device + purpose + limits before the consent checkbox. Show stage animation: Requested -> Consent -> Technician -> Connect. The final step must **not** turn green merely because the authorization was saved.
3. **Technician**: receive a scoped queue, see customer authorization, claim safely without stealing assigned work, require MFA to authorize a five-minute window. Remote provider remains disabled by design until verified live configuration.
4. **File workflow**: customer follows an original -> scan -> work/QA -> delivered stepper with uploaded version and status. Technician attaches modified file to the same order/service item; only an independent eligible reviewer releases it.
5. **Wallet**: label the action **Request token funding**, not Buy tokens. Show available/reserved balances, request status, ledger entries and scoped pending/approved/rejected token refunds with links to associated file orders. Clearly say token refunds are not money refunds. Staff Finance retains verified payment, invoice and cash-refund workflows separately.

## TeamViewer provider requirements before live enablement

1. Confirm the organization's TeamViewer subscription and the API features actually licensed; official documentation applies to Business, Premium, Corporate or Tensor plans. Decide whether the installation uses a narrowly scoped script token for the organization's own account, or a server-side OAuth 2.0 integration for third-party accounts.
2. Record a provider configuration in a backend-only secret store. Never transmit TeamViewer access tokens, unattended passwords, session credentials or device enrollment secrets to browser logs, analytics or client JSON. Confirm whether the API account can create Service Queue cases and retrieve an attended session link; map that official provider response into `provider_session_id` and a separately permission-checked launch link.
3. Start with **attended QuickSupport**. Customer should see who requests access, purpose, endpoint, time window and a separate, revocable consent. Do **not** silently install unattended access, bypass system prompts, elevate privileges, or automatically share files.
4. Bind session to the exact `customer_id`, `ticket_id`, `tool_id`, `device_id`, assigned technician and five-minute authorization. Revalidate consent, ticket state, entitlement and MFA **immediately before** provider creation and launch. Obtain a fresh authorization after expiry.
5. Implement a server-side provider adapter with typed error mapping, request timeout, rate limiting, audit logs without secrets and idempotent creation. Store only necessary provider metadata. Handle session creation failure by leaving RTEQ order/status consistent; do not mark connected on a successful HTTP request alone.
6. Make **revoke** terminate the provider session where the API supports it and prevent future launches; define an operational escalation if session termination fails. Verify provider-level revocation behavior in a controlled test tenant before production.
7. In staging test cross-customer scope isolation, mismatched tool IDs, expired entitlement, consent refusal/revocation, two technicians racing to claim, repeated launch, expired five-minute window, network/provider timeout, account termination and external provider-side session closure.

**Official references (check license/version details before implementation):**

- https://www.teamviewer.com/en-us/global/support/for-developers/
- https://www.teamviewer.com/en-us/global/support/knowledge-base/teamviewer-remote/for-developers/build-a-teamviewer-integration/
- https://www.teamviewer.com/en-us/global/support/knowledge-base/teamviewer-remote/modules/quicksupport-and-custom-quicksupport/
- https://webapi.teamviewer.com/api/v1/docs/index#/
- https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html

## File Services staging gates

- Configure and secure the private file volume, verified backups and restoration. Confirm the object-storage legacy paths remain readable for old files.
- Install/configure a working malware scanner, verify fresh signatures and clean vs rejected files. Never override quarantine by hand as an alternative to scanning.
- Verify input upload from customer, revision attachment on same order ID by technician, different MFA reviewer, token capture, final customer download and checksum.
- Check mobile/offline retry, route refresh after an uploaded file, reduced-motion preferences and denied download before QA approval.

## Wallet & Finance staging gates

- Customer A cannot read Customer B wallet/refunds; financial reviewers' internal notes are excluded from customer projection.
- Duplicate funding request attempts and duplicate refund submissions must not lead to double credit. Full idempotency and production financial reconciliation remain release checks.
- Reviewer requires MFA; self-approval is forbidden; a missing wallet must block approval, not produce a success record.
- Confirm invoice/tax/provider configuration, real payment verification, refund policy and monetary-vs-token distinctions **before** enabling any real-money token purchase UI.
- Check order reservation, release, capture and refund ledger invariants under concurrent changes.

## Merge/deployment gate

PR #36 changes are isolated from PR #34 (CMS/events/media) and PR #35 (customer invitations). Passing separately does not prove the merged code passes. Run merged-head CI plus staging/browser acceptance before any production rollout.
