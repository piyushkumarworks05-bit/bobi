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
