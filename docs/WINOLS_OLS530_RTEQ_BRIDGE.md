# RTEQ — EVC WinOLS / OLS530 integration

**Status: staging scaffold; disabled by default.** This branch does not deliver modified files to customers and has not been tested against a licensed WinOLS installation.

## Verified upstream interface

WinOLS provides an official separately licensed OLS530 Lua automation interface, not a general public cloud REST API. EVC documents continuously running Lua scripts that consume ticket files. Documented functions include NewProject, projectImport, projectFindSimilarProjectsSql, ReadDirectory, fromJSON, toJSON, MessagePump and Sleep.

Official references:
- https://www.evc.de/en/product/ols/lua.asp
- https://www.evc.de/ftp/winols/LuaManualEn.pdf (sections 1.4–1.8, 2.2 and 2.4.30)
- https://www.evc.de/en/download/down_winols_whatsnew.asp
- https://www.evc.de/en/imprint/conditions.asp

**Commercial licensing is a release gate.** EVC limits redistributing WinOLS or providing it as a hosted service. Obtain clarification and written permission for the exact RTEQ automation/reseller model before enabling the connector. WinOLS itself runs on a licensed Windows machine and remains separate from RTEQ's Linux VPS.

## Workflow

Customer original -> RTEQ authenticated order -> private storage -> malware-clean -> confirmed fitment and wallet reservation -> staff requests WinOLS search -> durable MongoDB queue -> authenticated outbound Windows broker -> private local ticket -> licensed WinOLS OLS530 Lua project search -> candidate metadata -> RTEQ staff review.

This is a **search-only first stage**. No candidate is a proven compatible calibration. The endpoint never creates a customer-facing file asset, changes ECU bytes, debits a wallet or bypasses independent MFA quality assurance.

## Configuration

Backend secrets (disabled until staging readiness):

    RTEQ_WINOLS_BRIDGE_ENABLED=false
    RTEQ_WINOLS_AGENT_TOKEN=<random 32+ character secret>

Windows worker environment:

    RTEQ_WINOLS_BRIDGE_URL=https://YOUR-RTEQ-HOST/api/v1
    RTEQ_WINOLS_AGENT_TOKEN=<same dedicated secret>
    RTEQ_WINOLS_TICKET_DIR=C:\RTEQ-WinOLS\Tickets
    RTEQ_WINOLS_CLIENT_NAME=<licensed isolated WinOLS client name>

Run the Windows HTTPS broker:

    python scripts\winols_ols530_agent.py --loop --poll-seconds 20

Configure licensed WinOLS OLS530 to execute scripts/winols_ols530_search.lua. This Lua script is an untested reference based on documented OLS530 functions. Test with disposable projects before use on licensed live work. Use a limited Windows account, private encrypted NTFS directory, one broker/WinOLS worker, and outbound HTTPS only. Keep EVC license keys outside RTEQ and outside Git.

## API routes under /api/v1

Session-authenticated staff:
- GET /winols/status — configuration, last-two-minute polling heartbeat and feature mode; polling does not prove a working licensed WinOLS search
- GET /winols/jobs — global queue, manager only
- POST /winols/jobs/{job_id}/retry — controlled retry of a failed/no-match job after revalidating the original and scoped order
- POST /winols/orders/{order_id}/items/{item_id}/search — manager, scoped order, clean original, confirmed fitment, idempotent
- GET /winols/orders/{order_id}/matches — permission-scoped read-only candidate list

Windows agent (X-RTEQ-WinOLS-Key secret):
- GET /winols/agent/jobs/next — atomic leased claim, three maximum attempts
- GET /winols/agent/jobs/{job_id}/original — requires live X-RTEQ-WinOLS-Lease; SHA-256 and size verified against clean asset
- POST /winols/agent/jobs/{job_id}/result — leased metadata only; never delivers files

Returned candidate fields include an opaque WinOLS project reference, similarity percentage and optional agent-reported HW/SW, original SHA-256, checksum and rights flags. Claims are untrusted. Every suggested match is stored with approved=false and requires independent review. HTTP redirects are blocked by the broker, and original-file size is capped at 20MB.

## Release gates

1. Fix Actions startup_failure (tracked in issue #38) and run all existing file-order, scanner, finance, backend security, frontend tests, production build and browser smoke.
2. Combine the changes with PR #36 (private file transfer/QA) and PR #37 (storage/appointments); resolve overlapping files and retest combined heads.
3. Confirm commercial authorization from EVC and the specific license coverage for Windows WinOLS + OLS530.
4. On a staging Windows machine, verify official Lua behavior, project search, no accidental project mutation, and safe import/close under background service.
5. Exercise normal match, no-match, bad match, wrong HW/SW, revoked access, expired/replayed lease, Windows interruption, failed scan and storage unavailable.
6. Verify no PII or private storage URL crosses the bridge (only matching metadata and clean original bytes); verify tenant restrictions and ticket file retention.
7. Require checksum, owner rights, fitment, emission/safety compliance and independent MFA QA for any future output. Develop a separate scanned, quarantined output-ingestion API **only after** the licensed search bridge is proven.

Never present a similarity score as proof of correctness or distribute modified ECU files automatically from this first stage. Do not add an external unverified WinOLS API URL or assume a direct cloud endpoint exists.

### Current limitations

- WinOLS and OLS530 must be licensed, installed, and tested by the operator. The Lua example is an unverified reference, not production-ready.
- No candidate-file binary export/import or customer auto-return is implemented. Existing technician file upload, malware scanning, QA and wallet gates remain the only delivery workflow.
- Broker online status means a recently authenticated API poll, not a confirmed working WinOLS instance or verified EVC license.
- One local broker per ticket directory is supported; crash recovery of orphaned local tickets requires operator review to avoid processing an expired/reassigned lease.

## Crash recovery and local data retention

The Windows broker uses a unique per-lease ticket directory, rechecks the
server's expiry before writing its ticket, and deletes the temporary original
on exit (success, timeout, or error). OLS530 rejects expired tickets,
unknown ticket IDs, and any original outside the expected ticket directory.
A restart sweeps old known ticket folders after 15 minutes; it never follows
symlinks or deletes unrelated folders. Failed local attempts are reported to
RTEQ using a generic message that omits private filenames, secrets and ECU
contents. This is not a durable replacement for encrypted storage/backup.

The global manager view is **customer-order scoped**, including for managers
with delegated permissions. Agent heartbeat only indicates recent polling.
No auto-return is enabled, no approved result is created, and no WinOLS
binary ever bypasses the existing quarantined output and independent QA gate.
