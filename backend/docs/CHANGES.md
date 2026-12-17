# BOBI merge of 0.7.1

Engine 0.7.1 merged into the BOBI backend (previously 0.4.1). BOBI's own parts are kept: the
`/api/v1` product API, session-token checks, CORS, and permanent project deletion. Changes made
during the merge:

- The one-process lock used a Linux/macOS-only module, so the engine could not start on Windows.
  It now also works on Windows.
- Permanently deleting a dataset also deletes its remembered web link.
- Deleting a project failed on Windows because stored originals are read-only. Fixed.
- The briefing, linked tables, web-link import and AI summary are internal routes only. They are
  not part of `/api/v1` yet, so the BOBI app does not show them.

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
