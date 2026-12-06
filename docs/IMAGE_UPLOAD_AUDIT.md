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

## Private attachment scanning

Both maintained Compose profiles include the isolated ClamAV service. Use the built-in scanner on the internal scanning network, with current signatures and no published ports. See [FILE_SCANNING.md](FILE_SCANNING.md). The retired optional scanner overlay is incompatible with the current security architecture. Verify capacity and actual scanner acceptance in staging before deploying.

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

## Verified legacy migration (dry-run first)

The current migration uses separate managed-image and private-file volumes. Run `python media_migration.py` for a read-only inventory. The optional `--limit` bounds each collection to 1–10000 records (default 100). Unverified historical hashes or sizes are reported without copying. A successful inventory is not proof of actual byte integrity.

After backups, staging tests, and an approved maintenance window, `python media_migration.py --execute --limit 100` copies hash-verified assets to the appropriate mounted storage adapter, verifies readback, and conditionally updates only the unchanged storage reference. It requires `STORAGE_REQUIRE_MOUNT=1` and authorized legacy storage credentials. Original objects are never deleted; scan status and permissions are unchanged. Interrupted or concurrent changes may leave unreferenced destination objects, which require a separate reviewed cleanup. Review failures and unverified records before continuing. On the image-only Hostinger profile, run with `PYTHONPATH=/tmp/rteq-python-libs`.


## Staging verification: required before merging/deploying

1. Identify which Compose profile is **actually running**. Back up existing
   MongoDB and Docker volumes. Do not run `docker compose down -v`.
2. Check that `MEDIA_STORAGE_ROOT`, `PRIVATE_FILE_STORAGE_ROOT` and the mounted volumes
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
   `CLAMD_HOST`/`CLAMD_PORT` service (see below). The standard API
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
