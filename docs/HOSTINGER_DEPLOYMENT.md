# Hostinger VPS deployment

The RTEQ repository is a monorepo. Its root contains the `frontend/` and `backend/` directories. Always deploy the repository root so the Node website and FastAPI backend are both included. This resolves the previous “no backend folder” deployment error.

The repository root now has a Docker deployment: `docker-compose.yml` and three Dockerfiles. It runs the React/SEO website, FastAPI API, and MongoDB as a single-node replica set. MongoDB is isolated on a private Docker network and persistent volume; the website/API use the VPS's existing Traefik reverse proxy. Financial posting remains fail-closed until signed launch approvals are configured.

## Hostname and DNS

Use `app.rteqsolutions.com` for both frontend and API after the domain transfer. The frontend serves normal paths; Traefik sends `/api` paths to FastAPI. The public root `rteqsolutions.com` remains on its current website host until the DNS transfer is complete. Add an A record for `app.rteqsolutions.com` pointing to the VPS IP `187.126.13.247` at the active DNS provider. Wait until DNS resolves to the VPS before enabling the domain stack; then Traefik can issue a valid Let's Encrypt certificate over HTTP-01.

### Hostinger Docker Manager deployment

Hostinger Docker Manager imports image based Compose projects. Use `docker-compose.hostinger.yml` in its Compose editor; this profile pulls the official Node, Python, MongoDB, and Git images, fetches this private repository into a private source-code volume, then installs dependencies in the frontend and API containers on first start. The first boot takes longer than a prebuilt image deployment. Set `RTEQ_SOURCE_REF=main` in the Docker Manager Environment editor. The source step synchronizes that ref on each run and supports an existing nonempty volume. Preserve the Environment values and `rteq_mongo_data` volume when redeploying; they contain the database credentials and records.

The first source run generates an Ed25519 deployment key in `rteq_source_keys` and prints only its public key and fingerprint to the source container log. The private key is mounted only into the source container, outside the application code and database. In the repository's **Settings > Deploy keys**, add that public key with a name identifying this VPS and leave **Allow write access** unchecked. Retry deployment after granting the approved read access. No personal GitHub token is needed. GitHub host verification uses its published Ed25519 key, pinned in the Compose profile, over `ssh.github.com:443`. See [GitHub deploy keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys) and [GitHub SSH fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints). Preserve `rteq_source_keys` for future deployments; revoke the corresponding GitHub deploy key when decommissioning the VPS.

### Temporary IP access

The Compose file exposes temporary HTTP routers on the VPS IP and HTTPS routers on `APP_HOST`. While waiting for the domain transfer, set `PUBLIC_APP_URL=http://187.126.13.247` and `APP_HOST=staging.invalid`. The `IP_HOST` default is already `187.126.13.247`.

Hostinger's default Traefik project redirects HTTP to HTTPS before application routers. For the approved IP staging profile, add `--entrypoints.web.http.redirections.entrypoint.priority=1` to Traefik's command list. The explicit RTEQ IP routers at priorities 20 and 110 can then serve HTTP, while other hosts still use the default HTTPS redirect. Traefik excludes unhealthy application containers, so the redirect can remain visible while the application is starting. After enabling the real HTTPS hostname and disabling the IP router, remove this temporary priority override. See [Traefik entrypoint redirection priority](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/).

```sh
docker compose -p rteq -f docker-compose.yml config --quiet
docker compose -p rteq -f docker-compose.yml up -d --build
```

This temporary profile uses plain HTTP. Use it only to view public pages; do not log in or enter passwords, payment details, or other private information. Once DNS points to the VPS, set `APP_HOST=app.rteqsolutions.com`, `IP_HOST=staging.invalid`, and `PUBLIC_APP_URL=https://app.rteqsolutions.com`; Traefik will then serve the domain over HTTPS and the temporary IP router will no longer match.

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
