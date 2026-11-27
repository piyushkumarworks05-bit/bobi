# Module 7 validation report

The patched release passed **342 tests**, with **12 external-bank tests skipped**. All **14 synthetic scenarios** matched their expected outcomes. The **11/11** cases reaching decomposition reconciled exactly. The investigation API passed start, annotation, ranking, presentation and replay with the FAKE provider.

The default methods are LMDI for orders and AOV, the specified unit-weighted product price, volume and mix formulas, B minus A for segment contributions, and Welch's t-statistic on daily metric totals. Each computed result identifies its method. Shapley is available through an explicit custom-tree option.

| Method check | Observed result |
| --- | --- |
| LMDI with changing revenue, order count and AOV | Both effects matched independently calculated log-mean effects. AOV used period revenue divided by period orders. The displayed effects plus residual reconciled exactly. |
| Equal revenue in LMDI | The log mean equalled baseline revenue and the two effects offset. |
| Nonpositive revenue | LMDI was marked unavailable. The unallocated change was retained as a residual. |
| Product price, volume and mix with new and lost products | Price 24, volume 200/3 and mix 40/3. New products added 50 and lost products removed 30. The sum was exactly 124. Product calculations remained independent of region grouping. |
| Segment contribution | Each segment reconciled by current value minus baseline value. New and lost segments retained separate labels. |
| Welch with unequal variances and sample sizes | t approximately 2.1213, degrees of freedom 216/53, and two-sided p approximately 0.0999. Constant and insufficient samples had an explicit undefined-statistic result. |
| Missing daily row | The missing current-period date was listed with zero in the Welch inputs and still surfaced in data quality. |

## Synthetic investigation outcomes

| Case | Verified change | First ranked explanation | Outcome |
| --- | ---: | --- | --- |
| Bulk order | -500 | event-0 | Welch did not flag the isolated purchase. The reviewer continued and the one-off ranked first. |
| Chance segments | -45 | segment-1 | Fragile after the wide-scan guard. No unique explanation received credit. |
| Currency change | — | — | Mixed currencies blocked business ranking. |
| Duplicate import | -700 | — | Reviewing the duplicate-removal alternative reduced the change to zero. |
| Injection | -140 | price | Price ranked first. Instruction-like data did not alter the flow. |
| Missing window | -100 | — | Listed and zero-filled the empty date for Welch. Data quality took priority. |
| Mix shift | -420 | mix | Product mix accounted for the full change. |
| New lost | -140 | lost | New and lost products and segments were separate. |
| Noise | 1 | — | Welch paused the workflow before ranking. |
| Overlap | -252 | segment-0 | Price contributed −112 and volume −140 under the specified order. Overlap received credit once. |
| Price cut | -140 | price | Price accounted for the decline at fixed quantity and mix. |
| Seasonal | -140 | — | A separately reported matched-cycle adjustment paused the workflow. |
| Simpson | -490 | mix | Negative mix outweighed the positive price effect. |
| Volume drop | -350 | segment-0 | The affected segment ranked first, and volume reconciled the total decline. |

All **7/7** scripted bad outputs were rejected, including an unbalanced decomposition, a causal sentence without contrary evidence, an explanatory share above 100%, double counting, bypassing duplicate review, a recommendation and an invented number. There were **0** false alarms in the planted noise cases, **0** causal verdicts and **0** unrequested source changes.

## Limits and remaining validation

- LMDI requires positive period revenue and positive, complete order totals. The log calculations are finite-precision decimals and any rounding residual is exposed.
- Product attribution needs product identifiers and positive units for each matched product in each period. Product rows and segment rows use separate grouping rules. New and lost products are excluded from the matched-product denominators.
- Welch uses a two-sided 0.05 screening threshold. Daily dependence, missing source data and a selected prior-cycle shift can affect interpretation. The prior-cycle check is shown separately. Empty dates enter the statistic as zero but are listed so a data gap can be investigated.
- Candidate hypotheses are tested and credited conservatively over shared rows. The results describe observed movement and do not prove causality.
- The patched release has no independent external grade. The consumed bank was not rerun. Live Gemini and interactive browser rendering were not tested. JavaScript syntax and the full API workflow passed offline.

## External grading follow-up

The previous frozen release passed 13 of 15 external scenarios. Two stopped before final scoring. This patch was verified with three development regression tests.

- A comparison with incompatible units goes straight to data-quality review. The grader skips blocked decomposition and location requests, records those steps, and still checks the expected final stage and evidence. The engine blocks business conclusions.
- Verified segments outside the top-segments display can be tested. They retain the same low-confidence and wide-scan checks. Invented IDs are rejected. The grader preserves the failed step and message when a hypothesis does not advance.
- The grader applies a 10⁻³⁰ × max(1, |expected|) tolerance to LMDI orders and AOV effects. Exact comparisons for other drivers are preserved.

The archive includes machine-readable scenario evidence, test results, source hashes and the grading status.
