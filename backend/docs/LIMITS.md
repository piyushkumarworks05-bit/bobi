# Import formats and limits

## Supported files

CSV, TSV, JSON, **JSONL / NDJSON**, XLSX, XLSM, **legacy XLS** and **Parquet**.

- **JSONL/NDJSON**: one JSON object per non-blank line. An invalid or non-object line fails the
  whole import with its line number; no line is skipped. Source row = physical line number.
- **XLS**: values only (formulas cannot be inspected; flagged `xls_values_only`). Dates become ISO
  text, whole numbers lose the trailing `.0`, other numbers keep Python's shortest exact repr.
  The file's magic bytes are checked, so a renamed CSV is refused.
- **Parquet**: read through DuckDB; every scalar becomes its exact text form (a `DECIMAL(10,2)`
  value `12.50` stays `12.50`), nulls stay null, nested values are text. The schema supplies the
  header, so no header question is asked.

## Limits (all configurable)

| Setting | Environment variable | Default |
| --- | --- | --- |
| Upload size | `ANALYST_MAX_BYTES` | 100,000,000 |
| Expanded workbook size | `ANALYST_MAX_EXPANDED_BYTES` | 400,000,000 |
| Rows per table | `ANALYST_MAX_ROWS` | 500,000 |
| Columns per table | `ANALYST_MAX_COLUMNS` | 1,000 |
| Cells per table (rows x columns) | `ANALYST_MAX_CELLS` | memory-aware, up to 4,000,000 (see below) |
| JSON nesting depth | `ANALYST_MAX_JSON_DEPTH` | 40 |

Underscores are allowed (`ANALYST_MAX_ROWS=2_000_000`). Invalid or non-positive values are refused
at import time. The previous defaults were 25 MB, 100,000 rows and 500 columns.

**These are server-protection caps, not "unlimited".** Parsing keeps every cell in memory, and
the checks run in Python. Raise them only on a host with the memory to match.

## Measured behaviour (synthetic CSV, 12 columns, one machine)

| Rows | Cells | Import + profile | Report | All ten checks | Peak memory |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 50,000 | 0.6 M | 1.0 s | 9.1 s | 13.1 s | 0.38 GB |
| 200,000 | 2.4 M | 4.1 s | 13.5 s | 59.4 s | 1.1 GB |
| 333,000 | 4.0 M | 7.0 s | 26.4 s | 105.5 s | 1.74 GB (measured) |

Run time grew about linearly, and the 4 M-cell memory figure is now **measured** (1.74 GB peak,
about 440 bytes per cell; 0.98 GB of it is reached during import). Wider or more text-heavy files
use more per cell. Test your own host before raising the caps.

### The cell cap follows the machine's memory

If `ANALYST_MAX_CELLS` is not set, the cap is `(available memory - 0.3 GB) / 800 bytes`, never
above 4,000,000 and never below 250,000. "Available memory" is the container limit when there is
one, otherwise the machine's memory. A 2 GB server therefore defaults to about 2.1 M cells and a
1 GB server to about 0.9 M. Set `ANALYST_MAX_CELLS` yourself to override this.

### Heavy work is queued

Imports, checks and analysis runs go through a gate so that a few clicks at once cannot exhaust
memory: `ANALYST_MAX_HEAVY` (jobs at the same time; default: one per 1.5 GB of memory, at most the
CPU count), `ANALYST_MAX_QUEUE` (waiting jobs; default 8), `ANALYST_MAX_PER_USER` (running plus
waiting per person; default 2) and `ANALYST_QUEUE_WAIT_SECONDS` (default 300). When the queue is
full the answer is HTTP 429 with `Retry-After` and `"busy": true`. Imports also no longer freeze
the server for other people while they run.

Before this release the same 50,000-row file took 14.3 s to import and 85.4 s to run the checks;
row-by-row inserts, a repeated linear scan in the finding builder, repeated sums, and uncached
date-format parsing were removed. Findings are unchanged: the development bank still finds
35/35 planted issues with no false findings and no data changes.

## Not solved by this release

True "any size" needs streaming or chunked loading and database-side checks. Files above these
caps need to be sampled or split before import.
