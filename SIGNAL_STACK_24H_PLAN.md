# Signal Stack: 24-Hour Build Plan (Assignment-Aligned)

> **Selected stack:** React + Tailwind · FastAPI · Neon PostgreSQL with `pgvector` · Groq API · Requests + BeautifulSoup · public search/RSS sources · PyMuPDF + Pandas + openpyxl · APScheduler · Docker for the Render backend · Render static hosting for the frontend. Use Neon locally and in production; Docker is not used for the database or local development.
>
> **Strategy:** deliver the assignment's end-to-end workflow in vertical slices. This is an aggressive 24-hour sprint plan, not the assignment deadline: the brief allows 48–72 hours. Finish and validate required behavior before optional infrastructure.

---

## 0. Reality check (read this first)

24 hours is **very tight**. Keep the required product small and avoid infrastructure that does not directly improve the assignment result:

| Risk | Decision |
|---|---|
| Scope too big | Follow the **cut list** (Section 10). Never cut: real crawling, evidence links, dynamic discovery, adaptive interview, implication-based brief, scheduler, and honest no-data handling. |
| React UI eats time | Use **Vite + Tailwind**, one `api.js` client, plain components, **no state library, no UI kit**. Build only required views; tables and forms are enough. |
| Free-tier/model limits change | Verify current model availability, rate limits, and terms before choosing a provider. Keep model names configurable and make unavailable-service errors visible. Never assume a paid fallback. |
| Embedding infrastructure adds risk | PostgreSQL, exact/hash deduplication, and simple relevance checks are enough for the first working version. Add embeddings only if required workflows work and a measured need justifies the extra dependency. |
| Render/scheduler limits | Deploy the API and static frontend to Render. A sleeping free web service cannot run its in-process scheduler while asleep; demonstrate scheduling while the service is awake or use a separate scheduler and document the limitation. Verify current quotas before relying on a free tier. |
| Persistence | PostgreSQL is the source of truth. Do not rely on ephemeral files for history; document hosting/database retention limits and provide a reproducible local option. |
| Fabricated data = auto-fail | Evidence snippet must be a **substring** of the fetched text (validated in code). |

**Time assumption:** one person, ~20 focused hours inside the 24. Use remaining time within the 48–72-hour assignment window for debugging, stress tests, documentation, and the demo. If you have a teammate, parallelize React work after agreeing on API contracts.

---

## 1. What each technology does (keep only what earns its complexity)

| Technology | Role in this project |
|---|---|
| **React + Tailwind** | Dashboard: setup, profile, interview, signal stack, source manager, feed, brief, settings |
| **FastAPI** | REST API + background tasks + job trigger endpoints |
| **Neon PostgreSQL + pgvector** | Durable relational data and vector storage; use the same Neon database for local development and deployment |
| **Groq API** | Research profile, interview questions, source/development analysis, and brief writing; confirm currently available models and free-tier limits |
| **Requests + BeautifulSoup** | Fetch pages, extract main text, find links/feeds, robots-aware crawler |
| **Search APIs / RSS** | DuckDuckGo (`ddgs`), Google News RSS, Hacker News Algolia API, Reddit RSS, competitor blog feeds |
| **PyMuPDF** | Internal PDF uploads |
| **Pandas + openpyxl** | Internal CSV/Excel uploads |
| **APScheduler** | Weekly brief job + monthly audit job, configurable from Settings |
| **Docker + Render** | Build/run the FastAPI backend container on Render and host the Vite frontend as a Render static site; configure Neon and Groq credentials as environment variables |

---

## 2. Architecture

```
React (Vite+Tailwind on Render) ──HTTP──▶ FastAPI (Docker on Render) ──▶ Neon PostgreSQL + pgvector
                                   │  ├──▶ Groq API (free tier, subject to current limits)
                                   │  ├──▶ Web (requests/BS4, RSS, search)
                                   │  └──▶ APScheduler (weekly + monthly jobs)
```

### Repo structure

