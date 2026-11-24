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
   the malware scanner runs, and only then becomes downloadable. The slim
   Python images in the current Hostinger Compose profile do **not** include
   ClamAV automatically. Configure `MALWARE_SCANNER` to an actual working
   executable before calling this flow usable.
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
