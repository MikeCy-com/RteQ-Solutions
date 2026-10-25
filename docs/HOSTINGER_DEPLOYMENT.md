# Hostinger VPS deployment

The RTEQ repository is a monorepo. Its root contains the `frontend/` and `backend/` directories. Always deploy the repository root so the Node website and FastAPI backend are both included. This resolves the previous “no backend folder” deployment error.

The repository root now has a Docker deployment: `docker-compose.yml`, `Dockerfile.frontend`, and `Dockerfile.backend`. It runs the React/SEO website, FastAPI API, and MongoDB as a single-node replica set. MongoDB is isolated on a private Docker network and persistent volume; the website/API use the VPS's existing Traefik reverse proxy with Let's Encrypt TLS. Financial posting remains fail-closed until signed launch approvals are configured.

## Hostname and DNS

Use `app.rteqsolutions.com` for both frontend and API. The frontend serves normal paths; Traefik sends `/api` paths to FastAPI. The public root `rteqsolutions.com` remains on its current website host. Add an A record for `app.rteqsolutions.com` pointing to the VPS IP `187.126.13.247` at the domain's current DNS provider. The logged-in Hostinger account has no managed DNS domains, so this DNS change must be made where the RTEQ domain is managed. Wait until DNS resolves to the VPS before starting the stack; then Traefik can issue a valid Let's Encrypt certificate over HTTP-01.

## Configure secrets on the VPS

Clone the complete repository and configure secrets outside Git:

```sh
mkdir -p /opt/rteq
git clone https://github.com/MikeCy-com/RteQ-Solutions.git /opt/rteq/RteQ-Solutions
cd /opt/rteq/RteQ-Solutions
cp .env.example .env
chmod 600 .env
```

In `.env`, set `APP_HOST=app.rteqsolutions.com`, the authorized `OWNER_EMAIL`, a unique random `BOOTSTRAP_TOKEN`, a Fernet `ENCRYPTION_KEY`, and a long hexadecimal `MONGO_ROOT_PASSWORD`. Generate secret values on the VPS and keep them out of chat, source control, screenshots, and logs:

```sh
openssl rand -hex 32
openssl rand -base64 32 | tr '/+' '_-' | tr -d '\n'
openssl rand -hex 32
mkdir -p deployment/secrets
openssl rand -base64 756 | tr -d '\n' > deployment/secrets/mongo-keyfile
chown 999:999 deployment/secrets/mongo-keyfile
chmod 400 deployment/secrets/mongo-keyfile
```

Use the random values for the Mongo root password and one-time bootstrap token; use the Fernet output for `ENCRYPTION_KEY`. The Mongo password should remain hexadecimal so it is safe in the MongoDB connection URI. Fill SMTP values only after the approved relay settings are available; email verification and password reset remain unavailable until SMTP is configured. `REACT_APP_GOOGLE_MAPS_API_KEY` is optional and is embedded in the public browser bundle; restrict it to the app hostname and the Maps JavaScript API.

## Validate and start

```sh
docker compose -p rteq -f docker-compose.yml config --quiet
docker compose -p rteq -f docker-compose.yml up -d --build
docker compose -p rteq -f docker-compose.yml ps
```

The one-shot `mongo-init` service initializes the replica set and waits for PRIMARY before starting the API. Check `https://app.rteqsolutions.com/api/health` and confirm it reports `status: ok`. The release stays unapproved until its launch approval process is completed. For the first owner, open `/setup?key=<BOOTSTRAP_TOKEN>`, choose a unique password, and enroll authenticator MFA. Remove or rotate the one-time bootstrap token after setup. Configure daily off-VPS backups before production use.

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