```
signal-stack/
├── README.md  .env.example  .env (gitignored)  Dockerfile  .dockerignore  render.yaml
├── backend/
│   ├── main.py                 # FastAPI app, CORS, startup (scheduler)
│   ├── config.py               # env vars
│   ├── db.py                   # SQLAlchemy engine/session
│   ├── models.py               # tables
│   ├── schemas.py              # pydantic
│   ├── routers/                # companies, interview, sources, feed, brief, jobs, uploads, settings
│   ├── services/
│   │   ├── llm.py              # Groq wrapper: retries, validated output, safe caching
│   │   ├── research.py         # site + search research → profile
│   │   ├── interview.py        # adaptive questions
│   │   ├── discovery.py        # competitors + sources
│   │   ├── crawler.py          # robots, rate limit, fetch, RSS, Reddit, HN
│   │   ├── dedup.py            # normalized URL + content hash
│   │   ├── classifier.py
│   │   ├── analyzer.py         # triage + deep analysis + snippet validation
│   │   ├── ranker.py
│   │   ├── internal_intel.py   # PyMuPDF/pandas/openpyxl
│   │   ├── brief.py
│   │   ├── audit.py
│   │   └── jobs.py             # weekly_job, monthly_job, failure logging
│   ├── prompts/                # *.txt prompt files
│   └── tests/
├── frontend/
│   └── src/ (api.js, App.jsx, pages/*, components/*)
├── samples/                    # 3 generated briefs
└── docs/                       # technical_doc.md, cost_statement.md, test_evidence/
```

---

## 3. Data model

### PostgreSQL tables (key columns)

```
companies(id, name, url, industry, created_at)
profile_fields(id, company_id, field, value, status[verified|assumption|founder_stated|skipped], evidence_url, evidence_quote, updated_at)
interview_qa(id, company_id, idx, topic, question, answer, skipped, is_followup, updated_at)
competitors(id, company_id, name, url, kind[direct|substitute], why_relevant)
sources(id, company_id, category[customers|competitors|market|internal], name, url, source_type[rss|web|reddit|hn|news_query|upload],
        reason, s_specific, s_recent, s_credible, status[discovered|approved|rejected|inactive|dead|blocked],
        robots_ok, last_checked, last_success, fail_count, relevance, created_at)
documents(id, company_id, source_id, url, canonical_url, title, content, content_hash,
          published_at, discovered_at, duplicate_of)
developments(id, company_id, document_id, category, competitor_id,
             what_happened, event_date, source_url, evidence_snippet,        -- FACT fields
             verified_status, verification_reason,
             why_it_matters, business_area, impact_type, urgency, suggested_action,  -- INTERPRETATION fields
             source_reliability, evidence_strength, strategic_relevance,    -- three separate measures
             sc_relevance, sc_impact, sc_urgency, sc_credibility, sc_recency, sc_novelty,
             final_score, score_explanation, created_at)
internal_uploads(id, company_id, filename, type, uploaded_at)
internal_findings(id, company_id, upload_id, kind[objection|lost_deal|request|pattern|risk], text, frequency, quote)
briefs(id, company_id, period_start, period_end, markdown, html, created_at)
brief_actions(id, brief_id, action, owner, priority, status)
crawl_runs(id, company_id, run_type, started_at, finished_at, status, sources_checked, new_docs, errors jsonb)
source_checks(id, source_id, checked_at, status, http_status, items_found, new_items, error)
audit_reports(id, company_id, created_at, markdown, findings jsonb)
settings(company_id, brief_day, brief_time, timezone, monitor_freq_hours, refresh_freq_days, audit_enabled)
failures(id, job, company_id, error, created_at)
llm_cache(prompt_hash PK, model, response, created_at)
```

---

## 4. Hour-by-hour plan

### H0-1: Setup
- [x] Create the repository structure, `.env`/`.env.example`, Python venv, and install required dependencies (FastAPI, SQLAlchemy, pgvector, Groq, requests/BeautifulSoup, feedparser, PDF/CSV/XLSX parsers, APScheduler, upload support)
- [x] `npm create vite@latest frontend -- --template react`, add Tailwind
- [x] Put `GROQ_BASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL`, and `DATABASE_URL` in the gitignored `.env`; use Groq's API URL and Neon connection string
- [x] Test one Groq call, surface errors clearly, and configure a currently available model
- [ ] Verify the configured Groq model's current free-tier rate and token limits
- [x] Use Neon for local development and hosted persistence
- [x] Configure the Render Blueprint for a Docker backend and static frontend
- [ ] Verify current Render free-tier limits and perform the deployment smoke test

### H1-3: Infrastructure + early deployment smoke test
- [x] `models.py` + create all project tables on application startup
- [x] `llm.py`: Groq wrapper with bounded retry/backoff, Pydantic-validated JSON responses, and PostgreSQL response caching
- [x] FastAPI skeleton + `/health`; React shell with sidebar navigation + `api.js`
- [x] Enable the `vector` extension in Neon; verify Neon connection and startup table creation, backend tests, frontend build/lint, and a successful Groq structured JSON smoke call. Normalize Groq's `/openai/v1` URL suffix for the SDK.

