# Signal Stack Technical Documentation

## Architecture and data flow

The React/Vite application calls a FastAPI REST API. The API persists companies,
profiles, interviews, competitors, approved sources, crawled documents,
developments, briefs, actions, audit reports, settings, and failures in Neon
PostgreSQL. `pgvector` is enabled in the production database, although the
current ranking and deduplication paths do not depend on semantic embeddings.
Groq provides configured structured-generation calls; public websites and
feeds are fetched by the backend. APScheduler runs weekly briefing and monthly
audit jobs in the API process.

```text
Browser (Vercel)
    | HTTP / CORS
FastAPI (Docker on Render)
    |-- Neon PostgreSQL + pgvector
    |-- Groq API (profile, discovery, interview, classification/analysis)
    |-- Public search, websites, and feeds
    `-- APScheduler (weekly job and monthly audit)
```

Local development uses the same Neon database configuration as deployment.
The repository root contains the application under `signal-stack/`; see the
[README](../README.md) for a fresh local setup and deployment steps.

## Discovery, crawling, and compliance

Company research fetches the company's public site and selected same-domain
pages, then runs public-search queries for reviews, competitors, news,
alternatives, and comparisons. A configured LLM returns a structured company
profile. A field is verified only when its quoted evidence matches fetched
page text; unsupported or mismatched citations remain assumptions. Search and
source failures are surfaced as warnings rather than being represented as
verified findings.

Source discovery uses the company profile and interview context to propose
competitors and monitoring sources. Sources are stored with category,
inclusion rationale, and relevance/recentness/credibility scores. A source
must be approved before crawling.

The crawler handles public HTTP(S), web pages, RSS, public Reddit RSS, and
Hacker News Algolia responses. It rejects localhost/private-network targets,
validates redirect destinations, checks and caches `robots.txt`, applies
per-host throttling (including crawl-delay and a minimum two-second interval),
and enforces request timeouts and a response size cap. It does not bypass
logins, paywalls, captchas, access denials, or source terms. Failed and blocked
checks are persisted for review. `robots.txt` is not a substitute for checking
the source's terms of use.

## Deduplication, analysis, and guardrails

URLs are canonicalized by lowercasing scheme/host, removing default ports,
tracking parameters and fragments, sorting remaining query parameters, and
normalizing repeated/trailing slashes. Content is whitespace-normalized and
SHA-256 hashed. An unchanged canonical URL/content version is not re-inserted;
changed page versions are retained, and duplicate content can be linked to an
earlier document.

Analysis first triages documents and then requests a typed structured response
for concrete developments. It excludes founder-stated answers and internal
uploads from external analysis. The evidence snippet must be a literal
substring of the stored document and a source URL must be present. Invalid
evidence, generic actions, non-developments, provider errors, and malformed
responses are rejected or retained for review; they are not converted into
invented feed items. Verification status distinguishes configured official
domains from single-source claims.

The score is a weighted sum of bounded components:

```text
score = 0.25 relevance + 0.25 impact + 0.15 urgency
      + 0.15 credibility + 0.10 recency + 0.10 novelty
recency = exp(-age_days / 14)
novelty = 1 when neither normalized URL nor content hash was previously reported,
          otherwise 0
```

The component values and an explanation are saved alongside each development.
This score is prioritization, not a probability that a claim is true.

## Briefs, scheduling, and reliability

Briefs are assembled from persisted ranked developments and source counts.
They separate categories, opportunities, risks, actions, watch items, source
appendix, and limitations. Empty categories and fewer than three supported
opportunities are stated explicitly; the generator does not pad missing
evidence.

APScheduler is an in-process `AsyncIOScheduler`. On application startup,
company settings are loaded and weekly/monthly cron jobs are registered.
Weekly work creates a crawl run, crawls approved sources, analyzes eligible
documents, and persists a brief. Monthly work persists an audit report.
`max_instances=1` and coalescing prevent overlapping/missed duplicate work
within this scheduler process, but there is no distributed lock or durable
external queue. Jobs can be interrupted by process restart or hosting sleep;
free Render instances can sleep while idle. Do not rely on this design for
production-critical scheduling or run multiple API replicas without adding
distributed coordination. Scheduler-registration exceptions are currently
swallowed without a log in `_schedule_company`, so invalid saved settings can
silently leave a company unscheduled.

Failures are persisted with job and error information. This improves
diagnosability but can expose operational details to anyone who can access the
API. User routes are not authenticated; weekly/monthly manual job endpoints
check `JOB_TOKEN` when configured, but the test-schedule endpoint is not
protected by that token. CORS is not an access control. The current deployment
should be treated as a demo with non-sensitive data.

## Current limitations

The production snapshot in [test evidence](test_evidence/evidence_log.md)
contains crawled documents but no ranked developments. Groq rate limits,
HTTP 413 responses, and invalid structured output prevented analysis from
producing validated items; public search also timed out in observed runs.
Some sources returned HTTP 403, required login/captcha, or did not return
HTML. Those sources were recorded as failures rather than bypassed.

The deployed UI displayed API/database connectivity, but the Monday Brief and
Settings routes still showed “not implemented yet” notices during the
evidence pass. The API has brief, settings, audit, failure, and job endpoints,
but the UI should not be presented as a fully finished workflow. No
ranked-signal screenshot or successful evidence-rich brief can be claimed
while the development count remains zero. The Settings page also received a
browser warning because its API time value (`08:00:00Z`) is not valid for the
HTML time input format.
