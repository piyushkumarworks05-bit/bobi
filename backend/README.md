# Review First — data analysis engine

**New in 1.0.0: guided cleaning, A/B and funnel screens, charts, patterns (seasons, cohorts, customer groups), read-only PostgreSQL source, chained links, regression interactions. 0.9.0: correlation, regression (linear and logistic), group tests, unusual values, a proper forecast range. 0.8.0: A/B test readout, funnels, event dates, scheduled refresh, sign-off (see docs/CHANGES.md).**

**New in 0.5.0: [business briefing](docs/BRIEFING.md) and [launch checklist](docs/LAUNCH.md).**

**New in 0.4.0 (hardened in 0.4.1): [accounts and per-user data](docs/ACCOUNTS.md), [quick start definitions](docs/QUICKSTART.md),
[more file formats and configurable limits](docs/LIMITS.md), a second AI provider, and large speed-ups.
See [CHANGES](docs/CHANGES.md).** [Guided local pilot and launch instructions](PILOT.md).

**Implemented: modules 1–8 with tests, a local review/analysis UI, FastAPI API and CLI.**
Module 4 remains deterministic detection and review. Module 5 adds Gemini/Fake provider planning,
explicit metrics, reviewed joins, constrained SQL/Python workers, independent verification, row
lineage and auditable explanations. Module 6 adds verified period comparisons, time series,
rankings, derived metrics, distributions and descriptive relationships. Module 7 investigates a
confirmed change with LMDI orders and average order value, product price, volume and mix,
segment deltas, daily Welch checks, source-quality review and tested hypotheses. Module 8
presents saved investigations in a dashboard, with offline PDF and PowerPoint downloads and
a deck for optional import into Gamma. Each format carries the same figures, verification
status and audit references. Module 8b adds synchronized charts, accessible slide
layouts and notes, offline font handling and file-level verification. See the
[Module 8 guide](docs/MODULE8.md), [Module 8b validation report](docs/module8b-validation.md),
and [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES).

**[Module 5 setup, API, privacy, sandbox and limits](docs/MODULE5.md)** ·
**[Module 5 validation report](docs/module5-validation.md)**

**[Module 6 guide](docs/MODULE6.md)** · **[Module 6 validation report](docs/module6-validation.md)**

**[Module 7 guide](docs/MODULE7.md)** · **[Module 7 validation report](docs/module7-validation.md)**

**[Module 8 guide](docs/MODULE8.md)** · **[Module 8 validation report](docs/module8-validation.md)**

Offline tests need no API key or network. Live questions require `GEMINI_API_KEY`; only the
disclosed schema/profile/sample and approved explanation inputs are sent. Analysis workers
require Linux with libseccomp (Windows: use WSL2).

## Run it

Requires Python 3.11+; tested on Python 3.12.14.

```bash
python -m venv .venv
```

Activate the environment:

```bash
# macOS / Linux
source .venv/bin/activate
```

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install, test, and launch:

```bash
python -m pip install -e ".[test]"
python -m pytest -q
analyst-engine serve
```

Open **http://127.0.0.1:8000**. The API schema is at `/openapi.json`.
To run without shell activation, use `.venv/bin/python -m analyst_engine.cli serve`
on macOS/Linux, or `.venv\Scripts\python.exe -m analyst_engine.cli serve` on Windows.

The engine stores originals, DuckDB tables, pending proposals and audit history in `./data`.
Use `analyst-engine --data-dir /your/private/path serve` to choose another directory.
Back up the **whole directory** with the server stopped. Do not put it in a public web directory.

## Review flow

1. Upload CSV, TSV, JSON, JSONL/NDJSON, XLSX, XLSM, XLS or Parquet. For CSV/Excel, explicitly select whether the first
   selected record is a header. Leave it undecided to see a structural clarification and preview.
   Alternate encodings, delimiters, preamble rows and JSON record paths are configurable.
2. Inspect each column, raw records, observed flags, interpretations and provisional arithmetic.
   Null, empty string, whitespace-only and literal `NA`/`NULL` values remain distinguishable.
   In **Observed flags**, `leading_rows_skipped` reports how many records precede the selected
   first row. `header_looks_like_data` warns when several selected header cells resemble values
   below them. These are advisory clues: imports retain the selected parsing choices, and no
   rows are automatically recovered, changed or removed. Re-import the preserved original with
   corrected header settings if needed; existing datasets are not retroactively changed.
