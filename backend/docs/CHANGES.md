# Release 1.1.0

Adds the conversation layer: ask a question about your confirmed data in plain words.

## Added
- **Ask a question** (consult/converse.py, converse_service.py, static/chat.js;
  POST/GET /api/analysis/projects/{project}/chat, POST .../chat/clear). A fixed set of rules reads
  the question; no model computes or words a number. Each answer is either a fresh exact
  calculation that is re-checked through a second route (DuckDB), or a word-for-word quote of a
  finding already verified in the briefing or patterns. Any mismatch returns status `blocked`
  and no findings.
- Supported questions: why did a period change (by month, versus the previous period or the same
  month a year ago, with the biggest movers by up to three columns and a volume-versus-price split),
  which value is highest or lowest (optionally in a named month), summary, trend, unusual periods,
  customers, customer groups, seasonality. Relationship questions point to the statistics panel.
- Follow-ups ("and by product?") reuse the earlier periods. Unclear questions get option buttons
  instead of a guess; every answer lists what it assumed. Partly covered or missing months are refused.
- If a quoted result has not been run yet, the reply offers a button to run it; nothing runs silently.
- The "does not show why customers or the market behaved this way" limit is stated in every change answer.
- Conversation history is kept per project (last 60 messages, questions capped at 500 characters)
  and can be cleared. Each question is written to the audit log.

## Not included
- Free-form questions outside these rules are not answered; the reply lists what can be asked.
- No AI model is called by this layer.

# Release 1.0.0

The engine now covers the full analyst workflow: messy file in, guided cleaning, verified analysis,
statistics, experiments, patterns over time and customers, charts, and a read-only database source.
Every new number is still computed twice by different routes; a mismatch blocks the result.

## Added
- **Guided cleaning** (autoclean.py, static/clean.js; GET/POST /api/datasets/{id}/autoclean[/steps]).
  Reads a messy table and proposes steps: money text to numbers, dates in mixed layouts, stray
  spaces, near-duplicate spellings (never pre-selected), duplicate rows, total rows, missing values,
  header names. Nothing is applied by the plan; the steps go through the normal preview and the
  explicit "apply" decision. New cleaning op `to_number` (currency symbols, Indian grouping,
  brackets/trailing minus as negatives; refuses a value it cannot read) and more date layouts.
- **A/B test and funnel screens** (static/experiment.js) and a funnel report page
  (GET .../funnel/report.html).
- **Charts** (consult/charts.py): trend with a dashed estimate and its 95% range, change by period,
  funnel, A/B effects, in the HTML and PDF reports. Drawn only from verified numbers; labels escaped.
- **Patterns** (consult/patterns.py, patterns_service.py, static/patterns.js;
  POST/GET .../briefing/patterns): yearly pattern (month index against a centred 12-month average,
  needs 24 complete months) and the same month last year; weekday pattern; cohort table (customers
  still ordering 1-5 months after their first order); customer groups (Champions, Loyal, New, At risk,
  One-time/lapsed) with fixed rules. Re-checked in SQL. Customers are counted, never named. Describes
  the past; it is not a forecast.
- **Database source** (dbsource.py; GET /api/db/connections, GET /api/db/{name}/tables,
  POST /api/db/import). PostgreSQL only. The server owner defines ANALYST_DB_<NAME>=postgresql://...
  (use sslmode=require, and a role that can only SELECT). Users pick a connection by name and a table
  from a list; no passwords or free SQL pass through the API. Read-only session, statement timeout
  (ANALYST_DB_TIMEOUT_SECONDS, default 30), row cap (ANALYST_DB_MAX_ROWS, default 200,000, reported
  when reached), size limit as for uploads. Remembered tables can be refreshed and watched like links.
  Install with `pip install 'analyst-engine[database]'`. MySQL and other databases are not built.
- **Chained links** (A -> B -> C): a link may go through an earlier linked table with `via`. Up to 4
  links; each hop must be many-to-one; verified with chained SQL LEFT JOINs.
- **Regression interactions**: `interactions: [[colA, colB]]` (up to 3 pairs of number columns) in
  the drivers mode, linear and logistic, using a centred product term; the product is re-checked in SQL.

## Not covered / honest limits
- Live AI calls, Docker, real Google Sheets, real users' files and an external grader have not been
  run against these modules (see docs/LAUNCH.md for the live check).
- Time-series models beyond the trend and yearly pattern, MySQL/other databases, and live
  dashboards are not built.

# Release 0.9.0