**Checkpoint (complete):** `/health` works, all 17 tables are created at startup, Neon and pgvector checks pass, and the Groq structured JSON smoke call succeeds.

### H3-5.5: Company setup + research (+ Setup & Profile pages)
- [x] `POST /companies` {name, url}
- [x] `research.py`:
  1. Fetch homepage + up to ~8 same-domain pages (about, product, pricing, blog, FAQ) via Requests + BS4. Check robots.txt.
  2. `ddgs` searches: `"{name}" reviews`, `competitors`, `news`, `alternatives`, `vs`; surface source failures as warnings.
  3. Configured LLM → structured profile JSON; verified facts require an exact fetched-page URL and quote. Unsupported or mismatched citations are downgraded to assumptions.
  4. Store profile facts with evidence and status in `profile_fields`.
- [x] UI: setup form, profile table with badges (Verified / Assumption / Founder-stated), inline edit

**Checkpoint (complete):** MeetUniversity was researched and saved in Neon after fetching four same-domain pages. Its verified business-summary quote was manually checked against the About page; unsupported citations were downgraded to assumptions. The latest DDGS run returned temporary failures (reported as UI warnings); retry search when the provider is available.

### H5.5-8: Adaptive interview (+ Interview page)
- [ ] Coverage topics (from PS): business lines/revenue, top segments, customer problems, why customers choose you, competitors/substitutes, market changes, material risks, growth priorities, internal data, decisions to support
- [ ] `GET /interview/next?company_id=` → configured LLM gets profile + Q&A history + uncovered topics → `{question, topic, why_asking, is_followup}`
- [ ] Repeat check against prior core and follow-up questions; regenerate when a question substantially repeats one already asked
- [ ] `POST /interview/answer` (answer or skip) → extract facts → upsert `profile_fields` (`founder_stated`)
- [ ] Ask one question at a time; deliver 10 company-specific core questions, with relevant follow-ups tracked separately. Allow skips and answer edits.
- [ ] UI: chat-style, Skip button, n/10 progress; edit past answers via Profile page

**Checkpoint:** MeetUniversity vs. a SaaS company give clearly different questions. Save both as evidence.

### H8-11.5: Discovery, Signal Stack, Source Manager
- [x] `discovery.py` **(no hard-coded lists)**:
  - **Competitors:** LLM generates queries from profile + interview → ddgs → candidate domains → LLM classifies (direct/substitute + why) → verify homepage loads → keep 5-10
  - **Customers:** LLM extracts customer *problems* → queries for subreddits/forums/Quora/review sites → Reddit RSS search URLs (`reddit.com/search.rss?q=...`) built from problem phrases
  - **Competitors (monitoring):** each competitor's blog/news/pricing/careers URLs + Google News RSS query per competitor; auto-detect RSS via `<link rel="alternate">`
  - **Market:** LLM names relevant regulators/bodies/industry outlets → search → official sites + Google News RSS keyword queries + HN Algolia
  - **Internal:** upload slot
  - Validate each: HTTP reachable, robots allowed, last-updated/recency, then LLM writes `reason` + scores Specific/Recent/Credible
  - Target **≥20 for MeetUniversity** (≈6 customers, ≈8 competitors, ≈6 market)
- [x] Endpoints: list/approve/reject/add/remove sources, "Approve all recommended"
- [x] UI: Signal Stack (4 tabs with inclusion reasons) + Source Manager (add/remove/approve, health, check history, and duplicate visibility)

**Checkpoint (implemented):** MeetUniversity discovery produced 29 persisted sources and 26 sources in the latest discovery response, with reasons and category counts. SaaS discovery produced 22 sources and 10 competitors, demonstrating company-different discovery.

### H11.5-14.5: Crawler, dedup, classification (+ start the MeetUniversity crawl)
- [x] `crawler.py`:
  - robots.txt via `urllib.robotparser` (cached per domain), crawl-delay, ≥2 s per-domain throttle, UA string, timeouts, size cap
  - Accept only HTTP(S) source URLs; reject localhost/private-network destinations and re-check redirect targets
  - By type: RSS (feedparser, only items newer than `last_success`), web (BS4 text extraction, **hash compare to detect changed pages**), permitted public discussion feeds (keep verbatim post text for customer language), HN API, news query RSS
  - Use approved public sources, respect robots/access restrictions, and record blocked or unavailable sources without bypassing restrictions. Source terms must be reviewed before approval (documented in README; terms cannot be reliably auto-detected).
  - Never bypass logins/paywalls/captchas → mark `blocked`
  - Every run writes `crawl_runs` and per-source `source_checks`; failures → `failures`
