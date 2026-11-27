# Header-selection warning update — November 18, 2026

## Changes

Applied the supplied `ingestion.py` implementation without modification. CSV/TSV and Excel
imports now carry two advisory structural flags into the existing profile and Observed flags UI:

- `leading_rows_skipped`: number of records before the explicitly selected first row.
- `header_looks_like_data`: selected header values resemble values in their own columns.

The supplied `gitignore.txt` is installed as `.gitignore`, retaining existing exclusions and
adding secret/environment and external-grading exclusions. Ignore rules do not remove files
already tracked in a separate Git checkout.

There is no automatic header selection, recovery, data cleaning, or change to approval rules.
Saved datasets are not retroactively re-profiled. Re-import the untouched original with the
correct parsing choices to correct an earlier selection. Modules 2–5 are unchanged.

## Executed validation

| Check | Result |
| --- | --- |
| Supplied regression tests | 5/5 passed (100%) |
| Expanded header regression tests | 11/11 passed (100%) |
| Complete offline suite | 234 passed, 0 failed, 12 skipped |
| Executed-test pass rate | 100%; skipped tests are not counted as passes |
| Ruff on engine and header tests | Passed |
| Supplied ingestion and ignore file byte comparison | Exact match |

Commands:

```bash
.venv/bin/python -m pytest -q tests/test_ingestion_header.py
env -u ANALYST_GRADING_BANK .venv/bin/python -m pytest -q --junitxml=docs/header-test-results.xml
.venv/bin/python -m ruff check analyst_engine tests/test_ingestion_header.py
```

The added cases exercise real and incorrect headers, exact skipped-record counts, title rows,
explicit no-header mode, insufficient evidence, one-column false-alarm suppression, Excel,
and API/profile propagation. The API test confirms that original bytes, imported cell values,
stable r-IDs, and the ingestion version are preserved, with no extra cleaning/audit operation.
The 12 external-bank tests were deliberately skipped; no external grading data was opened.
Two dependency deprecation warnings were emitted (AnyIO/pytest and Starlette/httpx).
Machine-readable results are in `header-test-results.xml`.

## Limits and remaining validation

- Detection samples at most 200 rows beneath the selected header and requires at least three
  nonblank values in a checked column. Short files may not produce a warning.
- A column is suspicious when the header repeats below it, or its digit-containing shape
  matches at least half the sampled nonblank values. A dataset warning requires at least two
  suspicious cells and at least 40% of nonblank header cells.
- Numeric-looking legitimate labels and repeated label values can trigger false alarms.
  A warning is evidence to review, not proof of an incorrect header.
- Skips are selected CSV record counts (a quoted multiline field is one record) or workbook
  row counts, not necessarily CSV physical line counts. The warning does not reconstruct rows.
- These flags appear in the existing profile, not as new Module 4 answerable findings or
  additional approval gates. Imports still follow the reviewer's explicit header settings.
- API propagation was tested; browser rendering was not exercised in this update. No UI
  code was changed. Docker was not rebuilt here, and live Gemini was not tested.
- No dataset-specific values or answer keys were added to runtime detection logic. Supplied
  example data remains in tests; the algorithm uses only generic patterns and thresholds.

See `PILOT.md` for updating the existing Docker installation without replacing `.env` or
deleting its saved data volume.
