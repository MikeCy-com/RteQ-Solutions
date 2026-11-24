# RTEQ upload coverage and Hostinger release gate (24 November 2026)

This is an **implementation and verification plan**, not a statement that the live
Hostinger deployment passed. PR #37 remains unmerged pending reliable CI and a
staging smoke test. Never delete the existing Mongo or media volumes.

## Upload surfaces

| Surface | API upload | Private or public display/read | Limits / release rules |
| --- | --- | --- | --- |
| CMS page hero, news, training, event cover and gallery | `POST /api/v1/cms/media` | `GET /api/v1/media/{id}` | JPEG, PNG, WebP, up to 10 MB / 30 MP, normalized to WebP |
| Shop product media and gallery | `POST /api/v1/shop/media` | `GET /api/v1/media/{id}` | JPEG, PNG, WebP, up to 10 MB / 30 MP |
| Customer and staff profile avatar | `POST /api/v1/auth/profile/avatar` | `GET /api/v1/auth/profile/avatar` | JPEG, PNG, WebP, up to 5 MB / 12 MP, authenticated |
| Website chat car-key quote photo | `POST /api/v1/public/chat/{id}/key-quote` | `GET /api/v1/staff/website-chats/{id}/key-image` | JPEG, PNG, WebP, up to 4 MB, session-token authorization and staff-gated read |
| Customer 360 vehicle photos and documents | `POST /api/v1/customers/{cid}/360/documents` | `GET /api/v1/customers/{cid}/360/documents/{id}/download` | PNG/JPEG/WebP/PDF/TXT/CSV, up to 20 MB, must be **clean** after malware scan |
| Support attachments | `POST /api/v1/support/tickets/{id}/attachments` | `GET /api/v1/support/attachments/{id}/download` | PNG/JPEG/WebP/PDF/TXT/LOG/CSV, up to 20 MB, scan-gated |
| Tuning/file-service input, output and diagnostic photos | `POST /api/v1/file-orders/{id}/upload` | `GET /api/v1/files/{id}/download` | PNG/JPEG/WebP and supported tuning/doc formats, up to 20 MB, scan-gated |

For all public CMS and Shop images, uploaded bytes are validated and rewritten
as WebP before a public URL is recorded. For private attachments, the original
file is stored and kept quarantined until verified by the worker. The storage
object paths are never exposed by list endpoints.

## Optional ClamAV service for private attachment processing

All vehicle-photo, customer-document, support-ticket and tuning-file uploads
stay quarantined until scanned. To process them without installing a binary
inside the Python API image, the API now supports ClamAV's `INSTREAM` TCP
protocol. It sends file bytes to clamd over a **private Docker network**, never
shares the customer file volume with the scanner, and releases files only when
the scanner returns a clean verdict. Offline/invalid replies remain quarantined.

**Do not enable the optional sidecar until the Hostinger VPS has enough spare
resources.** The ClamAV project recommends approximately **4 GiB RAM for the
scanner container**, and a persistent signature database volume. Check actual
free RAM, disk, and other workloads on the VPS before proceeding. Its default
port 3310 has no authentication or encryption: **never publish it to the
Internet**.

For a Docker CLI-managed RTEQ stack, a separate file is provided:

```bash
docker compose -f docker-compose.yml -f docker-compose.scanner.yml config
# After confirming a 4 GiB+ scanner memory budget and backup:
docker compose -f docker-compose.yml -f docker-compose.scanner.yml up -d
```

For Hostinger Docker Manager, merge the optional `clamav` service,
`clamav_signatures` volume and API `CLAMAV_HOST=clamav` /
`CLAMAV_PORT=3310` values into the active image-only stack. Do not deploy
`docker-compose.scanner.yml` alone. Wait for the signature download and
scanner readiness. The CMS media diagnostics show scanner availability.
The scan worker checks daemon readiness before taking queued work.

If ClamAV cannot run safely within the available VPS resources, use a separate
trusted private scanner service or retain quarantined files; do **not** disable
security checks or mark uploads as clean without scanning.

The scanner connects to `rteq_database` for private API communication
and to `rteq_clamav_signature_updates` for outbound signature downloads.
The latter is a dedicated Docker bridge and does **not** publish port 3310.
Make sure the Hostinger VPS can reach ClamAV's update servers and monitor
signature freshness as well as scanner health.

The official image and RAM guidance are documented at:
https://docs.clamav.net/manual/Installing/Docker.html

## Public image delivery

Published CMS/event/Shop images now record a SHA-256 digest. Public
`GET /api/v1/media/{id}` checks stored image integrity and returns an
`ETag`, permitting `304 Not Modified` when the browser already has the
image. The security middleware permits up to one hour of caching **only** for
the public image route, while all private uploads, customer downloads,
authentication and error responses remain `Cache-Control: no-store`.

When testing a migration, verify both the first `200` and a repeated
conditional `304`, confirm images render after an API container restart,
and verify that corrupt or missing objects do not produce false `304`s.

## Upload progress and failure handling

CMS and Shop image pickers now display upload progress. Shop batch uploads
continue after an individual file fails and report partial success, while
preventing overlapping submissions. The shared transport distinguishes
proxy `413` failures, network errors, explicit cancellation and expired
sessions. Existing file-service, support and account upload call sites retain
the original transport API unless they opt into progress reporting.

## Customer-facing private file uploads

Support-ticket creation now separates the **ticket record** from its
attachments. If a file fails, the modal retains the saved ticket ID and only
the unconfirmed files remain selected for a manual retry. The customer can
open the saved request directly. The API never receives a second ticket
creation request merely because an attachment was rejected. Before any retry
following a network timeout, inspect the saved attachment list: the server
may have committed the file even when the browser did not receive a response.

