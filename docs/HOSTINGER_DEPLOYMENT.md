# Hostinger VPS deployment

The RTEQ repository is a monorepo. Its root contains the `frontend/` and `backend/` directories. Always deploy the repository root so the Node website and FastAPI backend are both included. This resolves the previous “no backend folder” deployment error.

The repository root now has a Docker deployment: `docker-compose.yml` and three Dockerfiles. It runs the React/SEO website, FastAPI API, and MongoDB as a single-node replica set. MongoDB is isolated on a private Docker network and persistent volume; the website/API use the VPS's existing Traefik reverse proxy. Financial posting remains fail-closed until signed launch approvals are configured.

## Hostname and DNS

Production uses `https://rteqsolutions.com` as the canonical origin. Both `rteqsolutions.com` and `www.rteqsolutions.com` must resolve to the deployed reverse proxy. The frontend serves both hostnames; Traefik routes their `/api` paths to FastAPI. Configure an apex A record pointing to the VPS IP `187.126.13.247` (if that is still the current VPS address) and a `www` CNAME to the apex or a matching A record. Wait for both DNS records before issuing or verifying Let's Encrypt certificates. A page loading at `www` does **not** prove the API route works.

### Production apex + www routing

Use these values in Hostinger Docker Manager's private environment editor (do not put credentials into Git):

- `APP_HOST=rteqsolutions.com`
- `PUBLIC_APP_URL=https://rteqsolutions.com`
- `TRUSTED_PROXY_ORIGINS=https://www.rteqsolutions.com`
- `IP_HOST=187.126.13.247` only if that remains the assigned VPS IP.

Both Compose profiles configure matching public frontend **and** API routers:
`Host(rteqsolutions.com) || Host(www.rteqsolutions.com)` for the website and the same host pair plus `PathPrefix(/api)` for FastAPI. The API router keeps priority 100, above the frontend router's priority 10. The browser uses same-origin `/api/v1` requests in production, retaining host-only Secure cookies, same-site CSRF, and avoiding cross-host CORS calls. The backend allows the exact additional `www` origin for CSRF checks; it does not allow `*`.

Changing YAML in the repository is not sufficient: **update/reimport the Docker Manager Compose project and recreate the frontend and API services** so the new Traefik labels and backend origin allowlist take effect. On Hostinger's image-only profile, the `source` job must first fetch the new main branch. Confirm no existing external Traefik router claims either hostname and that TLS certificates cover both names.

Validate both browser hosts **and** both API hosts:

```sh
curl -i https://rteqsolutions.com/api/health
curl -i https://www.rteqsolutions.com/api/health
curl -I https://rteqsolutions.com/
curl -I https://www.rteqsolutions.com/
```

Expect HTTP 200 with the JSON health response at both API URLs and an HTTPS page at both website URLs. In DevTools → Network on either hostname, application calls should target **the same hostname** under `/api/v1/`. Sign in and test an authorized POST from the `www` hostname, too, because a successful health GET alone does not verify CSRF permissions. The browser uses host-only session cookies, so a sign-in on `rteqsolutions.com` will not automatically authenticate the separate `www.rteqsolutions.com` hostname. A canonical `www`-to-apex redirect can be added later if a single shared browser session is preferred.

The initial staging profile may still use `APP_HOST=srv2094642.hstgr.cloud` and its corresponding `PUBLIC_APP_URL`. Do not point public `www` DNS at an unapproved staging instance. Local development continues to use a separately configured `REACT_APP_BACKEND_URL`, while production uses same-origin API paths.

### Hostinger Docker Manager deployment

Hostinger Docker Manager imports image based Compose projects. Use `docker-compose.hostinger.yml` in its Compose editor; this profile pulls the official Node, Python, MongoDB, and Git images, fetches this private repository into a private source-code volume, then installs dependencies in the frontend and API containers on first start. The first boot takes longer than a prebuilt image deployment. Set `RTEQ_SOURCE_REF=main` in the Docker Manager Environment editor. The source step synchronizes that ref on each run and supports an existing nonempty volume. Preserve the Environment values and `rteq_mongo_data` volume when redeploying; they contain the database credentials and records.

The first source run generates an Ed25519 deployment key in `rteq_source_keys` and prints only its public key and fingerprint to the source container log. The private key is mounted only into the source container, outside the application code and database. In the repository's **Settings > Deploy keys**, add that public key with a name identifying this VPS and leave **Allow write access** unchecked. Retry deployment after granting the approved read access. No personal GitHub token is needed. GitHub host verification uses its published Ed25519 key, pinned in the Compose profile, over `ssh.github.com:443`. See [GitHub deploy keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys) and [GitHub SSH fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints). Preserve `rteq_source_keys` for future deployments; revoke the corresponding GitHub deploy key when decommissioning the VPS.

### Staging HTTPS before the domain transfer