Statistics and regression, added in the engine's usual way: exact or independently re-checked
numbers, plain wording, and a refusal when a result cannot be trusted. Nothing here says one thing
causes another; the wording is "goes with / moves together with".

## Added (consult/relationships.py, relationships_service.py)
Endpoints: GET .../stats/setup, POST .../stats/run {actor, confirmed, approve_versions, mode, config},
GET .../stats/{mode}, GET .../stats/{mode}/report.html. Modes:
- **correlations**: Pearson correlation for every pair of 2-12 number columns, with a 95% range and
  p-value. "Statistically clear" is judged after allowing for the number of pairs (Bonferroni). Flags
  a link that a few extreme rows drive (re-computed without the extreme 1%). Skips pairs with fewer
  than 30 rows.
- **drivers** ("what goes with this metric"): multi-variable linear regression for a number metric,
  logistic regression for a yes/no metric; up to 8 columns, number or category (a category column
  uses its most common value as the comparison group, at most 8 categories).
  Linear: coefficients with 95% ranges and p-values, the effect of one typical step, share explained,
  overall test, an overlap score (VIF, flagged at 10 or more), unusually influential rows (Cook's
  distance above 1), and a hold-back test (every fifth row is kept out of the fit; a big drop in fit
  is flagged as possible overfitting).
  Logistic: odds multipliers with 95% ranges, a fit score, and on held-back rows the chance of
  ranking an outcome row above a non-outcome row (0.5 is a coin flip) and accuracy against always
  guessing the common answer.
- **compare**: a number column by groups (Welch t-test for two groups, one-way ANOVA for three or
  more, with the share of spread the groups explain), or two category columns (chi-square test of
  independence, strength 0 to 1, the biggest gap, and a warning when many cells are small).
- **outliers**: unusual values by the 1.5 x middle-half rule, with counts and extremes.
- **Refusals** (with a plain reason): fewer than 90% readable values in a column, fewer than 80% of
  rows with every chosen value, too few rows for the number of columns (10 per column), columns that
  repeat each other exactly, a column with one value, too many categories, more than 300,000 rows,
  and a yes/no outcome that a column predicts almost perfectly (usually the outcome in disguise).
- **Verification**: each result is re-checked in SQL by a route that does not reuse the solver
  (regression: the fitted line must satisfy the normal equations and match SQL's own sums, plus
  regr_slope/intercept/r2 for one column; logistic: the score equations must hold at the fitted
  numbers and the fit value must match; correlation: SQL corr() and counts; comparisons: SQL group
  counts, averages and spreads, and the test statistic rebuilt from them; outliers: SQL quartiles and
  counts). A mismatch blocks the result.
- Screen: "Relationships and statistics" panel (static/stats.js).

## Changed
- The trend forecast range is now a proper 95% prediction range (t value, residual spread and
  distance from the middle of the data) instead of two spreads, and is re-checked in SQL. The
  sentence now says "with a 95% range of X to Y".
- consult/stats.py gained the t and F distributions and a t quantile (no new dependency; tested
  against scipy to better than one part in a billion).

## Not built
- Screens for the A/B readout and funnel (API only). Time-series models beyond the straight-line
  trend. Interaction terms and non-straight-line fits in regression. Causal analysis of any kind.
- Regression assumes a roughly straight-line link and independent rows; the result says what it
  found in this data, not what would happen if something were changed.

## Verification
551 tests pass (12 skipped: external grading bank). Correlation, regression, logistic regression,
t-test, ANOVA, chi-square, Cramer's V and the forecast range are cross-checked against scipy or an
independent optimiser in the tests. Browser check of the new panel passed. Not tested here: live AI
calls, Docker, real Google Sheets, real users' files.

# Release 0.8.0

The rest of the planned engine: A/B test readout, funnels, event dates, scheduled refresh with
alerts, and second-person sign-off. All new numbers are exact where counts are involved, and are
re-checked by an independent route (SQL, or the p-value computed two ways); a mismatch blocks the
result. No new dependencies.

## Added: A/B test readout (consult/experiment.py, experiment_service.py, stats.py)
- Pick the group column, the control group, a main metric (yes/no or a number) and up to four
  guardrail metrics. Optional: a user column, a date column, a segment column, a planned split.
- Checks first: is the split what was planned (sample ratio mismatch, flagged at p < 0.001), do any
  users appear in more than one group (they are left out and counted), are there enough users
  (100 per group, 30 for a numeric metric). Any of these makes the verdict "No reliable result".
