# Hostinger VPS deployment

## Runtime updates

Changing a Dockerfile updates future builds. Hostinger pulls the exact published image selected by the Compose file. If a security check fails for a pinned image, keep deployment blocked. Review the rebuilt candidate in **Private Hostinger runtime images**, follow the repository's approved publishing process on main, then replace the corresponding image digest with the verified published digest. Keep the two MongoDB services on the same digest. Repeat the security checks against the actual Compose images before rollout.

## Before updating an existing project

Run these checks on the VPS from a separate reviewed checkout that contains the release profile. Use the same Docker account, environment settings and registry login used by Docker Manager. Leave the running project in place during the checks.

1. Record the current source SHA, Compose configuration and image digests privately. Verify a recent restorable database and media backup. Check free disk, RAM, the reverse proxy and current health.
2. For a public repository set `RTEQ_SOURCE_TRANSPORT=https`. For private source use the default `ssh` and the read-only deploy key. Git checkout and private GHCR image pulls are separate checks. Public Git access does not make the four runtime images public.
3. Run `bash deployment/preflight-hostinger.sh FULL_40_CHARACTER_COMMIT_SHA`. It validates required settings, pulls the pinned images and fetches the exact commit into a disposable container directory. It checks release files before exit. A failure stops this check without restarting any service. It does not test the production database, run installation scripts or start a release.
4. Require the GitHub checks for that SHA, including the frontend build and database startup tests. Verify the same release in staging. Compare the candidate against the live configuration before importing any changes. Follow the separate-volume procedure below for an existing prebuilt release. Set `RTEQ_SOURCE_REF` to the verified SHA. Do not rely on a moving main branch between checks and rollout.
5. During the approved update, watch the source, mongo-init, API and frontend logs separately. The source log prints the candidate and previous revision. The default profile builds during startup. The prebuilt production layout serves the verified build directly. Verify both health URLs below, sign-in, media delivery and the published catalogue before announcing completion.

### Existing production releases with separate build volumes

The production project uses a prebuilt frontend, a read-only Python library volume and a separate source volume for each release. Preserve the active profile and these overrides. Importing the generic profile directly can replace the selected source volume and reintroduce a long build during the switch.

1. Work from a separate checkout at the exact reviewed SHA. From there run `RTEQ_PROJECT_DIR=/docker/rteq bash deployment/preflight-hostinger.sh FULL_40_CHARACTER_COMMIT_SHA`. This reads the project environment through Compose and takes the existing project lock for the check only. Verify the proxy address from the actual network before supplying `RTEQ_TRUSTED_PROXY_IPS` if it is only in the live profile. Check the provider job status separately. The file lock coordinates cooperating local scripts only.
2. Stage fresh volumes and build with the selected Node and Python images. Verify source readability as the runtime users. Keep keys and configuration outside the checkout. Check the frozen frontend lockfile, generated icons, service worker, API requirements and library imports. Record the full SHA in `/release/web/.revision` alongside the prebuilt `build` directory. Preserve that volume as read-only when serving. Keep `com.rteq.release` on both services and pin it to the same full SHA as the source job. Retain the prior source, libraries, build, image references, configuration and tested backups.
3. Validate the final rendered candidate privately. Check support for `start_interval` with the VPS Compose and Docker Engine versions. Keep the existing MongoDB, media, private file and scanner data mounts, proxy routing and trusted proxy settings. Preserve MongoDB process initialization, its temporary keyfile mount and health timeout. Do not mix the new 204 readiness probe with an old frontend server. Check `/readyz` in isolation before switching. It verifies local startup independently of public routing.
4. During a separately approved switch hold the project lock for the operation and monitor each service. Confirm the database is writable and the initializer has exited successfully before switching the API. Check the API before switching the website. Do not remove rollback volumes to silence a Compose label warning.
5. Once the proxy has registered the new services, run `python3 deployment/verify_hostinger.py FULL_40_CHARACTER_COMMIT_SHA` on the VPS from the same reviewed checkout. This read-only check expects the production project name, production domains and the new release labels. It checks container health, restart counts, source job output, shared source mounts, database pins and frontend build revision. It compares the public entry files, manifest, Apple icon and worker against the serving container on both hosts and checks the app, login, homepage and API. Redirects, stale pages or missing verification evidence fail the check. Inspect failures before declaring success. The verifier never initiates a deployment or automatic rollback.

If Docker Manager still shows a deployment after cancellation, check the project status and active containers. Avoid starting another rollout while the management operation is pending. Ask Hostinger support to clear a stale management lock if it persists. Do not remove the project or data volumes. A repository change cannot clear a provider-side lock.

If startup fails, keep the first failing service log. Check image authorization on pull errors, the selected transport on source errors, and index or schema messages on API failures. Restore the previous reviewed profile and SHA only after checking database compatibility. Do not blindly roll back database changes. Follow the backup recovery procedure if a migration requires restoration.