Use the existing VPS hostname while waiting for the domain transfer: `APP_HOST=srv2094642.hstgr.cloud`, `PUBLIC_APP_URL=https://srv2094642.hstgr.cloud`, and `IP_HOST=187.126.13.247`. Verify its public A record points to this VPS before deployment. The Compose profiles route the hostname over HTTPS through the existing Let's Encrypt resolver. Requests to the old HTTP IP address redirect to the configured HTTPS hostname, preserving the path.

Hostinger's default Traefik project redirects HTTP to HTTPS before application routers. Keep `--entrypoints.web.http.redirections.entrypoint.priority=1` in Traefik's command list while supporting old IP bookmarks. The explicit RTEQ IP routers at priorities 20 and 110 then redirect to the canonical hostname, instead of sending the browser to an IP address with a mismatched certificate. Other hosts retain their default HTTPS redirect. Traefik excludes unhealthy application containers, so the application redirect may be unavailable while containers start. See [Traefik entrypoint redirection priority](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/).

```sh
docker compose -p rteq -f docker-compose.yml config --quiet
docker compose -p rteq -f docker-compose.yml up -d --build
```

Plain HTTP cannot retain the application's `Secure`, `__Host-` session cookies. The former public-only HTTP profile is unsuitable for admin/portal sign-in. Account forms now display HTTPS instructions on insecure public origins, and successful login/MFA must be followed by a matching persisted `/auth/session` response before the workspace opens. Expired sessions return to sign-in; transient session-service errors show a retry state instead of being treated as logout. A page render failure keeps the workspace menu and offers retry.

For production, set `APP_HOST=rteqsolutions.com`, `PUBLIC_APP_URL=https://rteqsolutions.com` and `TRUSTED_PROXY_ORIGINS=https://www.rteqsolutions.com`; old IP bookmarks will redirect to the apex domain. To discontinue IP redirects entirely, set `IP_HOST=staging.invalid` and remove the temporary Traefik priority override. Preserve all database credentials, encryption keys, owner data, source-key and database volumes throughout these changes.

The admin-session repair was validated locally with 68 frontend suites (194 tests), a successful production frontend build, and four sensitive-logging regressions using Uvicorn's actual access formatter. The log redactor retains the formatter's five access arguments while redacting query secrets; this prevents the repeated access-log formatting tracebacks observed on the VPS. Live HTTPS/cookie/navigation verification is a separate deployment check, not implied by these local tests.

## Persistent image and file storage (Hostinger)

The API no longer needs the Emergent object-store proxy for **new uploads** when
the Docker profile uses `STORAGE_BACKEND=local` (the Hostinger and built Compose
profiles default to this). Both profiles now mount `rteq_media_data` at
`/var/lib/rteq/assets`; the one-shot `storage-init` step sets ownership for
API UID 10001. Never mount this directory in the public web container or expose
it from Traefik. Public CMS/shop images are served **only** by the existing
`/api/v1/media/{id}` endpoint; sensitive files remain behind existing authenticated
download routes. This is a private data volume, **not** a public uploads folder.

In Docker Manager **reimport the new Compose YAML**, preserve the MongoDB
and source volumes, and create the new media volume. Recreate the API service
after settings have been reviewed. Verify the container has write access
to the mounted directory. The `storage-init` step must complete before API startup.

Critical migration warning: existing objects stored with the old Emergent
backend are **not copied** merely by switching storage providers. Keep the
old store intact; optionally set `STORAGE_FALLBACK_TO_REMOTE=1` and provide
`EMERGENT_LLM_KEY` privately while a controlled, verified migration copies
the original object paths and checksums into the new volume. If the legacy
store is unavailable, old image references may continue returning 503 until
restored from backups. Never delete an original object during migration
without verifying the copied bytes, metadata, permissions and restore path.
Do not print keys or image data in diagnostic logs.

The CMS media library now includes a staff-only storage readiness indicator.
It tests an actual temporary read/write on the API's mounted volume, not just
the presence of an environment variable. A ready result is **not** proof that
existing remotely stored images have been migrated: test their URLs separately.

Vehicle-photo and customer-document uploads now quarantine immediately and
queue a durable malware scan, like support and tuning files. The existing
download gate is intentionally retained: a scanner must be healthy to
release these files. The API supports either a local `MALWARE_SCANNER`
executable or an isolated ClamAV daemon via `CLAMAV_HOST`/`CLAMAV_PORT`.
The standard Hostinger Python API image does not include a scanner binary.
An **optional**, private-network `docker-compose.scanner.yml` is available,
with a persistent ClamAV signature volume; this is not enabled by default.
ClamAV recommends approximately **4 GiB scanner RAM**. Verify VPS RAM/disk
capacity before enabling it, and never publish clamd TCP port 3310. **Do not
claim quarantined uploads are usable until they pass a real scan and change
to clean.** See `docs/IMAGE_UPLOAD_AUDIT.md`.

### Operational health verification after a future staging deployment

Use **Administration → Operations Alerts** to review the new restricted,
MFA-protected system health snapshot and incident history. Verify the private
media mount and scanner availability, and compare email/AI/file-scan/report/
payment job counts to the staging work queues. A configured SMTP provider is
not proof of successful delivery, and external storage credentials alone do
not verify file persistence. The display marks aged or oversized queues for
review and indicates when health results are stale.