- Then: difference with a 95% range and a p-value (two-proportion test; Welch test for numbers),
  Bonferroni correction when several treatments share one control, how small a difference this test
  could detect, whether the effect faded between the first and second half, and group differences
  (always labelled exploratory, not tested).
- A guardrail that is clearly worse is stated next to any "looks better" verdict.
- Endpoints: GET .../experiment/setup, POST .../experiment/run (explicit confirm; table versions
  must be approved or `approve_versions` ticked), GET .../experiment, GET .../experiment/report.html.

## Added: funnels and event dates (consult/investigate.py)
- Funnel: ordered yes/no step columns, one row per person (or a user column to combine rows).
  A person counts at a step only if they passed every earlier step. Biggest drop-off is named.
  Endpoints: POST .../funnel/run, GET .../funnel.
- Event dates: you list dates and labels (launches, price changes, holidays). GET
  .../investigation shows the ones that fall in the periods of the latest change, for context only,
  with the sentence "the data does not show whether any of them caused the change".
  Endpoints: PUT/GET .../events.

## Added: scheduled refresh "watches" and alerts (watch.py)
- PUT /api/watches {dataset, every_hours, alert_pct, actor} for a dataset imported with
  "Remember this link". `python -m analyst_engine.cli --data-dir DIR run-watches` (run it from cron,
  e.g. hourly) or POST /api/watches/run-due refreshes what is due (at most 5 per run).
- An alert is stored when the download fails, the columns changed, or the row count moved by more
  than alert_pct. Nothing is swapped into a project automatically. No email or webhook is sent:
  the app shows alerts (GET /api/alerts, POST /api/alerts/{id}/acknowledge).

## Added: second-person sign-off (consult/review.py)
- One person asks for a VERIFIED briefing to be checked; a different person approves or sends it
  back (a reason is required). Running the briefing again makes an earlier sign-off "stale".
- The engine can only compare the names it is given. Behind another app's sign-in (BOBI + Clerk),
  that app must send the real signed-in person as `actor`.

## Added: screen panel "Sign-off, refresh and alerts" (static/tools.js)
Sign-off buttons, "Download the link again" and "Swap into this project" (with a confirm box),
and the open alerts list. The A/B readout and funnel have no screen yet: they are API only.

## Not built
- **Database connections (Postgres/MySQL).** A read-only connector needs stored database
  passwords and a way to reach private networks. Neither could be tested safely here, so it was
  left out rather than shipped untested. CSV/Excel upload and web-link import remain the sources.
- Email or webhook alerts, and screens for the A/B readout and funnel.

## Verification
537 tests pass (12 skipped: external grading bank). p-value functions are cross-checked against
scipy in the tests (scipy is not an engine dependency). Browser check of the new panel passed.
Not tested here: live AI calls (use scripts/live_check.py with your key), Docker, real Google
Sheets, real users' files.

# Release 0.7.1

Adds `scripts/live_check.py`: a one-command check of the AI-backed features with your real key
(briefing, AI summary, free-form question) on made-up data. `--selftest` runs it with a scripted
provider and needs no key. No engine code changed. Note: a free-form answer stays "preliminary"
until the automated data checks have been run on the tables it uses; the script runs them first.

# Release 0.7.0

Deeper analysis, data from web links, and an optional AI-written summary.

## Free-form questions (already in the engine, now documented together)
"Ask the approved data" (question, plan you approve, sandboxed SQL, independent verification) and
quick start definitions already existed. Nothing new was needed; they work with linked tables.

## Added: deeper analysis in the briefing (analyst_engine/consult/deeper.py)
- **Trend and rough forecast**: exact straight-line fit through complete periods (4 or more). A
  forecast is only given when the line fits well; otherwise the briefing says there is no steady
  direction. Always labelled an estimate, never a verified fact.
- **Is the latest change unusual?** Compares the latest change with every earlier one (5 or more
  periods). Exact comparison, no statistics jargon.
- **Customers** (optional customer column): how many bought more than once, how many first-order
  customers came back the next period, and how much the biggest customers account for. Customers
  are counted, never named, in the screen, the JSON or the reports.
- Every figure is re-computed by an independent SQL route; a mismatch blocks the briefing.

## Added: data from web links (analyst_engine/remote.py, sources.py)
- `POST /api/import-url`: https only, public addresses only (host resolved once and the connection
  pinned to the checked address), redirects re-checked, no cookies or credentials sent, size and
  time capped. Google Sheets share links are converted to a CSV export. Pages that are not data
  files are refused with a plain reason.
