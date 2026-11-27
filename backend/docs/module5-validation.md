# Module 5 validation report

Implementation: local verified analysis beside the existing preparation engine. No insights,
root-cause engine, authentication, public deployment or export layer was added.

## Results

| Measure | Observed result |
|---|---:|
| Full offline suite | 220 passed, 0 failed, 0 errors, 12 external-bank skips |
| Existing Modules 1–4 tests retained | 121 passing |
| New Module 5 tests | 99 passing, 1 external-bank skip |
| Synthetic question sets | 13/13 correct outcomes |
| Executed valid answers matching planted references | 9/9 |
| Deliberately bad plans/explanations caught in dev evaluation | 16/16 |
| Missing definition explicitly asked | 1 |
| Unanswerable question explicitly declined | 1 |
| Accepted numeric claims without executed fact references | 0 |
| Unrequested data changes | 0 |
| Provider network calls in offline validation | 0 |

All executed tests passed (220/220); skipped tests are **not** counted as passes.
The dev-bank outcome rate is not a measured general-purpose natural-language accuracy rate.
The fake provider supplies scripted plans, SQL and explanations; reviewer approval establishes
intended semantics. These tests measure execution, contracts, verifiers and rejection behavior.

## Per question type and questions per file

| Synthetic question type | Engine outcome | Reference outcome matched | Questions asked |
|---|---|---|---:|
| cannot_answer | cannot_answer | PASS | 1 |
| conversion | verified | PASS | 1 |
| count | preliminary | PASS | 1 |
| group | verified | PASS | 1 |
| injection | verified | PASS | 1 |
| join_fanout | blocked | PASS | 1 |
| join_safe | verified | PASS | 1 |
| missing_definition | needs_definition | PASS | 1 |
| negative | blocked | PASS | 1 |
| nested | preliminary | PASS | 1 |
| status_filter | preliminary | PASS | 1 |
| time_window | verified | PASS | 1 |
| total | verified | PASS | 1 |

A missing definition and a declined unsupported question are correct **non-numeric** outcomes.
Fan-out and the negative aggregate are intentionally blocked. The nested case includes an
explicitly approved child-table expansion and then an executed child quantity query. Original
parent rows, totals and r-IDs stay unchanged. Creating the approved child version is an
explicit requested data operation, not an unrequested modification.

## Per verification check in the dev-bank run

| Check | PASS | FAIL | Not applicable | Not run |
|---|---:|---:|---:|---:|
| code_validation | 10 | 0 | 0 | 1 |
| join_safety | 1 | 1 | 9 | 0 |
| known_figure | 0 | 0 | 10 | 1 |
| known_figure_from_review | 0 | 0 | 10 | 1 |
| number_match | 9 | 0 | 0 | 2 |
| plan_validation | 11 | 0 | 0 | 0 |
| recomputation | 10 | 0 | 0 | 1 |
| reconciliation | 10 | 0 | 0 | 1 |
| row_accounting | 10 | 0 | 0 | 1 |
| sample_size | 10 | 0 | 0 | 1 |
| sanity | 9 | 1 | 0 | 1 |

The FAIL cells are planted failures that correctly block answers. A blocked join prevents later
execution checks; an invalid result prevents explanation. Missing definitions and unsupported
questions do not run analytical code. Absent known figures and absent joins are explicitly
not applicable, rather than silently skipped. Additional unit tests exercise both matching and
conflicting reviewer figures, including Module 4 references in their exact source row scope.

The full suite additionally catches wrong filters/columns/aggregations, unconfirmed joins,
invalid row counts and totals, invented numeric prose (including other languages), unsupported
correlations, stale versions/definitions, cache tampering and wrong Python results. Every
presented analysis number is rendered by code from executed evidence. Freeform model prose
is not accepted: reviewed grammatical shells avoid assertions hidden in number words.

## Sandbox and integrity evidence

SQL attacks cover DROP, COPY, ATTACH, extensions, file/network table functions, multiple
statements, runaway computation, memory allocation and large outputs. Python attacks cover
file/network/shell access, disallowed imports, introspection, infinite loops, memory bombs and
large outputs. They are rejected or terminated cleanly. A kernel-level test bypasses the AST
validator and checks file, socket and exec denial from a thread created before filter loading.

All original preparation Python modules apart from the thin API integration are byte-for-byte
preserved; see `module5-core-preservation.json`. Snapshot/source hashes and version counts
prove zero unrequested source changes across tested operations. Analyses add audit/metadata
records. They do not silently create cleaned versions or apply findings.

`ruff check`, Python compilation and JavaScript syntax checks pass. The API end-to-end test
covers plan display before execution, explicit approvals, grouped results, verification data,
exact outbound payload records, chart/query linkage and an identical rerun. **Browser visual
verification is blocked by the environment URL policy**; no visual/interaction pass is claimed.

## External grading and live provider

- External grading: **SKIPPED**. `ANALYST_GRADING_BANK` is unset. No external files were opened
  while building checks or analysis. There are no per-question external scores to report.
  The one-shot runner is included and guarded by an exclusive outside marker; its independent
  question manifest format is in `MODULE5.md`. No grading-bank-dependent tuning occurred.
- Optional live Gemini: **NOT RUN**. `GEMINI_API_KEY` is unset. Missing-key behavior, timeout,
  rate-limit/backoff, budgets and request shape pass mocked offline tests. This does not
  establish compatibility with a live account/model, available quota or current provider uptime.

## Limits and untested behavior

1. Query grammar is intentionally bounded: a single metric, direct grouping, explicit filters,
   and at most one confirmed many-to-one/one-to-one join. Arbitrary CTEs, many-to-many joins,
   windows, causal analysis and statistical correlation calculations are unsupported.
2. Independent Decimal recomputation verifies approved plan arithmetic, not the business truth
   of that plan. Reviewer definitions and interpretation approval remain necessary. Nonadditive
   metrics do not have an additive grand-total reconciliation. Decimal precision is bounded;
   inexact AVG results can fail and are not rounded or silently tolerated.
3. Sanity bounds are only reviewer-declared constraints. Tiny groups are blocked using a
   configurable minimum; statistical reliability is not established merely by changing it.
4. Correlation claims are rejected without an executed correlation statistic. Hypothesis text
   remains explicitly labelled and restricted; there is no insights narrative engine.
5. The Linux subprocess combines AST validation, a disposable read-only copy, kernel syscall
   denials and resource caps. It is not a VM or proof against native-library/kernel exploits.
   Native Windows/macOS analysis workers, malicious native-memory exploits, production loads,
   concurrent/multi-user isolation and independent security review remain untested.
6. JSON expansion supports reviewed arrays of scalar-field objects. Recursive expansions
   require further explicit steps. Parent totals stay separate; arbitrary nested rollups are
   not inferred.
7. Cache/replay results are deterministic for tested data and pinned definitions. An administrator
   can modify the local database; records are not externally signed or tamper-proof. Live-model
   outputs are not claimed deterministic. Exact replays bypass the provider.
8. The external runner itself has not been exercised on an independent Module 5 bank. Browser
   visual behavior and real Gemini responses remain unverified. These omissions are not passes.

Machine-readable evidence: `module5-dev-validation.json`, `module5-test-results.xml`,
`module5-external-validation.json`, `module5-live-validation.json`,
`module5-ui-validation.json`, `module5-source-freeze.json`.
