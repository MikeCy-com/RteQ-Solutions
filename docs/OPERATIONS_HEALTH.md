# RTEQ OS — Operations Health & Incident Review

## Where to find it

**Administration → Operations Alerts**, available to authorized administrators
with `operations.alerts.read` and a verified staff MFA session.

The page now has a **System Health** panel above the existing incident review.
It requests `GET /api/v1/admin/operational-health`. The endpoint returns only
aggregate counters and enumerated readiness states; it intentionally excludes
customer identity, private file paths, object contents, provider credentials,
email addresses, payment payloads, request IDs and stack traces.

The health panel refreshes every 30 seconds only when visible. It prevents
overlapping requests and retains the last verified snapshot with a visible
stale-data warning when a check fails. Operators can refresh manually.

## Readiness signals and what they do NOT prove

| Check | Interpretation |
|---|---|
| Local private storage **ready** | A temporary file was written, read, synced and removed from the configured media root. Compose requires a real persistent mount. Does not prove a backup or restore. |
| External private storage **unverified** | The legacy provider credentials are present/accepted; this is **not** a verified end-to-end upload or recovery test. |
| Malware scanner **available** | A configured local scanner executable was resolved or the ClamAV daemon answered a health ping. Does not guarantee signatures are current or a sample file has passed. |
| Email **configured** | Managed SMTP configuration and public app URL are available; this does **not** confirm email delivery. |
| Service **unavailable / unconfigured** | The check could not confirm readiness, or the corresponding integration has not been configured. Quarantine and permissions remain in force. |

The storage probe writes and deletes its own temporary readiness file.
It does **not** migrate, delete or modify customer uploads.

## Aggregate failure and workload visibility

The dashboard shows recent API 5xx counters (five minutes), failed login/MFA
attempts (ten minutes), failed payment events and dead-lettered file scans.
It also lists pending/active work in five queues:

- Email delivery
- AI outbox
- File security scanning
- Report exports
- Payment webhook processing

**Needs review** appears when a queue contains **25 or more** active jobs, or
its oldest active job is **at least five minutes old**. Timestamp comparisons
use UTC-aware datetimes, including when a timestamp has a different offset.
A queue with jobs is not automatically an incident.

Every queue links to an existing RTEQ management workflow; the dashboard
does not create new manual buttons to bypass processing or access checks.

## Incident workflow

The page separates **Active** incidents (open or acknowledged) from
**Resolved** history. The backend obtains each list separately, limiting
each to 100 entries, so a large history cannot hide active incidents.

The existing operation alert monitor runs every 30 seconds and deduplicates
alerts. Authorized administrators can acknowledge an open incident with a
written reason. An acknowledgement does **not** resolve the underlying
problem. The monitor resolves alerts when their triggering condition clears.

Failed file scans create a privacy-safe administrator alert. A manual retry
is available in Settings → Integrations → File scans, only if the asset still
exists in quarantine, the scanner is available and the existing three-manual-
retry cap is not exceeded. Retry requests are audited; neither retry nor
acknowledgement clears the quarantine download gate.

## Release checklist — deliberately not yet executed

Before deploying this development branch to Hostinger:

1. Restore normal GitHub Actions execution; run the backend tests for
   `operational_alerts`, `file_scan_admin` and the frontend
   `OperationalHealth` tests.
2. Validate the dashboard against a staging database with realistic queue
   data, verified admin MFA and denied non-admin access.
3. Confirm local media volume persistence across a full API container
   replacement, plus a real backup/restore test.
4. Confirm ClamAV signatures, a clean sample, a safe antivirus test sample,
   timeout behavior, failed-job alerting and quarantined download denial.
5. Verify SMTP and payment-provider readiness independently using approved
   end-to-end provider tests. Configuration indicators alone are insufficient.
6. Confirm that incidents and queue counts reconcile with actual staging jobs,
   and that the panel reports stale data if health services are unavailable.

**Status:** Code committed to draft PR #37. CI and production deployment remain
deferred until explicitly revisited.