See `docs/OPERATIONS_HEALTH.md` for security boundaries, operational
thresholds and a pre-production acceptance checklist. Do not consider a green
health label a replacement for backup restoration or payment/email tests.

### Mandatory persistent mount and legacy image migration

Both Compose API profiles now set `STORAGE_REQUIRE_MOUNT=1`. The object-store
adapter checks Linux `/proc/self/mountinfo` before accepting local uploads,
and CMS storage readiness also fails when the expected Docker volume is
absent. This prevents uploads to an ephemeral container directory.

Before migrating older media, review `docs/IMAGE_UPLOAD_AUDIT.md` and run
`python media_migration.py` from inside the running API container for a
**read-only audit**. The optional `--execute` mode copies only missing assets
with integrity checks, and deliberately never deletes the original objects.
The migration requires the old object-store credentials and a real Docker
media volume. Preserve the old keys and database backups until both old and
new images have been independently opened and checked.

Verification after reimport: upload a small JPEG using CMS → Media, verify
its `/api/v1/media/<id>` GET returns image/webp, restart the API container
and verify the same URL still returns the same content. Also verify an event
cover image, a gallery image, and a Shop product image. Test failure cases
(unsupported files, oversized images, and insufficient storage) and verify a
non-staff account cannot upload. Back up `rteq_media_data` daily **alongside**
MongoDB, encrypt backups, and perform periodic restore tests.

Event changes: saving an event with venue and a short start/end window now
prepares hourly registration slots; the original Venue remains location one.
Publishing/reviewing the changed event is still required for public bookings.
New event registrations appear under Workspace → Appointments → Event
appointments and send a staff in-app notification. Operational customer
emails still require working SMTP and approved automation configuration;
the code change does not imply successful outbound email delivery.

## Configure secrets on the VPS

Clone the complete repository and configure secrets outside Git:

```sh
mkdir -p /opt/rteq
git clone https://github.com/MikeCy-com/RteQ-Solutions.git /opt/rteq/RteQ-Solutions
cd /opt/rteq/RteQ-Solutions
cp .env.example .env
chmod 600 .env
```

In `.env`, set the authorized `OWNER_EMAIL`, a unique random `BOOTSTRAP_TOKEN`, a Fernet `ENCRYPTION_KEY`, long hexadecimal `MONGO_ROOT_PASSWORD` and `MONGO_APP_PASSWORD` values, and a random `MONGO_REPLICA_KEY`. Generate secret values on the VPS and keep them out of chat, source control, screenshots, and logs:

```sh
openssl rand -hex 32
openssl rand -base64 32 | tr '/+' '_-' | tr -d '\n'
openssl rand -hex 32
openssl rand -hex 32
openssl rand -hex 32
```

Use separate random values for the Mongo root password, Mongo application password, Mongo replica key, and one-time bootstrap token; use the Fernet output for `ENCRYPTION_KEY`. Both Mongo passwords should remain hexadecimal so they are safe in the connection URI. The Mongo root account is limited to MongoDB initialization; the API uses a `readWrite` account scoped to the `rteq` database. Fill SMTP values only after the approved relay settings are available; email verification and password reset remain unavailable until SMTP is configured. `REACT_APP_GOOGLE_MAPS_API_KEY` is optional and is embedded in the public browser bundle; restrict it to the app hostname and the Maps JavaScript API.

## Validate and start

```sh
docker compose -p rteq -f docker-compose.yml config --quiet
docker compose -p rteq -f docker-compose.yml up -d --build
docker compose -p rteq -f docker-compose.yml ps
```

The one-shot `mongo-init` service initializes the replica set, waits for PRIMARY, and installs the strict collection validators from `backend/collection_validators.json` before starting the API. The API checks matching validators without issuing privileged `collMod` commands; its database account remains scoped to `readWrite`. Schema changes require rerunning `mongo-init` before the API starts. Check `https://app.rteqsolutions.com/api/health` and confirm it reports `status: ok`. The release stays unapproved until its launch approval process is completed. For the first owner, open `/setup?key=<BOOTSTRAP_TOKEN>`, choose a unique password, and enroll authenticator MFA. Remove or rotate the one-time bootstrap token after setup. Configure daily off-VPS backups before production use.

## Operational gates

This VPS deployment does not itself configure SMTP, malware scanning, object-store deletion, Google Maps, Stripe/Revolut, Twilio, or provider credentials. Do not enable those features until their verified settings and approvals exist. The app can start while optional integrations are unconfigured, but it must not be described as fully launch-ready while the documented release gates remain open.

## Emergent source-root check

For any separate Emergent deployment, select the repository root rather than `frontend/`. These tracked paths must exist in the selected source:

```text
frontend/package.json
frontend/website-server.cjs
backend/server.py
backend/requirements.txt
```

A Node-only app rooted at `frontend/` cannot start the sibling Python backend. Hostinger's managed Node app flow and the VPS Compose deployment are separate services.