- [x] `dedup.py`: normalized URL → SHA-256 content hash → `duplicate_of`; unchanged URL/content is not re-inserted; changed pages are stored as new versions
- [x] `classifier.py`: batch LLM classification where available → type tags (launch, pricing, partnership, hiring, regulation, complaint, request…)
- [x] **Run MeetUniversity crawl in the background now** (build while it collects)

**Checkpoint (executed):** Two background MeetUniversity crawls completed. The first checked 10 approved sources, stored 7 documents, and recorded two blocked sources (HTTP 403 / access gate) without bypassing them. The second checked 8 still-approved sources and stored two changed-page versions; identical content is deduplicated (covered by tests). Nine linked documents are persisted, with classifications and source-check history. Publication dates are retained only when supplied by the source (one current document had one; the others did not publish a date, so dates are left unset rather than fabricated).

### H14.5-17.5: Analysis, ranking, internal intel (+ Feed page)
- [x] **Stage 1, cheap triage:** deterministic keyword/profile relevance checks, then batch LLM relevance filtering where available; uncertain, omitted, and model-unavailable documents remain in the review queue
- [x] **Stage 2, deep analysis** (configured LLM), strict JSON: `what_happened`, `event_date`, `evidence_snippet`, `verified_status` + reason, `business_area`, `impact_type`, `urgency`, `why_it_matters`, `suggested_action`, `source_reliability`, `evidence_strength`, `strategic_relevance`
- [x] **Guardrails in code:**

```python
def valid(dev, doc_text):
    return bool(dev["evidence_snippet"]) and \
           dev["evidence_snippet"].strip().lower() in doc_text.lower() and \
           bool(dev["source_url"])
```
  Reject if invalid (never "fix" it with fabricated text). `verified` only with an official source or 2+ independent sources; else `single_source`.
- [x] Prompt injects only publicly verified profile priorities and named competitors; founder-stated answers stay local per the data-sharing decision. Generic advice is rejected.
- [x] **Customer signals:** group repeated public customer problems, count frequency, and keep up to 3 verbatim quotes per theme; semantic clustering is optional.
- [x] **Ranking** (`ranker.py`):

```
final = 0.25*relevance + 0.25*impact + 0.15*urgency
      + 0.15*credibility + 0.10*recency + 0.10*novelty
recency = exp(-days_old / 14)
novelty = 1 if the signal was not previously reported; otherwise 0
```
  Store components + `score_explanation`. Without embeddings, calculate novelty from previously reported normalized URLs/content hashes and retain a short explanation. Display reliability, evidence strength and strategic relevance separately. No "AI confidence = truth".
- [x] **Internal intel:** PyMuPDF (PDF), pandas/openpyxl (CSV/XLSX), and plain-text uploads → chunked local extraction → objections, lost-deal reasons, product requests, patterns, and risks with frequency + quotes. Validate extension/content/size; raw upload contents are neither persisted nor sent to Groq. Synthetic uploads are explicitly labelled and kept separate from external news.
- [x] UI: Intelligence Feed with filters (category, competitor, date, relevance, impact, verification), expandable evidence/score explanation, internal upload widget, customer themes, and an unresolved-document review queue.

**Checkpoint (implementation complete; live evidence limited):** startup migration applied to the configured database. The nine persisted MeetUniversity crawl documents were triaged (4 relevant, 5 uncertain). The configured Groq account then hit rate limits during deep analysis; the two model outputs that described "no relevant development" were rejected and moved to review, and remaining uncertain documents were retained. No fabricated or non-event developments remain in the feed. Backend suite: 42 passed; frontend build and lint passed. Re-run analysis after Groq quota recovers to demonstrate a ranked MeetUniversity development with a live source link and verbatim snippet.

### H17.5-20: Brief, scheduler, audit, settings
- [x] `brief.py`: deterministic evidence-grounded brief assembly with Executive Summary (top 5), Customer/Competitor/Market/Internal sections, Opportunities, Risks, Recommended Actions, What to Watch, Data Limitations, and Source Appendix. It discloses when fewer than three opportunities are evidence-supported instead of inventing them.
  - Separate **Fact (with link)** from **AI interpretation** in every item
  - Empty category → "No significant developments this period (checked N sources)". Never pad
  - "Data limitations" note when sources failed or history is thin (first run has no baseline)
  - [x] Save Markdown + inline-CSS HTML (email-ready); save `brief_actions`
