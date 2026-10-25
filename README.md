# RTEQ Solutions

RTEQ OS is a monorepo containing the React website, FastAPI backend, Android app, and desktop POS shell.

## Repository layout

- `frontend/` — React website and its Node.js SEO/static host.
- `backend/` — FastAPI API (`server.py`) and pinned Python dependencies.
- `mobile/` — Android customer/dealer app.
- `desktop/pos-shell/` — desktop point-of-sale shell.

## Deployment

The repository root is the folder containing both `frontend/` and `backend/`. Do not use `frontend/` as the source root for a deployment that expects the API; that directory intentionally contains only the website.

For the supported Hostinger split, deploy `frontend/` as the Node.js website and run `backend/` as a separate Python service on a Linux VPS. Hostinger Web/Cloud Node.js apps do not run this Python API. See [Hostinger deployment instructions](docs/HOSTINGER_DEPLOYMENT.md).

For an Emergent deployment, import the repository root so both application directories are included.
