# Module 6 validation report

The full offline suite passed **306 tests** with **12 skipped**. The pre-change baseline passed 234 tests with 12 skipped. The skipped tests require an independently supplied external bank. The header regression tests cover both `header_looks_like_data` and `leading_rows_skipped`, including the five original header cases.

All **19/19** synthetic cases matched their expected computations or decisions. This includes 16 preliminary numeric results, one mixed-currency block, one request for a period definition and one unsupported question. **8/8** deliberately bad plans or explanations were rejected. Numeric explanations only rendered values from executed result references. The question-bank tests recorded **0 unrequested data changes**. They compared the source bytes, row values and current version before and after execution. The arithmetic approval test separately exercised an explicitly requested correction.

The arithmetic check found 1 of 1 planted cases and all 1 findings matched the annotations. Across the detector bank, 35/35 planted findings matched. This measures detection on specific synthetic fixtures. The arithmetic detector only considers conventional column labels, tests at most three candidates per role, supports fraction and percent discounts, and requires exact agreement on at least 80% of at least three comparable rows. Tax, fees, rounding and alternative business formulas can all explain mismatches. The finding includes the observed values and lets the reviewer keep them, escalate or propose a separately approved correction.

## Synthetic question outcomes

| Question type | Outcome | Matched | Definition asked | Low confidence | Unverified items |
| --- | --- | --- | --- | --- | --- |
| Cannot answer | Cannot answer as expected | Yes | — | — | — |
| Category injection | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Difference | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Direction reversal | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Distribution tail | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Mixed currency | Blocked as expected | Yes | — | — | Mixed currency. No answer released. |
| Month comparison | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Multiple metrics | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Needs period definition | Asked for definition | Yes | Yes | — | Period date choice pending |
| Partial month | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Ranking tie | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Ratio of sums | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Relationship | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Series undated | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Share total | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Small sample | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Top five other | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Unequal row ratios | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |
| Zero denominator | Computed · PRELIMINARY | Yes | — | Yes | Review checks not run |

The synthetic question harness intentionally leaves Module 4 checks open for each imported version so the PRELIMINARY gate is exercised. It uses approved versions and verified computations. Tests also cover latest-version rejection, definition staleness, replay, cache invalidation after a new reviewer control figure, and a rejection that leaves the underlying source intact.

## Bad plans and explanations caught

| Rejected change | Gate |
| --- | --- |
| Wrong period start | Exact match to the confirmed definition |
| Off-by-one end date | Exact match to the confirmed definition |
| Average of ratios in place of ratio of sums | Exact match to the confirmed ratio method |
| Missing Other group | Strict plan contract and ranking reconciliation |
| Presenting a partial period as complete | Completeness recomputed from the reviewer reference date |
| Invented number in the explanation | Fixed sentence and executed-reference check |
| Added filter | Extra predicates rejected against the confirmed definition |
| Swapped period values in the explanation | Fact reference roles checked in sentence order |

The backend also rejects generated code that differs from the approved SQL. Planted instruction-like text in date and category cells is treated as data. The invalid date contributes to the undated amount. Explanation requests send bounded reference names rather than computed cells or category text. Static JavaScript checks and the API confirmation-to-replay integration test passed.

## Verification and limits

| Verification | Evidence and limit |
| --- | --- |
| Date boundaries and period alignment | Explicit inclusivity, elapsed days and completeness are tested, including leap-day boundaries and future rows in incomplete periods. Dates use the reviewer timezone and reference date. A valid but wrong source date or reviewer decision remains possible. |
| Second computation | DuckDB and an independent Python row calculation agree on all successfully executed cases. Additive totals compare exactly. Quantiles, means, correlation and explicitly approved average ratios use `1e-10` absolute or relative tolerance. Both paths use the same confirmed date normalization, which is covered separately by calendar, timezone and DST tests. |
| Undated, bucket and group accounting | Dated buckets and the undated amount reconcile to the approved metric scope. A range restriction is shown separately. Group totals plus Other are checked. An unobserved bucket is not invented. Ratios are not added across groups. |
| Denominator and percentage safety | Zero and null denominators render as undefined. Very small observed bases are flagged and displayed. The intended universes and units still depend on the confirmed definitions. |
| Unit and currency compatibility | Explicit unit columns and clear currency/UOM labels are checked. A mixed-currency test fails as expected. The engine does not infer hidden units when no usable metadata or review finding indicates them. |
| Sample size | Uses non-null contributing counts and complete pairs for correlation. The default threshold is 30. A count threshold does not establish statistical significance. |
| Direction reversal | The guard compares aggregate directions with groups large enough in both periods. It identifies the planted reversal and shows both directions. It does not prove a causal or statistical finding. |
| Row accounting and reconciliation | Source `r`-IDs, filter reasons, independently calculated totals and applicable reviewer figures are recorded. The metric scope is the approved definition. No broader analysis join is executed. |
| Number match | Fixed templates and semantic fact positions reject free-form numbers, swapped references and unsupported claim labels. The check validates the claims presented, not the reviewer's business intent. |

The [machine-readable question report](module6-dev-validation.json) contains each verification status by question type. The [detector report](module6-check-validation.json) includes counts and detector scores. The [JUnit report](module6-test-results.xml) records the full suite.

## Remaining validation

- **External grading skipped.** `ANALYST_GRADING_BANK` was unset. No grading data was opened. The one-shot grader and frozen source hashes are included. The external result report has no per-type scores until an external bank is supplied.
- **Live Gemini not run.** All test questions used FAKE. Gemini behavior on the larger plan schema and its ability to pick the right definition from a naturally phrased question remain unverified.
- **Browser validation blocked.** The execution environment denied Chromium's socket creation before page tests ran. The browser script is included for a local run. API and JavaScript checks do not establish rendering behavior.
- Load testing with large or high-cardinality tables and Windows/WSL2 installation were outside this test run. Module 6 reuses the existing read-only worker and resource limits. Its definition scope is one approved table and uses additive sum/count metrics for period comparison, ranking and derived measures.