- `POST /api/datasets/{id}/refresh` re-downloads a remembered link as a NEW dataset and reports
  added/removed columns and row counts. `POST /api/analysis/projects/{p}/tables/{alias}/replace`
  swaps it into a project only with explicit confirmation and identical columns.
- Screen: "import from a web link" under the upload form. Refresh and swap are API-only for now.

## Added: AI-written summary (analyst_engine/consult/narrative.py)
- `POST .../briefing/narrative` (VERIFIED briefings only). The model sees finding sentences and
  figures only (no rows, no customer names). A paragraph is kept only if every number is in the facts
  of the findings it cites and it has no advice, cause or prediction wording. The wording itself is
  not verified, and the report says so.

## Not done / not tested here
- Live AI calls (needs a real key), real Google Sheets (this workspace cannot reach them),
  database connections (Postgres, MySQL, warehouses), scheduled refresh, Docker build.
- The AI-wording check is a screen for numbers and banned words, not a proof the wording is right.

# Release 0.6.0

Adds **links between tables** to the business briefing. Nothing else changes.

## Added
- A briefing can now group by columns of a second table, for example orders by customer segment.
  The engine suggests the link (matching key names, how many rows match) and the person confirms it.
- It is a lookup, not a merge: each row of the main table finds at most one row of the other table.
  Main-table rows are never added, dropped or repeated, so totals cannot be multiplied.
- A key that is not unique in the other table is refused, with the reason. It is never suggested.
- Rows with no match are counted, shown as "(no match)", and only allowed when the person
  explicitly accepts them.
- Every lookup is redone as an independent database LEFT JOIN. If any attached value differs, the
  briefing is BLOCKED. Changing a linked table after confirming forces a new confirmation.
- Screen: linked columns appear under "Other tables" in the briefing setup. Docs: docs/BRIEFING.md.

## Limits
- At most 2 links and 3 linked columns each; many-to-one lookups only (no many-to-many).
- Amount and date columns must be in the main table. Keys match exactly (spaces trimmed, case kept).
- Free-form questions, forecasts, cohorts and live data connections are not in this release.

# Release 0.5.0

Production-readiness release. Adds the **business briefing** (consultant layer v1) and the
operating tools a live service needs. Existing findings, cleaning and stored data are unchanged.

## Added: business briefing (`analyst_engine/consult/`, docs/BRIEFING.md)

- Setup in two steps with confirmation: the engine suggests the date, amount and breakdown
  columns; the person confirms them (and the date format, never guessed), then runs the briefing.
- What changed between the latest complete period and the one before, which segments moved it,
  and a price / volume split that adds up exactly. Numbers are exact (Decimal), then re-computed
  by an independent DuckDB SQL route; a mismatch blocks the briefing.
- Wording is fixed templates, not an AI model. A claim checker drops any sentence containing a
  number that is not in its facts. Options are labelled "Option to consider (not a verified fact)".
- Self-contained HTML and PDF report. Rows that cannot be read are counted and left out, not guessed.
- Limits: one table per briefing, no joins, no AI-written narrative.

## Added: operations (`analyst_engine/ops.py`, docs/LAUNCH.md)

- `GET /healthz` (alive) and `GET /readyz` (folder writable, disk space, database, queue); both
  work without signing in. Compose health check now uses `/healthz`.
- One server process per data folder, enforced with a lock; a second one refuses to start.
- `X-Request-ID` on every response, JSON access log (no bodies, cookies or query strings),
  generic JSON 500 that never shows internals.
- Extra security headers: Referrer-Policy, Permissions-Policy, HSTS when cookies are secure.
- `analyst-engine backup --out FILE` and `restore-backup FILE`: checksummed archive, safe-path
  checks, refuses to restore over a non-empty folder without `--force` and then keeps the old one.

## Tested
- 482 tests pass (12 skipped: external grading banks). Load test: 6 simultaneous accounts,
  20,000 rows each, full flow to a verified briefing, 0 errors, health probe max 0.85 s.

## Not tested here
Docker image build, live AI provider calls, real users and real files, more than one server.

# Release 0.4.1

Hardening release on top of 0.4.0. No change to findings or to stored data.

## Fixed

- **`ANALYST_MAX_CELLS` was ignored.** `Limits.from_env()` never read it, so the cell cap could not
  be set from the environment. It is now read, and when unset the default follows the machine's
  memory (docs/LIMITS.md).
- **An import froze the whole server.** The upload route ran the import inside the async handler.
  It now runs in a worker thread.