3. Propose a concrete transformation, name the reviewer, and record why it is correct.
   Select row IDs to constrain a correction. A blank row selection means **all rows**.
4. Review exact changes and before/after row counts, null/blank counts and numeric totals.
   Check the confirmation box and approve. Rejection or pending senior review leaves data unchanged.
5. Inspect the new preliminary profile, audit history and preserved earlier versions. Restore an
   earlier version with an explicit reason and confirmation if needed.

The UI supports one operation per proposal. API/CLI proposals support up to 50 ordered steps,
with before/after metrics around **each** step. Module 4 retains deterministic question wording;
the verified analysis section accepts questions against explicitly approved data and definitions.
“Ask my senior” records pending status; it does not send a message or assign a person.

## What each module does

| Module | Implemented behavior |
| --- | --- |
| 1. Ingestion | Strict CSV parsing; explicit header decision; BOM-based Unicode detection; encoding clarification; delimiter detection or override; selectable preamble; nested JSON objects; explicit JSON record pointers; all or selected workbook sheets; exact source-file preservation and SHA-256 |
| 2. Profiling | Every column: unconfirmed meaning, candidate type, nulls/blanks, duplicates, distinct counts and top 20 values with counts, min/max, format observations; ambiguous/mixed dates, case/whitespace category variants and duplicate rows; row references and preliminary exact-decimal summaries |
| 3. Cleaning | Preview → explicit approval → append-only version; exact affected cells/rows; per-step counts/totals and reasons; audit events; optimistic version checks; atomic transaction rollback; reject/pending states; durable proposals; restore without destroying history |

Column references use stable IDs such as `c0001`. Duplicate or blank header labels never overwrite
one another. Row IDs such as `r00000001` stay stable across cleaning versions. Source references
record the CSV physical line (last line for a multiline record), workbook row, or JSON record pointer.
The dataset identifies the original file and sheet; row IDs are unique **within that dataset**.

JSON arrays stay as exact JSON text in their parent row. They are **not expanded or joined**;
this prevents parent totals from being multiplied during ingestion. Object paths use JSON Pointer
escaping, so keys like `a/b`, nested `a → b`, and literal `a.b` remain distinct. Missing fields and
explicit JSON null both become null cells; the original bytes retain their distinction.

### Arithmetic policy

Stored cells are strings or genuine null, even when they look numeric. The original file retains
the exact source representation. Profiling supplies **candidate** types; it does not silently cast.
Strict numeric cells use Python `Decimal`, including values larger than JavaScript's safe integer range.
Numeric results are JSON strings so the browser cannot round them.

Profile totals are raw-cell arithmetic, **not revenue, inflow or another business metric**. They
may include numeric identifiers and mixed units. Reports show the numeric coverage, exclusions,
interpretation and unverified status. Nulls/blanks are excluded rather than filled with zero.
Comma grouping, currency symbols and locale-specific numbers are not interpreted automatically.
The exact arithmetic range is limited to 1,000 source characters and decimal exponents ±1,000.
Out-of-range values stay text. Cleaning refuses an out-of-range numeric result.

### Supported cleaning operations

| Operation | Exact arguments | Notes |
| --- | --- | --- |
| `trim` | `{}` | Remove surrounding whitespace only |
| `casefold` | `{}` | Explicit Unicode case normalization |
| `replace_values` | `{"mapping":{"Bombay":"Mumbai"}}` | Exact mapping; no fuzzy or semantic guessing |
| `set_value` | `{"value":"1497.0"}` | String or null; target the confirmed row IDs |
| `fill_missing` | `{"tokens":[null,""],"value":"0"}` | Tokens are explicit; `NA` stays text unless selected |
| `scale` | `{"factor":"0.01"}` | Exact numeric scale; units must be confirmed by the reviewer |
| `parse_date` | `{"formats":["%d/%m/%Y","%Y-%m-%d"]}` | Entire proposal fails if any selected non-null cell has zero or multiple distinct interpretations |
| `rename` | `{"name":"confirmed_name"}` | Stable column ID retained; metadata change logged |
| `drop_rows` | `{}` | Removes only selected rows; earlier versions retain them |
| `deduplicate` | `{"columns":["c0001","c0002"]}` | Keep the first selected occurrence, compare explicit columns |

Any step needs a nonblank `reason`. Each step's selected rows must exist in that step's input.
Numbers in transformations must be **strings**, never JSON floats. A null cell remains null for
trim/casefold/scale/date operations. A blank date/number must be explicitly resolved or excluded
from the selection; it is not silently coerced to null.

