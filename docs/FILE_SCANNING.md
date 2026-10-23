# Quarantined file scanning

File uploads are stored in private object storage and receive a durable scan job. Upload requests do not wait for the scanner. A leased backend worker fetches the stored object, verifies its size and SHA-256 digest, and scans it off the request path. Only a clean result changes an asset to `clean`; a detected threat changes it to `rejected`. Download routes continue to allow only `clean` assets.

If the scanner is missing, times out or reports an execution error, the asset stays quarantined. The worker retries with exponential delays, up to eight automatic attempts and one hour between later attempts. It recovers expired leases and recreates jobs for quarantined assets that were left without a job after an interrupted upload. Exhausted jobs remain failed and their assets remain quarantined. A settings administrator can inspect bounded failure metadata and request up to three audited manual retry cycles with a reason. The worker never deletes an uploaded object.

## Deployment configuration

Set `MALWARE_SCANNER` to a ClamAV `clamscan` executable available to the API process, for example `MALWARE_SCANNER=clamscan` when it is on `PATH`. The process must have current ClamAV signature databases. The worker invokes the executable with `--no-summary` and a temporary file path, without a shell. It treats exit code `0` as clean, `1` as malware found, and every other exit code as a scanner error. ClamAV documents [`clamscan`](https://docs.clamav.net/manual/Usage/Scanning.html) as its one-time file scanner; the [`clamscan` manual](https://manpages.debian.org/experimental/clamav/clamscan.1.en.html) defines these return codes.

The Administration integration status reports the scanner as available only when the configured executable resolves. Without it, uploads continue to be accepted into quarantine and remain unavailable for download. Production acceptance still requires a deployment-level clean-file, infected-file, scanner-timeout, retry-recovery and private-download test using the installed scanner and signature database.

