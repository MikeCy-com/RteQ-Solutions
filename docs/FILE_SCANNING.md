# Quarantined file scanning

File uploads are stored in private object storage and receive a durable scan job. Upload requests do not wait for the scanner. A leased backend worker fetches the stored object, verifies its size and SHA-256 digest, and scans it off the request path. Only a clean result changes an asset to `clean`; a detected threat changes it to `rejected`. Download routes continue to allow only `clean` assets.

If the scanner is missing, times out or reports an execution error, the asset stays quarantined. The worker retries with exponential delays, up to eight automatic attempts and one hour between later attempts. It recovers expired leases and recreates jobs for quarantined assets that were left without a job after an interrupted upload. Exhausted jobs remain failed and their assets remain quarantined. A settings administrator can inspect bounded failure metadata and request up to three audited manual retry cycles with a reason. The worker never deletes an uploaded object.

## Deployment configuration

RTEQ supports either `MALWARE_SCANNER=clamscan` (a working local executable) or a private ClamAV daemon configured through `CLAMAV_HOST`/`CLAMAV_PORT`. The optional `docker-compose.scanner.yml` adds a signature-persisting daemon with internal-only access to the API; it is not enabled automatically. Verify adequate VPS RAM, disk space, and signature-update connectivity before enabling it. Never publicly expose ClamAV port 3310.

For a local executable, the worker invokes `clamscan --no-summary` against a temporary file without a shell; exit codes `0` and `1` mean clean and infected respectively. For the daemon, RTEQ uses ClamAV's INSTREAM command so the private file volume is never mounted in the scanner. Connection failures, invalid scan responses and unavailable signatures do not release quarantined files.

## Administration: queue monitoring and manual recovery

Go to **Settings → Integrations → File scans**. The queue health panel shows pending work, processing jobs, failed jobs, completed scans, expired worker leases and the oldest queued job. The dead-letter table shows only scan IDs, asset kinds, bounded technical failure codes, retry counts and timestamps. It never reveals original filenames, object storage paths or customer details.

A manual retry requires `settings.write` permission, a written reason (8–500 characters), fewer than three previous manual retries, an asset **still marked quarantined** and a healthy scanner. Rejected or already-cleared files cannot be manually requeued. A successful retry only returns the job to the scanner queue—it does not make the file available for download. The action remains audited.

The existing operations monitor also generates a privacy-safe administrator alert when scan jobs exhaust their automatic retries, linking directly to the review queue. The alert resolves when no failed scan jobs remain.

If the scanner is unavailable, uploads can still enter quarantine but cannot be downloaded. Production acceptance requires live tests of clean files, infected files, unavailable scanners, timeout/retry recovery, private downloads and the Hostinger persistent media volume.