## Python API

```python
from pathlib import Path
from analyst_engine.ingestion import ImportOptions
from analyst_engine.review import ReviewEngine as Engine

engine = Engine("data")
try:
    result = engine.ingest(
        Path("tests/fixtures/review_demo.csv").read_bytes(),
        "review_demo.csv", ImportOptions(header=True),
    )
    dataset = result["datasets"][0]
    report = engine.report(dataset["dataset_id"])
    preview = engine.propose(dataset["dataset_id"], report["version_id"], [{
        "op": "trim", "column": "c0003", "args": {},
        "reason": "The source owner confirmed surrounding status whitespace is accidental",
    }])
    print(preview)  # Show this exact proposal to the reviewer before deciding.
    # Only after the reviewer approves:
    # engine.decide(preview["proposal_id"], "apply", "Reviewer name", confirmed=True)
finally:
    engine.close()
```

## CLI example

```bash
analyst-engine ingest tests/fixtures/review_demo.csv --header yes
analyst-engine list
analyst-engine profile DATASET_ID
analyst-engine preview DATASET_ID --base-version VERSION_ID --steps docs/example_steps.json
analyst-engine decide PROPOSAL_ID --decision pending_senior --actor "Junior analyst"
analyst-engine decide PROPOSAL_ID --decision apply --actor "Reviewer" --confirm
analyst-engine audit DATASET_ID
```

Replace the capitalized IDs with the actual IDs returned by preceding commands. Use separate
proposals if the senior rejects a change. Applying an already decided or stale proposal fails.

## API

Mutating requests require `X-Review-Intent: local-review`. The UI sets it automatically. Browser
cross-origin writes are blocked. API endpoints use the same approval/version checks as Python/CLI.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/import` | Multipart `file` plus JSON string `options` |
| `GET /api/datasets` | Dataset and current version list |
| `GET /api/datasets/{id}/profile?version=...` | Preliminary profile and lineage |
| `GET /api/datasets/{id}/rows?version=...&row_id=...` | Version-pinned row evidence; offset/limit pagination |
| `GET /api/datasets/{id}/original` | Hash-checked untouched original |
| `POST /api/datasets/{id}/proposals` | `{base_version, steps}` → exact preview |
| `GET /api/proposals/{id}` | Durable preview and decision state |
| `POST /api/proposals/{id}/decision` | `{decision, actor, confirmed}` |
| `POST /api/datasets/{id}/restore` | `{target_version, base_version, actor, reason, confirmed}` |
| `GET /api/datasets/{id}/audit.json` | Download audit events and exact cleaning log |

Read/profile results include a version, raw row IDs, source hash and internal SQL/function lineage.
Cleaning results include the executable declarative step, not LLM-generated SQL or Python.

## Module 4 — automated checks and reviewer answers

`analyst_engine/checks.py` contains ten separately tested, deterministic, read-only functions.
`analyst_engine/review.py` adds findings/answer metadata to the existing DuckDB store. The original
`ingestion.py`, `profiling.py`, `cleaning.py`, `store.py`, `numbers.py` and `errors.py` are unchanged.
API/CLI wiring uses `ReviewEngine`; the base `Engine` remains available for modules 1–3 consumers.

| Function | Evidence and interpretation |
| --- | --- |
| `check_outliers` | Median, MAD, outer IQR bounds and each value's median multiple; separate extreme single values, extreme groups, moderately high groups, tiny positives and unusual negatives |
| `check_unit_scale` | Positive-value log splits; candidate 10/100/1000 scale ratio, both cluster medians/counts/row IDs and a conditional scaling effect |
| `check_range_plausibility` | Quantity/price/percentage role hints or explicit roles; negative quantities, zero prices, invalid dates, far-future/past dates relative to a configurable date |
| `check_mixed_formats` | Slash/ISO date ambiguity; numeric-looking text; candidate decimal/grouping interpretations; mixed currency markers/codes; mixed numeric/string JSON source types |
| `check_duplicates` | Exact repeated rows, plus candidate key/time-window groups with different records; never treats failed/retried events as duplicate revenue automatically |
| `check_category_variants` | Case, whitespace, spelling similarity, initialisms and prefix abbreviations; exact proposed mappings with no automatic merge |
| `check_internal_patterns` | Repeated-digit phone suffixes, generic test/dummy prefixes, reserved example domains and concentrated identifiers |
| `check_missing_values` | Grouped null/blank rows, observed mode and its frequency; always asks zero, unknown or not applicable; never imputes the mode |
| `check_arithmetic_consistency` | Candidate quantity, unit price, discount and total columns. Reports disagreements with a formula that fits most comparable rows. Source-confirmed corrections use the existing preview and approval flow. |
| `check_reconciliation` | A reviewer-supplied exact figure, column, business interpretation and optional row-ID scope; independent candidate effects ranked by reduction in absolute discrepancy, explicitly hypotheses |

### Use the review page

Select a dataset to run checks. Set the reference date and question cap (default 15). Inspect
actual evidence, row IDs and conditional effects for each option. No answer is selected automatically.
Enter the reviewer name and choose an answer. “Ask my senior” keeps the finding and dependent
results pending. It records a referral state; it does not contact anyone.

An answer that needs cleaning creates the existing **preview → explicit approval → new version**
flow. Recording an answer itself never edits data. Source corrections require explicit row IDs and
source-confirmed values. If a proposal is rejected, the question stays open. Revising an answer
invalidates its earlier unapproved proposal. Stale findings cannot record answers on a newer version.

Answers record reviewer, UTC timestamp, note, parameters, proposal and reuse provenance. A stored
answer for an identical ordered source schema, role/date interpretation, column and pattern is
**shown as a reused suggestion requiring confirmation for the new file**. It never auto-applies an
answer or correction. Row-specific source values and reconciliation candidate indices are not reused.
Reused templates always use the new file's row IDs, never a previous file's selected rows.

All outputs remain preliminary. Open, held-back, senior-pending, unapproved and rejected-proposal
findings keep dependent results pending. No analysis/insights endpoint is enabled, even after answers.
The cap controls display, not detection: all findings persist and the count held back is visible.
Ranking uses conditional relative numeric-total effects or exposed numeric mass, with severity as a
tie-breaker; it never assumes that totals in different columns use the same currency/unit.

### Configuration and Python

```python
from analyst_engine.checks import CheckConfig
from analyst_engine.review import ReviewEngine

