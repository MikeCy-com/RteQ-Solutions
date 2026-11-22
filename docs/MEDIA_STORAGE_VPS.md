# RTEQ persistent media uploads on self-hosted Docker

## What was broken

CMS `POST /api/v1/cms/media` and Shop `POST /api/v1/shop/media` depended on the legacy external object-store proxy. The self-hosted `docker-compose.yml` does **not** supply `STORAGE_APP_NAME` or `EMERGENT_LLM_KEY` to the API. A missing key raises an exception caught as `STORAGE_UNAVAILABLE`, producing the user-facing error `Media storage is temporarily unavailable.`

## Fix

Public CMS and Shop uploads now use `backend/media_storage.py`, writing sanitized WebP files to `MEDIA_STORAGE_ROOT=/var/lib/rteq/media` on an explicit persistent named Docker volume, `rteq_media_data`. New media keys begin with `media-local-v1/` and point to this volume. Files are stored atomically with restrictive permissions and SHA-256 integrity metadata. The public `/api/v1/media/{id}` route reads both local images and **legacy remote** keys. Existing media IDs, URLs and publication fields do not change.

This fix does **not** migrate earlier external assets or change private file-order / document storage. Existing external images still need their legacy backend and credentials available until migrated. Public image bytes must never be moved to private storage or made directly available as a shared volume over HTTP.

## Deploy and verify (staging first)

1. Back up the MongoDB database and existing file storage; review named-volume provisioning with the VPS operator. Keep the old storage backend available for previous images.
2. Deploy the updated `Dockerfile.backend` and `docker-compose.yml` together from the reviewed ref; Compose creates the named volume `rteq_media_data`. Do not remove volumes with `docker compose down -v`.
3. Verify the API container runs under UID 10001, its media mount is writable, and that the mount exists after an API container **recreation** (not merely a restart). Example commands:
   ```sh
   docker compose ps api
   docker compose exec api sh -c 'id && test -w /var/lib/rteq/media && echo media-writable'
   docker volume inspect rteq_media_data
   ```
4. Upload a JPEG, PNG and WebP in the CMS and Shop, verify a valid media URL returned and loads on both English and Greek public pages. Recreate the API container and verify images still load. Confirm old image URLs work when the legacy external object store is configured.
5. Include `rteq_media_data` in off-host backups and recovery drills; **database-only backups are insufficient** for images. Verify disk usage/alerts and free space before activation.

## Operational notes

- An absent/non-absolute `MEDIA_STORAGE_ROOT`, unwritable named volume or disk failure still returns HTTP 503. The server logs the failure type without logging secrets. Do not switch to an ephemeral container filesystem or an unverified remote fallback.
- A successful upload does not bypass normal CMS draft/publish workflow.
- For a different container orchestrator, supply a **durable** read/write mount and set `MEDIA_STORAGE_ROOT` explicitly to its absolute path. Give API UID 10001 read/write permissions.
- When object storage is eventually desired, migrate images with integrity verification and retain the existing `/api/v1/media/{id}` URLs; do not silently change storage keys.