- [x] `jobs.py`: `weekly_job` (crawl → dedup → classify → analyse → rank → brief) and `monthly_job` (audit), both wrapped in try/except → `failures`
- [x] `audit.py`: dead URLs/consecutive failures, duplicate canonical URLs, low-relevance sources, discovery candidates, and add/remove recommendations → `audit_reports`. Per-source checks remain persisted.
- [x] APScheduler at startup (`CronTrigger` from `settings`, timezone-aware), weekly/monthly job types, manual jobs, and single-instance settings via `max_instances=1`/`coalesce=True`.

```python
scheduler.add_job(weekly_job, CronTrigger(day_of_week=s.brief_day, hour=h, minute=m, timezone=s.timezone), args=[cid], id=f"weekly-{cid}", replace_existing=True)
scheduler.add_job(monthly_job, CronTrigger(day=1, hour=3, timezone=s.timezone), args=[cid], id=f"monthly-{cid}", replace_existing=True)
```
- [x] UI: Brief page (rendered HTML, history, action tracker, export `.md`/`.html`, "Generate now"), Settings (schedule, timezone, frequencies, audit toggle), reassessment controls, audit reports, and **Failed runs panel**
- [ ] Test the scheduler by setting it to 2 minutes from now (record this for the demo)

**Checkpoint (partially complete):** a persisted MeetUniversity brief and audit report exist. The two-minute scheduler endpoint schedules APScheduler work, but the ASGI smoke process stopped before its deadline and produced no executed weekly crawl, so automatic firing is not demonstrated. The live brief is correctly empty because ranked developments are zero; it discloses the limitation rather than fabricating opportunities.

### H20-22: Stress test + deployment
- [x] **Two more companies from different industries**: Slack (B2B collaboration SaaS) and Wise (fintech) were dynamically created and discovered. Slack produced 15 sources, 7 competitors, 21 crawled documents, and a brief. Wise produced 8 sources, 4 competitors, 21 crawled documents, and a brief. Provider 413/rate errors prevented profile/deep-analysis evidence and are disclosed in crawl/failure records.
- [x] **Previously unseen company test**: Slack was newly created from name/website alone, with no manually configured competitors, source categories, or intelligence categories. Discovery returned a dynamic stack and justified sources/competitors with model-generated reasons.
- [x] **Context-change test**: Slack reassessment ran through `POST /companies/{id}/reassess`, returned before/after profile/source/competitor lists, added two competitors and five source candidates, persisted a reassessment audit report, and returned provider/robots warnings. The reassessment implementation also now marks stale, low-relevance sources inactive where profile context exists.
- [ ] Deploy the API and frontend to Render from `render.yaml`; set Neon/Groq secrets in Render, verify `/health`, database connectivity, CORS, and frontend API access. Demonstrate scheduled jobs while the service is awake and document free-instance sleep limitations.
  - Blocked locally: Docker Desktop Linux engine is not running, no Render credentials/Git remote are available in this environment, and no live deployment can be truthfully claimed.
- [x] Count check (SQL): MeetUniversity has 29 sources and 5 persisted competitors; Slack and Wise add 15/7 and 8/4 sources/competitors. Totals are 74 sources, 26 competitors, 51 documents, and 3 briefs. Ranked developments are 0, so the ≥30-real-record and 10-development checkpoints are provider-limit blocked rather than fabricated.
- [ ] Spot-check 10 random developments: open link, confirm snippet exists.
  - Blocked because the live database currently has 0 ranked developments; no working link/snippet pair exists to validate.
- [x] `grep -ri "meetuniversity" backend/` must return nothing (no hard-coding)
  - Measured result: no matches in backend Python files.

### H22-24: Docs, video, submission
- [ ] README: Neon-based local setup (env vars and run commands) tested on a fresh clone
- [ ] `docs/technical_doc.md` (≤5 pages): architecture, discovery, crawling + compliance, dedup, analysis + guardrails, ranking formula, scheduling, reliability, limitations
- [ ] `docs/cost_statement.md`: every tool, free tier used, current limits encountered (LLM/search throttling, source access restrictions, hosting/database limits). State: no paid services
- [ ] `docs/test_evidence/`: screenshots of counts, scheduler run, failed-run panel, different questions per company
- [ ] **Demo video (5-10 min):** setup → research/profile → interview (one skip, one follow-up) → signal stack with reasons → source manager → crawl → feed + ranking explanation → brief + actions + export → scheduler + audit + failure panel → second company → context-change → honest limitations
- [ ] Submit: repo link, live URL, video, 3 sample briefs, docs. Confirm links are accessible. Submitted version = demoed version.