engine = ReviewEngine("data")
try:
    config = CheckConfig(
        # Defaults to today's server date if omitted. UI supplies the reviewer's local date.
        reference_date="2032-07-20",
        question_cap=15,
        roles={"c0002": "money"},
        future_days=30,
        past_days=3650,
        # Optional explicit near-event keys and timestamp. Omit to receive advisory label hints.
        near_keys=["c0003", "c0002"],
        near_time_column="c0004",
        near_window_seconds=1800,
        # Expected is supplied by the reviewer, NEVER from an answer key.
        known_figures=[{
            "column": "c0002", "expected": "2500.50",
            "interpretation": "Reviewer-defined raw amount total in one confirmed unit, all rows",
            # Optional: "row_ids": ["r00000001", "r00000002"]
        }],
    )
    # Replace DATASET_ID with an ingested dataset; column IDs must match its profile.
    result = engine.checks("DATASET_ID", config)
    print(result["findings"], result["held_back_count"], result["check_runs"])
finally:
    engine.close()
```

Other settings: `date_formats` by column ID; `outlier_multiple` as an exact decimal string
(default `"2.5"`); `category_similarity` (default 0.84); `max_category_values` (default 200).
Explicit roles include numeric, money, quantity, percent (0–100), ratio (0–1), price, identifier,
phone, email, date, category and ignore. Name-derived roles are only disclosed hypotheses.
Use explicit roles for unusual schemas. Timestamp comparisons normalize to UTC; date ambiguity
is not resolved by choosing whichever interpretation gives the desired result.

Reconciliation scope defaults to **all rows**, without a status/date/currency/business filter.
To compare a scoped metric, supply the precise row IDs and interpretation. Candidate corrections
are tested separately, not as an exhaustive search over combinations. Currency conversion requires
reviewer-supplied source mappings/rate/date; the check never invents an exchange rate.

### Findings API

All existing mutation protections and version checks remain in force.

| Endpoint | Contract |
| --- | --- |
| `GET /api/datasets/{id}/findings` | Optional `reference_date`, `question_cap`, `version`; lists persisted findings, answers, cap counts and all nine execution diagnostics |
| `POST /api/datasets/{id}/checks` | `{config: {...}, version?: "..."}` for role overrides, time windows, known figures and other settings |
| `GET /api/finding-runs/{run}` | Version-pinned run and complete answer history |
| `POST /api/datasets/{id}/findings/{finding}/answers` | `{run_id, option_id, actor, parameters?: {}, note?: "", reusable?: true}`; returns a concrete proposal if needed, never applies it |

Each finding has `id`, `check`, `severity`, `affected_columns`, existing r-IDs, actual numeric
`evidence`, question, 2–4 answer options, suggested default and effects per option. Source-dependent
corrections show an unknown effect rather than invent a number. Effects for known mappings/scales
are exact decimal strings. `classification: fact` refers to the observed pattern; proposed causes
remain hypotheses. Diagnostics include applicability, sample limits, unparsed timestamps, numeric
coverage and bounded category comparisons. The detector source hash versions the cached findings.

## Testing and the external grading bank

```bash
python -m pytest -q
python scripts/make_dev_bank.py
python -m scripts.evaluate_dev_bank
```

`tests/dev_bank/` contains the synthetic detector bank, including a planted arithmetic inconsistency, clean files
and a hostile-but-genuine event case. Module 6 cases live in `tests/dev_bank/module6/`. Annotations were planted before scoring. Metrics count
one **appropriate question pattern** per check/column, not one confirmed bad row. Detection of a
legitimate large order is positive when the engine asks neutrally and does not change it.

The grading bank is **outside this repository and is not included in the deliverable**.
Existing bank tests read `ANALYST_GRADING_BANK` and skip with a clear message when unset.
A path inside the repository is rejected. Only test/grading code may load grading annotations.

```bash
# macOS / Linux; change to the real external path
export ANALYST_GRADING_BANK=/private/path/to/grading-bank
python -m pytest -q
# One-shot Module 4 evaluation, AFTER freezing all detector code:
python -m scripts.grade_external_once --output docs/external-validation.json
```

```powershell
# Windows PowerShell
$env:ANALYST_GRADING_BANK = "C:\private\grading-bank"
```

The one-shot grader runs every detector before opening grading annotations, records source hashes,
and refuses a second evaluation for the checkout via an external temporary marker. Do not remove
that marker to tune against the bank. Earlier Module 4 results are in `docs/validation.md`, `docs/dev-validation.json` and
`docs/external-validation.json`. See `docs/module6-external-validation.json` for the Module 6 run status and
`docs/module6-validation.md` for current checks,
question counts, score definitions and limits. External inventory precision is N/A when the bank
lacks exhaustive positive/negative annotations; no precision number is fabricated.

## Boundaries and next work

- The default is a **local single-user foundation**. With `--require-login` it adds accounts and
  per-user data directories (docs/ACCOUNTS.md), but the reviewer name typed into forms is still
  an audit label, and there is no encryption at rest, retention policy, tamper-proof audit
  service, malware scanning, or production deployment.
  Use one process per data directory. DuckDB provides file locking; thread access is serialized.
- CSV/JSON/JSONL/Excel/Parquet parsing handles supported formats conservatively; legacy `.xls`
  gives stored values only (no formulas). CSV delimiter detection is heuristic and disclosed;
  use an override if the source is uncertain.
- XLSX/XLSM formulas are retained as formula text and flagged; they are never evaluated or
  replaced with possibly stale cached values. Macros do not execute. Merged cells are not filled
  down. Numeric cell display formats are disclosed rather than applied. Excel's stored numeric
  precision cannot be reconstructed if the workbook already rounded the source value.
- Default caps: 100 MB uploaded bytes, 400 MB expanded workbook, 500,000 records and
  4,000,000 cells per table, 1,000 columns and JSON nesting depth 40; all configurable
  (docs/LIMITS.md). Full snapshots and exact audit diffs prioritize traceability
  over storage efficiency; representative workload/resource testing is still needed before production.
- Module 4 detects and asks. It cannot confirm business semantics or guarantee that a scale cluster
  is a denomination error. The following detection limits are explicit in `docs/validation.md`.
- Module 4 question wording remains fixed and deterministic. Senior messaging and authenticated
  reviewer identities are later. Module 5 provides a separate reviewed analysis layer; its
  constraints, sandbox boundary, verification limits and test results are in `docs/MODULE5.md`.
- Module 7 ranks possible explanations for observed changes and makes causal limits explicit.
  Forecasting, automated recommendations, dashboards, exports and multi-tenant deployment are outside this release.
