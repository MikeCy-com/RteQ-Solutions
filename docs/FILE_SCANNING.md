# Quarantined file scanning

File uploads are stored in private object storage and receive a durable scan job. Upload requests do not wait for the scanner. A leased backend worker fetches the stored object, verifies its size and SHA-256 digest, and scans it off the request path. Only a clean result changes an asset to `clean`; a detected threat changes it to `rejected`. Download routes continue to allow only `clean` assets.

If the scanner is missing, times out or reports an execution error, the asset stays quarantined. The worker retries with exponential delays, up to eight automatic attempts and one hour between later attempts. It recovers expired leases and recreates jobs for quarantined assets that were left without a job after an interrupted upload. Exhausted jobs remain failed and their assets remain quarantined. A settings administrator can inspect bounded failure metadata and request up to three audited manual retry cycles with a reason. The worker never deletes an uploaded object.

## Deployment configuration

Both Compose profiles provision an official ClamAV Debian 1.4 LTS service with freshclam checking for updates twelve times per day. Signature databases persist in a dedicated volume. The API connects via CLAMD_HOST=scanner and CLAMD_PORT=3310, using INSTREAM over the dedicated internal scanning network. The scanner is not attached to the proxy or database network, has no published host ports, has no application credentials, and has no customer-storage volume. A separate scanner-only egress network permits signature downloads. Do not publish port 3310 or place clamd on a shared external network: its protocol is unauthenticated and unencrypted. Verify actual host ingress/egress policies; the Docker network alone is not a complete firewall.

The client requires a successful PING and a valid loaded-signature timestamp no more than 48 hours old, then accepts only an exact clean or detected-threat response. A second health check is required before releasing a clean result. Unsupported, malformed, timed-out or unsuccessful scans remain quarantined. The local executable fallback has been removed; configurations still using MALWARE_SCANNER must migrate. Administration's scanner flag and operational alerts now use the real network and signature readiness check, not just executable presence. Signature age is necessary but does not independently establish engine integrity or complete malware detection.

The scanner has a 4 GiB memory limit, two CPU cores, two scan threads and a bounded queue. It requests detection alerts for scanning limits and encrypted content, which may require administrator review of password-protected documents. Do not approve such files without inspection. The application enforces a 20 MiB individual file limit. Verify actual image configuration and supported options on the target architecture. Confirm sufficient VPS RAM for MongoDB, API, frontend, OS, signature reloads and scanner together. The scanner is not required for unrelated API health; uploads remain unavailable for download while scanning is down.

### Staging acceptance (do not use live customer files)

1. Merge and test the request-quarantine foundation (#45) and reconcile overlapping storage and network changes. Use a disposable staging deployment with no live customers or payment credentials.
2. Pull the supported 1.4 LTS image, record the exact resolved digest and scan it for vulnerabilities. Upgrade to new security patches on a controlled schedule. The upstream support matrix currently lists August 15, 2027 as the expected LTS end-of-life date; review the successor before then.
3. Start the scanner and verify its logs, built-in health check, configured limits, UTC clock, loaded signature date and update/reload. Confirm port 3310 is not published and the scanner cannot reach MongoDB or customer storage.
4. Run a real benign clean-file scan and a standard harmless antivirus test-file scan in staging only, using the upstream EICAR guidance. Verify that clean becomes downloadable only after the worker commits a clean result and the test signature is rejected. Also test encrypted/over-limit samples, stale signatures, forced outage, interrupted queue operations and recovery.
5. Observe memory under definition updates and maximum allowed file sizes. Confirm that scanner failure, invalid replies and signature age alerts never unblock quarantined data.
6. Validate the complete CI suite, including existing document/support/ECU upload/download tests. The new client test module is part of the CI selection.

References:
- https://docs.clamav.net/manual/Installing/Docker.html
- https://docs.clamav.net/manual/Usage/ClamdProtocol.html
- https://docs.clamav.net/faq/faq-eol.html
- https://github.com/Cisco-Talos/clamav-docker/blob/main/clamav/README-debian.md

### Current verification

16 isolated protocol and signature freshness tests passed locally. The exact Python client and test module Git blob hashes matched the local copies. Two deployment-isolation tests were added but not run. Both Compose files were inspected using source read-back checks. Docker is unavailable in the current runtime: actual image startup, configuration validity, signature update, real scanning, VPS capacity, port reachability and full application integration are unverified. No live services or production data changed.

## Administration: queue monitoring and manual recovery

Go to **Settings → Integrations → File scans**. The queue health panel shows pending work, processing jobs, failed jobs, completed scans, expired worker leases and the oldest queued job. The dead-letter table shows only scan IDs, asset kinds, bounded technical failure codes, retry counts and timestamps. It never reveals original filenames, object storage paths or customer details.

A manual retry requires `settings.write` permission, a written reason (8–500 characters), fewer than three previous manual retries, an asset **still marked quarantined** and a healthy scanner. Rejected or already-cleared files cannot be manually requeued. A successful retry only returns the job to the scanner queue—it does not make the file available for download. The action remains audited.

The existing operations monitor also generates a privacy-safe administrator alert when scan jobs exhaust their automatic retries, linking directly to the review queue. The alert resolves when no failed scan jobs remain.
