# Hostinger and Emergent deployment layout

The RTEQ repository is a monorepo. Its root contains sibling `frontend/` and `backend/` folders. The backend is present in Git at `backend/server.py`; a deployment configured with `frontend/` as its source root cannot see that sibling directory. If an installer reports “no backend folder,” first check the selected Git source root or uploaded archive. The complete repository root must contain both folders.

## Hostinger

Hostinger's Web/Cloud Node.js app flow runs the React website. The FastAPI API uses Python, which Hostinger supports on Linux VPS plans; its Web/Cloud plans do not provide the Python runtime needed by this backend ([Hostinger language support](https://www.hostinger.com/support/which-programming-languages-and-frameworks-are-supported-at-hostinger/)). Deploy the website and API as separate services, or run both on a VPS. Do not expect a Node.js Web/Cloud app rooted at `frontend/` to discover or start `../backend`.

### Website service

Use the repository's `frontend/` directory as the Node.js app root:

- Install command: `yarn install --non-interactive`
- Build command: `yarn build`
- Start command: `yarn start:production`
- Working directory: `frontend/`
- Required environment: `NODE_ENV=production`, Hostinger's `PORT`, and `REACT_APP_BACKEND_URL=https://<public-api-host>`

Set `REACT_APP_BACKEND_URL` during the frontend build (the React bundle embeds it) and at runtime (the SEO host uses it for metadata and SEO routes).

For interactive partner-centre pins and hover details on the Google map, also set `REACT_APP_GOOGLE_MAPS_API_KEY` during the frontend build. Restrict this browser key to the production website referrers and the Google Maps JavaScript API. Without it, the directory falls back to a Cyprus Google Maps embed and the partner details list; multi-location pins are unavailable. This is a public browser key, not a server secret.

### API service on a Linux VPS

Clone the complete repository, not only the website subfolder. Run the API with `backend/` as its working directory so local configuration in `backend/.env` can be loaded:

```sh
git clone https://github.com/MikeCy-com/RteQ-Solutions.git /opt/rteq/RteQ-Solutions
cd /opt/rteq/RteQ-Solutions/backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn server:app --host 127.0.0.1 --port 8000
```

Configure the API's secrets and deployment values outside Git. At minimum, `MONGO_URL`, `DB_NAME`, and `APP_ORIGIN` are required by `backend/core.py`. Put the API behind HTTPS using the VPS reverse proxy, and set `APP_ORIGIN` to the public website origin. If multiple website origins are intentionally used, configure `TRUSTED_PROXY_ORIGINS` explicitly. The public frontend URL must point to the HTTPS API origin. Store no production credentials in the repository.

Optional Twilio SMS setup uses server-side environment values `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and either `TWILIO_FROM_NUMBER` or `TWILIO_MESSAGING_SERVICE_SID`. Keep the credentials in the VPS environment or a protected environment file. Marketing campaigns and automations remain draft-only until consent, unsubscribe handling, queue delivery, and operational approval are configured.

## Emergent deployment

Import the repository root, not `frontend/` alone. Before starting a deployment, confirm the selected source contains both `frontend/package.json` and `backend/server.py`. If `backend/server.py` is absent from the selected source, the deployment is using a subdirectory or incomplete archive; change its source to the repository root. Hostinger's managed GitHub Web App flow deploys Node.js applications. This FastAPI service needs a separate Linux VPS service; a Node.js-only application root cannot start Python by copying the backend folder into it. The exact app-root and build settings must be selected in the Hostinger dashboard. Hostinger's current GitHub Node.js deployment flow is documented [here](https://www.hostinger.com/support/how-to-deploy-a-nodejs-website-in-hostinger/).

## Verify the selected source

From the source root, these paths must exist:

```text
frontend/package.json
frontend/website-server.cjs
backend/server.py
backend/requirements.txt
```

The backend folder is already tracked on `main`. Changing Hostinger's app root or importing the repository root is a deployment setting; it does not require copying backend files into the frontend directory.