Support ticket detail, Customer 360 vehicle documents and tuning-file orders
now use the same 20 MB and extension-validation hints before sending uploads,
plus authenticated progress tracking. Tuning diagnostic/support attachments
reject BIN/ORI/MOD at the UI as well as in the backend. Customer vehicle
photos require an image file and a linked vehicle; downloads remain gated
until the scanner returns `clean`. These checks are **not** a substitute for
server-side validation or permissions.

The three private-file screens refresh scan badges every 15 seconds **only**
while a quarantined asset exists and the page is visible, with at most one
status request in flight. A failed scan never becomes downloadable, and the
polling stops when there are no pending files.

Customer 360 TXT/CSV uploads now reject null-containing or malformed UTF-8
content at the backend; a missing storage namespace raises an actionable
`STORAGE_NOT_CONFIGURED` 503 error rather than an unhandled exception.

## Legacy image migration (dry-run first)

PR #37 adds `backend/media_migration.py`. The migration covers media assets
(CMS, events and Shop), user avatars, website-chat key photos, customer 360
documents, support ticket attachments and tuning/file-service assets. It
**does not delete legacy data or modify MongoDB records**.

Run only inside an API container with the original MongoDB connection, the
mounted `rteq_media_data` volume, and the still-authorized legacy object
store credentials. Do not print or commit secrets.

```bash
# From /app for the built API, or /src/backend on Hostinger Docker Manager:
python media_migration.py
# The report includes totals for present/missing/failed; it makes no writes.

# Once backups, the old source credentials and the mounted volume are verified:
python media_migration.py --execute
# A second dry-run should show zero missing and zero failed.
python media_migration.py
```

In the image-only Hostinger Docker Manager profile, Python libraries are
installed into `/tmp/rteq-python-libs` by the API startup command. A fresh
`docker exec` shell does **not** inherit that command's temporary
`PYTHONPATH` export. For that profile, use:

```bash
# In the running API container with /src/backend as its working directory:
PYTHONPATH=/tmp/rteq-python-libs python media_migration.py
# Only after inspecting the dry-run report and verifying backups:
PYTHONPATH=/tmp/rteq-python-libs python media_migration.py --execute
```

The built `Dockerfile.backend` image has Python dependencies installed
system-wide and does not need this extra `PYTHONPATH`.

Only `--execute` permits writes, and it additionally requires
`STORAGE_BACKEND=local`, `STORAGE_REQUIRE_MOUNT=1`,
`EMERGENT_LLM_KEY` and a successful volume readiness test. Source checksums
and sizes are checked before copy when stored metadata provides them.
Existing local copies with mismatched metadata are reported as failed and
are never overwritten. Review any nonzero `failed` count before release.

**Important:** the migration is deliberately not called at API startup or
by any Docker Compose service, because it can involve confidential uploads
and should be carried out after a verified backup.

## Staging verification: required before merging/deploying

1. Identify which Compose profile is **actually running**. Back up existing
   MongoDB and Docker volumes. Do not run `docker compose down -v`.
2. Check that `STORAGE_BACKEND=local`, `STORAGE_APP_NAME` and the private volume
   `rteq_media_data` are correctly configured. In a running API container:
   `python -c "from storage import storage_readiness; print(storage_readiness())"`
   must return `{'backend': 'local', 'status': 'ready'}`.
3. Log in as a permitted CMS user and upload JPEG, transparent PNG and WebP.
   Open each generated `/api/v1/media/{id}` URL, check the actual rendered
   bytes/thumbnail, then restart the API and verify the same URLs again.
4. Repeat with a Shop product gallery, avatar (private authenticated retrieval)
   and chat key-quote photo (accessible only to authorized staff).
5. Upload a vehicle photo, support image and tuning diagnostic photo. Verify
   each first returns a quarantined status, then transitions to `clean` after
   the malware scanner runs, and only then becomes downloadable. Configure
   either `MALWARE_SCANNER` as a working local scanner executable, or an isolated
   `CLAMAV_HOST`/`CLAMAV_PORT` service (see below). The standard API
   images do **not** include ClamAV automatically.
6. Check **previously uploaded images** separately. If those bytes are still
   in Emergent object storage, local volume readiness alone does not prove
   they can be read. Preserve remote storage credentials during migration,
   test fallback reads, or transfer the bytes and verify checksums before
   changing the remote-storage configuration.
7. Verify failed uploads give readable messages and do not create misleading
   product image URLs or empty media rows; retry and check for duplicates.
8. Confirm external reverse proxies allow at least the maximum 20 MB upload
   body plus multipart overhead. If Hostinger responds with HTTP 413, inspect
   proxy/body limits rather than changing the image encoder.
9. Validate JS frontend tests/build and backend unit+integration suites, then
   run the same end-to-end smoke tests on staging. Record results with dates.

### CI blocker
The repository's GitHub Actions dispatcher currently produces a synthetic
`BuildFailed` run with `startup_failure` and **zero jobs** for commits to PR
#37. See issue #38. Latest observed run: 45341168623, 24 November 2026.
The isolated image-normalization suite did pass locally (11/11), but the full
frontend/backend CI and the Hostinger server are not verified.

### Rollback
Revert the application version/branch while keeping `rteq_mongo_data`,
`rteq_media_data`, `rteq_source_data` and `rteq_source_keys` intact.
Do not delete remote object storage, since older media records may still point
there. Keep a backup of both the database and all storage volumes.
