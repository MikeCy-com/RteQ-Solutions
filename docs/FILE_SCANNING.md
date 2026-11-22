# Quarantined file scanning

File uploads are stored in private object storage and receive a durable scan job. Upload requests do not wait for the scanner. A leased backend worker fetches the stored object, verifies its size and SHA-256 digest, and scans it off the request path. Only a clean result changes an asset to `clean`; a detected threat changes it to `rejected`. Download routes continue to allow only `clean` assets.

If the scanner is missing, times out or reports an execution error, the asset stays quarantined. The worker retries with exponential delays, up to eight automatic attempts and one hour between later attempts. It recovers expired leases and recreates jobs for quarantined assets that were left without a job after an interrupted upload. Exhausted jobs remain failed and their assets remain quarantined. A settings administrator can inspect bounded failure metadata and request up to three audited manual retry cycles with a reason. The worker never deletes an uploaded object.

## Deployment configuration

Set `MALWARE_SCANNER` to a ClamAV `clamscan` executable available to the API process, for example `MALWARE_SCANNER=clamscan` when it is on `PATH`. The process must have current ClamAV signature databases. The worker invokes the executable with `--no-summary` and a temporary file path, without a shell. It treats exit code `0` as clean, `1` as malware found, and every other exit code as a scanner error. ClamAV documents `clamscan` as its one-time file scanner; the `clamscan` manual defines these return codes.

The Administration integration status reports the scanner as available only when the configured executable resolves. Without it, uploads continue to be accepted into quarantine and remain unavailable for download. Production acceptance still requires a deployment-level clean-file, infected-file, scanner-timeout, retry-recovery and private-download test using the installed scanner and signature database.


## Optional ClamAV daemon service for the VPS (PR #36)

This release adds a second scanner adapter: set `CLAMD_HOST=clamav` and `CLAMD_PORT=3310` in the Compose environment to use **ClamAV's official daemon over INSTREAM** instead of relying on a scanner executable inside the non-root API image. The adapter streams the up-to-20-MB stored file on a private network, checks the ClamAV response, and maps only `stream: OK` to `clean`, a malware `FOUND` verdict to `rejected`. A timeout, empty response, scanner error or unreadable file leaves the asset quarantined. The worker periodically probes the daemon with PING/PONG and skips claims while it is unavailable. This also avoids exhausting retries merely because the daemon has not started.

**Capacity gate:** official ClamAV guidance requires at least **3 GiB RAM** and prefers **4 GiB** for the scanner, with additional resources needed for the rest of RteQ. Check real VPS memory before enabling. The scanner profile is **off by default** to avoid crashing underprovisioned servers. Do not promise that a low-memory VPS can run the scanner.

For a tested Docker Compose installation:

1. Back up MongoDB and the `rteq_private_file_data` volume; ensure the scanner can safely download virus signatures and has space in the new `rteq_clamav_signatures` volume.
2. In the **deployment** `.env` configure `CLAMD_HOST=clamav` and `CLAMD_PORT=3310`. For the standard Compose deployment, start with `COMPOSE_PROFILES=file-scanning docker compose up -d`. For the image-only Hostinger profile, use `COMPOSE_PROFILES=file-scanning docker compose -f docker-compose.hostinger.yml up -d` **only if the deployment is run through Compose CLI**. Verify that the Hostinger Docker Manager actually passes the profile, or start the `clamav` service explicitly and recreate the API container with its scanner environment; never assume a UI setting is applied.
3. Confirm `clamav` runs without ports published, joins private `rteq_scanner` plus outbound `rteq_scanner_updates` networks, and downloads/refreshes current signatures. The application API joins only the scanner's private network. The scanner does **not** join the MongoDB network; its outbound network is solely for signature retrieval.
4. Confirm from the API container that internal DNS resolves `clamav` and port `3310` responds to `zPING\0` with `PONG`. Confirm RteQ integration settings indicate the scanner is reachable.
5. Stage an authorized original upload and check it remains **quarantined** until the daemon reports clean. Try the safe [EICAR test file](https://www.eicar.org/download-anti-malware-testfile/) in an isolated non-production environment to prove `rejected` status, and test disconnected daemon / missing signatures / timeout, all of which must prevent download or release.
6. Exercise the full customer-created order → scanned input → submitted order → assigned technician output → scanned output → independent MFA QA → customer approved download. Validate no scans use the public web network. Recreate the API container and verify original and modified versions are still readable and verified against their SHA-256 digests.

The existing `MALWARE_SCANNER=clamscan` executable path remains supported when `CLAMD_HOST` is unset. If `CLAMD_HOST` is set but the daemon is offline, **there is no insecure CLI fallback**. Every file remains quarantined. Configuration availability alone is never accepted as a clean scan verdict.

References: [official Docker deployment / resource guidance](https://docs.clamav.net/manual/Installing/Docker.html) and [official clamd wire protocol](https://docs.clamav.net/manual/Usage/ClamdProtocol.html).


## Operator incident alert

The operations monitor checks scanner reachability when there are pending file-scan jobs. If ClamAV is offline, malformed or not installed **and queued customer files exist**, it raises a deduplicated staff-only `file_scanner_unavailable` operational alert. The alert links to the scan-integration settings and reports only the outstanding job count; it contains no filenames, customer details or private file contents. The alert resolves when the queue clears or scanning readiness returns. A missing scanner without any queued work is not treated as an active incident.
