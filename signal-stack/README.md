# Signal Stack

Company intelligence and executive briefing engine.

## Requirements

- Python 3.11+
- Node.js 20.19+ and npm
- A Neon Postgres connection string with `pgvector` enabled
- A Render account connected to the repository for deployment
- A Groq API key and a currently supported Groq model to test LLM connectivity

## Configure environment

The root `.env` is ignored by Git. Set `DATABASE_URL`, `GROQ_API_KEY`, and `GROQ_MODEL` there. `GROQ_BASE_URL` accepts either `https://api.groq.com` or the OpenAI-compatible `/openai/v1` URL; the backend normalizes it for the Groq SDK.

Set `DATABASE_URL` to the connection string from your Neon project. The backend accepts Neon’s standard `postgresql://` scheme and selects the psycopg driver. Retain `sslmode=require`. Enable the `vector` extension in the Neon SQL editor:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

Never paste API keys or database credentials into source files or chat.

## Run locally (PowerShell; uses Neon)

From the `signal-stack` directory, create and activate a virtual environment and install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --reload
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

The API is at `http://localhost:8000`; the React app is at `http://localhost:5173`.

The backend uses Neon for persistence in local development too. Docker is only used by Render to build and run the backend container; it is not needed for local development or the database.

## Setup checks

- `GET http://localhost:8000/health` — API process
- `GET http://localhost:8000/health/database` — Postgres and pgvector status
- `POST http://localhost:8000/health/llm` — sends a short test request to Groq; requires `GROQ_API_KEY` and `GROQ_MODEL`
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

## Deploy to Render

1. Push this repository to GitHub and create a Render Blueprint from `render.yaml`. Render builds the backend from the root `Dockerfile` and builds the frontend as a static site.
2. Set `DATABASE_URL`, `GROQ_API_KEY`, and `GROQ_MODEL` in the Render dashboard when prompted. Keep these values in Render's environment settings, not in the repository.
3. The blueprint configures the API and static frontend. Confirm the API `/health` endpoint and frontend are live, and update `CORS_ORIGINS` if the frontend URL differs.
4. Free web instances may sleep while idle, so an in-process APScheduler job will not run reliably during sleep. Demonstrate scheduled jobs on an active process or configure a separate supported scheduler and disclose the limits.

## Frontend build

```powershell
cd frontend
npm run build
```
