# Signal Stack

Company intelligence and executive briefing engine.

## Requirements

- Python 3.11+
- Node.js 20.19+ and npm
- A Neon Postgres connection string with `pgvector` enabled
- A Groq API key and a currently supported Groq model to test LLM connectivity
- Docker only if building the backend image locally

## Configure environment

From the `signal-stack` directory, copy the example and edit `.env`:

```powershell
Copy-Item .env.example .env
```

Set `DATABASE_URL`, `GROQ_API_KEY`, and `GROQ_MODEL`. `GROQ_BASE_URL` accepts
either `https://api.groq.com` or the OpenAI-compatible `/openai/v1` URL; the
backend normalizes it for the Groq SDK. `CORS_ORIGINS` is a comma-separated
list of exact origins (scheme + host, no trailing slash). `JOB_TOKEN` is
optional but should be a strong random value in a public deployment.

Set `DATABASE_URL` to the connection string from your Neon project. The backend
accepts Neon’s standard `postgresql://` scheme and selects the psycopg driver.
Retain `sslmode=require`. Enable the `vector` extension in the Neon SQL editor:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

Never paste API keys or database credentials into source files, screenshots,
or chat. CORS is not authentication. The app does not provide user
authentication. The weekly/monthly job endpoints check `JOB_TOKEN` when set,
but the test-schedule endpoint is not protected by that token. Do not put
confidential company information in this public deployment.

## Run locally (PowerShell; uses Neon)

From the `signal-stack` directory, create and activate a virtual environment
and install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --reload
```

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

The API is at `http://localhost:8000`; the React app is at
`http://localhost:5173`. For local browser access, include both
`http://localhost:5173` and `http://127.0.0.1:5173` in `CORS_ORIGINS`.

The backend uses Neon for persistence in local development too. Docker is only
used to build and run the backend container; it is not needed for local
development or the database.

## Setup checks

- `GET http://localhost:8000/health` — API process
- `GET http://localhost:8000/health/database` — Postgres and pgvector status
- `POST http://localhost:8000/health/llm` — sends a short test request to Groq;
  requires `GROQ_API_KEY` and `GROQ_MODEL`
- `http://localhost:8000/docs` — interactive API docs

## Public-source crawling

Only sources explicitly approved for a company are crawled. Start a background
run with `POST /companies/{company_id}/crawls`; read its state from
`GET /companies/{company_id}/crawls`. Source check history is available at
`GET /companies/{company_id}/sources/{source_id}/checks`.

The crawler accepts public HTTP/HTTPS destinations, rejects private-network
addresses, validates redirect destinations, checks and caches `robots.txt`
per host, applies crawl-delay and a minimum two-second per-host request
interval, and enforces request timeouts and a response size cap. It does not
attempt access to login-protected, paywalled, or captcha-protected pages.
Blocked and unavailable sources are recorded rather than bypassed. `robots.txt`
is not permission to reuse content: verify a source's terms and access limits
before approving it. RSS, public Reddit RSS, Hacker News Algolia responses, and
public web pages are retained with their original URLs and publication dates
when the source provides them.

## Deploy the backend to Render and frontend to Vercel

The production layout is a Docker backend on Render, a static frontend on
Vercel, and Neon for Postgres. The Git repository root contains the app in
`signal-stack/`; set the corresponding subdirectory as each host's root.

### Render backend

1. Create a Render **Web Service** from the repository. Set the root directory
   to `signal-stack`, runtime to Docker, and health check path to `/health`.
2. Set these environment variables in Render (never commit their values):
   `DATABASE_URL`, `GROQ_BASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL`,
   `CORS_ORIGINS`, and a strong `JOB_TOKEN`.
3. Set `CORS_ORIGINS` to the exact Vercel production origin plus local origins
   when needed, for example
   `https://signal-stack-murex.vercel.app,http://localhost:5173`.
4. Verify `/health` and `/health/database` after deployment. If an environment
   variable changes, redeploy the service.

### Vercel frontend

1. Import the same repository into Vercel.
2. Set the root directory to `signal-stack/frontend`, build command to
   `npm run build`, and output directory to `dist`.
3. Set `VITE_API_BASE_URL` to the Render API origin, for example
   `https://signal-stack-1xcf.onrender.com`.
4. Redeploy after changing the variable. Open the production site and verify
   the API and database connection indicators.

The currently checked deployment URLs are:

- Frontend: <https://signal-stack-murex.vercel.app/>
- Backend: <https://signal-stack-1xcf.onrender.com/>
- Backend health: <https://signal-stack-1xcf.onrender.com/health>
- Database health: <https://signal-stack-1xcf.onrender.com/health/database>

The `signal-stack/render.yaml` file is an optional backend Blueprint template
for this nested-repository layout. If using a Blueprint, select that manifest
path explicitly. The live frontend is deployed separately on Vercel; do not
create a second Render frontend service for this deployment.

Free Render web instances may sleep while idle, so an in-process APScheduler
job will not run reliably during sleep. Scheduled execution also depends on
the single API process remaining alive; use a durable external scheduler for
production-critical jobs.

## Validate

Backend tests:

```powershell
python -m pytest
```

Frontend lint and production build:

```powershell
cd frontend
npm run lint
npm run build
```
