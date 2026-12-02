# Cost Statement

## What was used

| Tool/service | Purpose | Cost basis and observed limit |
|---|---|---|
| Neon PostgreSQL + `pgvector` | Persistent application database | Configured on the free tier for this project; database connectivity and `pgvector` were confirmed. Free-tier storage/compute quotas and account billing were not independently audited. |
| Groq API | Structured profile, discovery, interview, classification, and analysis calls | Used with the configured free-tier account/model. Observed rate-limit errors, HTTP 413 payload-too-large responses, and some invalid structured output. Exact model quota and billing were not verified in the provider console. |
| Render | Docker-hosted FastAPI backend | Deployed on the free web-service tier. Idle sleep can delay requests and stop in-process scheduler execution. Current workspace usage and billing were not independently inspected. |
| Vercel | Static React/Vite frontend | Deployed using the free Hobby tier. Provider quota and billing were not independently inspected. |
| DuckDuckGo search (`ddgs`) | Public web-search discovery | No paid search API key was configured. Several searches timed out; the observed run returned no results. |
| Public web pages, RSS, Reddit RSS, Hacker News Algolia | Source discovery and crawling | Public endpoints, subject to availability, access controls, source terms, and rate limits. Some pages denied access, required login/captcha, or returned non-HTML. |
| Python and JavaScript packages | API, database access, crawling, parsing, UI, and build | Open-source dependencies installed from the checked-in Python and npm lock/manifest files. |
| GitHub | Source hosting | Repository remote is configured; account plan/billing was not inspected. |

## Statement

**No paid services were intentionally selected or used for this project.**
This means the project was configured around free tiers and public endpoints;
it is not a verified statement about account invoices, overages, or charges.
No provider billing dashboards were inspected. Check the Neon, Groq, Render,
Vercel, and GitHub account billing pages before submission if an audited
zero-charge statement is required.

## Known limits affecting the result

- Groq rate limits and 413 responses prevented the current corpus from
  producing validated ranked developments; malformed structured output was
  also recorded as a failure.
- Public-search timeouts yielded no verified search results in the observed
  research run.
- Crawler access restrictions (including HTTP 403, login/captcha, and
  non-HTML responses) reduce coverage. The crawler does not bypass them.
- Render free-service sleep makes the in-process scheduler unreliable while
  the backend is asleep. Neon and Vercel quotas can also change; current
  storage/compute/request usage has not been measured against their latest
  limits.
- No paid fallback provider, search API, scheduler, or hosting plan was
  configured.