- **Provider errors.** A provider reply that was valid JSON but not an object (for example `[1,2,3]`)
  raised an unhandled error, and a provider that overspent its token allowance was reported as a
  generic "invalid response". Both are now clear, refused errors, for Gemini and OpenAI-compatible.
- **Empty files** (no content, or column names with no rows) are refused with a plain message
  instead of importing as an empty table.

## Added

- **Heavy-work gate** (`analyst_engine/gate.py`): limits simultaneous imports, checks and analysis
  runs, queues the rest, stops one person taking every slot, and answers 429 with `Retry-After` when
  full.
- **Better import questions.** The encoding and delimiter questions now offer a recommended answer
  and a short preview of each option; the screen pre-fills the recommendation. Nothing is chosen for
  the person.
- **Measured** memory at the cell cap (1.74 GB at 4 M cells) replaces the earlier estimate.
- Tests: gate and limits, 19-case messy-file set, real-HTTP provider tests (rate limits, timeouts,
  redirects, key leakage, malformed replies).

## Not done, on purpose

- **Encryption at rest inside the app.** The analysis sandbox writes temporary working copies, so
  encrypting only the main database would give a false sense of safety. Use disk or volume
  encryption: docs/ENCRYPTION.md.
- **Live AI-provider calls** were not made (no keys here). Provider code is tested against a real
  local HTTP server only.

# Release 0.4.0

Built on 0.3.0 (Modules 1-8b). Backward compatible: a data folder written by 0.3.0 opens and gives
identical findings.

## Added

- **Accounts and per-user data** (`--require-login`): [docs/ACCOUNTS.md](ACCOUNTS.md).
- **Quick start definitions**: [docs/QUICKSTART.md](QUICKSTART.md).
- **Formats**: JSONL/NDJSON, legacy XLS (values only) and Parquet. **Limits** are configurable
  with higher defaults and a new cell-count cap: [docs/LIMITS.md](LIMITS.md).
- **Second AI provider**: any OpenAI-compatible `/chat/completions` endpoint
  (`ANALYST_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL`), with the same
  token budget, bounded retries and no-echo errors as Gemini. Tested with a mock transport only.
- **CI** (`.github/workflows/ci.yml`): lint and tests on Python 3.11-3.13.

## Faster (same results)

At 50,000 rows x 12 columns: import 14.3 s to 1.0 s; all ten checks 85.4 s to 13.1 s. Causes:
row-by-row inserts, a linear lookup inside a loop, repeated sums, uncached date-format parsing
and slow log math in heuristics. Findings are byte-identical to 0.3.0 on all 11 development files
and a 6,000-row synthetic file with planted problems (45 findings, 0 differences).

## Changed

- Upload cap 25 MB to 100 MB; rows 100,000 to 500,000; columns 500 to 1,000; new 4 M-cell cap.
  Compose sets 2 M cells to fit its 2 GB memory limit.
- The reviewer-facing banner and sampling label follow the selected provider.
- Repository: generated PDF/PPTX/PNG validation outputs removed (the JSON/XML evidence stays).
- New dependency `xlrd` (BSD). `xlwt` is test-only.

## Tests

405 passed, 12 skipped (the skips need the private external grading set), lint clean. 47 new
tests cover the provider, formats, limits, accounts, API isolation and quick start. The new
login screen and quick-start panel were also driven in a real browser (sign-in, wrong password,
suggestions, confirm gating, confirm, sign-out) and a real server was checked with two accounts.

## Validation status of earlier grades

Earlier external grades (Module 4: 14/14 families; Module 7: 13/15 scenarios) were earned by the
0.3.0 source and are **not** re-earned by this release: the external bank is private and its
one-shot graders cannot be re-run. The historical freeze records (`docs/*source-freeze.json`,
`docs/source-sha256.json`, `docs/pilot-source-sha256.json`, `docs/*-core-preservation.json`)
are kept unchanged as the record of 0.3.0. `docs/release-0.4.0-source-sha256.json` records the
exact sources of this release, and lists which 0.3.0 files changed. Run the one-shot graders
against a fresh external bank if you need a new external grade.

## Still not done

- Not run: Docker build/run, a live Gemini or OpenAI call, PowerPoint/Google Slides/Gamma import.
- Not built: encryption at rest, password reset email, two-factor sign-in, writing the signed-in
  user into every audit event, true any-size streaming import, auto-generated KPIs and consultant
  narrative, competitor and Play Store review modules.
- Memory estimate at the 4 M-cell cap (about 1.8 GB) is extrapolated, not measured.
