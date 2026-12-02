# Test Evidence Log

Evidence was collected against the deployed demo on 2026-12-02. The screenshots
listed below are saved alongside this log.

## Database snapshot after scheduler test

The Neon database query at 2026-12-02 09:50 UTC reported:

| Companies | Sources | Competitors | Documents | Ranked developments | Briefs | Failures |
|---:|---:|---:|---:|---:|---:|---:|
| 6 | 74 | 26 | 51 | 0 | 4 | 13 |

This is a database snapshot, not evidence that the crawler or analyzer succeeded
for every source. The zero ranked-development count means there are no
evidence-backed signals to score or spot-check. The earlier inventory had
three briefs; the fourth was created by the scheduled test described below.

Screenshot: `counts.png`.

![Live database count snapshot](counts.png)

## Scheduler

The test was scheduled through
`POST /companies/68e57666-53be-4dc0-b99c-8b96c22c7e9e/jobs/test-schedule?minutes=1`
for the empty `meet university` company. Its preflight had 0 sources,
0 documents, and 0 developments, avoiding external crawling and LLM work.
The API returned HTTP 200 and scheduled the job for 2026-12-02 09:44:13 UTC.
Neon contains crawl run
`9538e572-4ff2-44b1-b669-dbce36cdfa4a`, status `completed`, started at
09:44:13.915 UTC and finished at 09:44:13.975 UTC. It checked 0 sources,
created 0 documents, and had 0 errors. The weekly job also created the fourth
persisted brief. This verifies firing while the Render process was awake; it
does not verify execution during sleep or across restarts.

Screenshot: `scheduler.png`.

![Completed scheduled job evidence](scheduler.png)

## Failure panel

There are 13 persisted failures: six MeetUniversity
analysis errors caused by Groq rate limits, one Groq structured-output error,
two source-access failures (HTTP 403 and login/captcha), two Slack failures
(non-HTML page and Groq structured output), and two Wise failures (non-HTML
page and Groq structured output). The MeetUniversity panel displays its nine
company-specific errors.

Screenshot: `failures.png`. Failure details are operational data; screenshots
must not include credentials, full request headers, or unrelated company
answers.

![Persisted failure panel](failures.png)

## Company-specific interview questions

The captured MeetUniversity question asks which student demographics are the
largest customer segments and how their relative importance changed. The
captured Example SaaS question asks what workflow bottlenecks SME customers
report. These are distinct company-context prompts, not evidence that all ten
core questions or follow-ups have been completed.

Screenshots: `interview_meetuniversity.png` and `interview_example_saas.png`.

![MeetUniversity interview question](interview_meetuniversity.png)

![Example SaaS interview question](interview_example_saas.png)

## Evidence limitations

The three submitted sample briefs are genuine persisted briefs from before the
scheduler test; all state that no ranked developments are available. They are
data-limited samples, not evidence-rich executive intelligence. No ranked
signal or successful development-link/snippet spot-check is claimed. The
fourth post-test brief is not included as a sample.

The deployed Settings page also logged a browser warning because the API value
`08:00:00Z` is not a valid HTML time-input value. The page showed a
“Settings is not implemented yet” notice despite rendering the settings and
failure controls.