---

## 5. API endpoints (minimum)

```
POST /companies                       GET /companies/{id}/profile      PUT /companies/{id}/profile/{field}
GET  /interview/next                  POST /interview/answer
POST /companies/{id}/discover         GET /companies/{id}/competitors
GET  /sources   POST /sources   PATCH /sources/{id} (approve/reject)   DELETE /sources/{id}
POST /companies/{id}/crawl            GET /companies/{id}/crawl_runs
GET  /feed?category=&competitor=&from=&to=&min_relevance=&impact=&verified=
POST /uploads                         GET /internal/findings
POST /briefs/generate                 GET /briefs   GET /briefs/{id}   PATCH /actions/{id}
POST /companies/{id}/reassess         GET /audit_reports
POST /jobs/weekly   POST /jobs/monthly (token-protected)   GET /failures
GET/PUT /settings/{company_id}
```

---

## 6. Frontend: minimum pages (keep ugly but functional)

1. Setup 2. Profile (editable) 3. Interview 4. Signal Stack (4 tabs) 5. Source Manager 6. Feed (filters) 7. Brief (+actions, export) 8. Settings (+failed runs)

Tailwind only; tables, cards, badges, buttons. Long tasks return a job id and the UI polls `/status`. In-process `BackgroundTasks` can be lost on restart; use a persisted job record for the demo or a durable worker if time permits.

---

## 7. Render deployment

- Build and run the FastAPI backend with the root `Dockerfile` via the `render.yaml` Blueprint; deploy the Vite frontend as a Render static site.
- Docker is only used for backend deployment. Use Neon locally and in production; do not run Postgres in Docker.
- Set `DATABASE_URL`, `GROQ_API_KEY`, and `GROQ_MODEL` as Render environment secrets; never commit credentials.
- Keep Neon PostgreSQL as the durable source of truth; enable `pgvector` on the Neon database.
- Verify current Render and Neon free-tier terms, resource limits, and persistence before deployment.
- Render free web instances may sleep, preventing in-process APScheduler jobs from running while asleep. Demonstrate scheduled jobs while awake or use a separate scheduler and document the limitation.

---

## 8. Quality guardrails (auto-fail protection)

| Fail condition | Protection |
|---|---|
| Fabricated developments | Snippet substring validation; every record has URL; empty categories say so |
| Hard-coded competitors | Competitors only from discovery; grep check |
| Same interview for all | Generated from profile + history; evidence saved |
| No actual crawling | `crawl_runs` + documents table with real dates |
| Generic recommendations | Inject founder priorities/competitors; banned phrases; manual review of samples |
| Only summarising | Required `why_it_matters` + `suggested_action` per development |
| No working scheduler | APScheduler + recorded scheduled run |
| UI mockup | Every page backed by an endpoint |

---

## 9. Parallelisation tricks (save 2-3 hours)

- Start the MeetUniversity crawl at ~H12 and build analysis while data accumulates.
- Run research for companies #2 and #3 while building the Brief page.
- Write docs incrementally (paste architecture notes as you go).
- Cache all LLM calls so reruns are free and fast.

---

## 10. Cut list (cut in this order if behind)

1. External cron + deployment polish (keep local run documented)
2. Email sending (keep HTML export)
3. Customer-complaint clustering (keep a simple frequency count)
4. Semantic dedup (keep normalized URL + hash)
5. Reddit (use news/forums via RSS instead, document it)
6. Fancy UI polish

**Never cut:** real crawling, evidence links, dynamic discovery, adaptive interview, implication-based brief, scheduler, honest "no data" handling.

---

## 11. Final checklist

- [ ] 20+ approved sources (MeetUniversity), each with a reason
- [ ] 5-10 competitors per company, discovered dynamically
- [ ] 30+ real records, each with link + source-checked evidence snippet
- [ ] 3 distinct briefs; target ≥3 evidence-backed opportunities each, and never fabricate to meet the count
- [ ] One unseen-company smoke test succeeds without manual competitor/source setup
- [ ] Context-change report ("what changed and why")
- [ ] Scheduler ran automatically; monthly audit report generated
- [ ] Failures visible in dashboard
- [ ] Source add/remove works
- [ ] Synthetic internal data labelled as synthetic
- [ ] Repo, live URL (or local guide), video, docs, cost statement, test evidence