The RTEQ repository is a monorepo. Its root contains the `frontend/` and `backend/` directories. Always deploy the repository root so the Node website and FastAPI backend are both included. This resolves the previous “no backend folder” deployment error.

The repository root now has a Docker deployment: `docker-compose.yml` and service Dockerfiles. It runs the React/SEO website, FastAPI API, and MongoDB as a single-node replica set. MongoDB is isolated on a private Docker network and persistent volume; the website/API use the VPS's existing Traefik reverse proxy. Financial posting remains fail-closed until signed launch approvals are configured.

## Hostname and DNS

Production uses `https://rteqsolutions.com` as the canonical origin. Both `rteqsolutions.com` and `www.rteqsolutions.com` must resolve to the deployed reverse proxy. The frontend serves both hostnames; Traefik routes their `/api` paths to FastAPI. Configure an apex A record pointing to the VPS IP `187.126.13.247` (if that is still the current VPS address) and a `www` CNAME to the apex or a matching A record. Wait for both DNS records before issuing or verifying Let's Encrypt certificates. A page loading at `www` does **not** prove the API route works.

### Production apex + www routing

Use these values in Hostinger Docker Manager's private environment editor (do not put credentials into Git):

- `APP_HOST=rteqsolutions.com`
- `PUBLIC_APP_URL=https://rteqsolutions.com`
- `TRUSTED_PROXY_ORIGINS=https://www.rteqsolutions.com`
- `RTEQ_TRUSTED_PROXY_IPS`: the exact verified direct Traefik peer IP address(es) on the proxy network; required by both profiles. Never use a wildcard or CIDR. See [edge security acceptance](EDGE_SECURITY_20261125.md) before recreating services.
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

Use `docker-compose.hostinger.yml` for Hostinger Docker Manager on a Linux AMD64 VPS. The profile pulls digest-pinned images. MongoDB, ClamAV, Python and Node come from private RteQ packages on GitHub Container Registry. The Git and volume initialization helpers use pinned public images. The source job fetches `RTEQ_SOURCE_REF` into the existing source volume. The frontend and API install the repository's dependencies on first start. Preserve the project environment, `rteq_mongo_data`, and the source-key volume during updates.

Configure registry access on the VPS before importing the updated Compose file. Use a GitHub account with read access to the four packages and a classic personal access token scoped to `read:packages`. Supply the token through the VPS credential store or `docker login ghcr.io --username YOUR_GITHUB_LOGIN --password-stdin` under the account used by Docker Manager. Keep the token out of project YAML and application environment variables. Git checkout uses the configured transport independently. [GitHub Container Registry authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

Verify that Docker Manager's account can pull the pinned images before recreating services. From the repository root with the project environment available, run `docker compose -f docker-compose.hostinger.yml pull mongo scanner api frontend`. This downloads the configured images without restarting the services.

With SSH selected and no key present, the first source run generates an Ed25519 deployment key in `rteq_source_keys`, prints the public key and stops for registration. Skip this step for public HTTPS checkouts. The private key is mounted only into the source container, outside the application code and database. In the repository's **Settings > Deploy keys**, add that public key with a name identifying this VPS and leave **Allow write access** unchecked. Retry deployment after granting the approved read access. GitHub host verification uses its published Ed25519 key, pinned in the Compose profile, over `ssh.github.com:443`. See [GitHub deploy keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys) and [GitHub SSH fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints). Preserve `rteq_source_keys` for future deployments; revoke the corresponding GitHub deploy key when decommissioning the VPS.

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

Both current Compose profiles use separate persistent volumes: public managed images under `MEDIA_STORAGE_ROOT=/var/lib/rteq/media` and authenticated private files under `PRIVATE_FILE_STORAGE_ROOT=/var/lib/rteq/private-files`. Keep both existing volumes, MongoDB and source volumes intact. `STORAGE_REQUIRE_MOUNT=1` prevents ephemeral writes. Do not mount either storage volume in the web container or expose it through Traefik.

New images and private files use their respective local storage adapters. Legacy references remain readable through the original object-store adapter while credentials are retained. The CMS storage diagnostic verifies an actual write and readback on the public image volume; it does not prove that legacy files have been migrated. The read-only default migration command inventories references. Explicit `--execute` copies only hash-verified objects to the correct volume and updates unchanged record references after readback. Run only after backup, staging verification and maintenance-window preparation; never delete the original store. Unverified records require separate review.

Both Compose profiles provision the isolated ClamAV service with `CLAMD_HOST=scanner`, `CLAMD_PORT=3310`, signature freshness checks and internal scanning networking. Do not install the older scanner overlay or use the retired executable fallback. See `docs/FILE_SCANNING.md`. Private document uploads remain quarantined until the scan worker records a clean result.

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
