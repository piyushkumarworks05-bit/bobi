# Module 6 · Broader verified analysis

In the local review page, open a project and approve the latest dataset version. Confirm base metrics in **Define a measure**. Open **Compare, rank or explore a measure** and choose the operation, measures, grouping and applicable dates or units. Preview the definition and confirm it. Type a question in your own words and choose **Show interpretation**. Check the selected definition, dates, filters and SQL before choosing **Approve shown plan & run**. Editing the question disables execution of the old plan. Enter inserts a newline. Ctrl+Enter or Cmd+Enter previews the question.

The result links to executed SQL, bound parameters, the approved version, definitions, the verification checklist and contributing `r`-IDs. Views show **PRELIMINARY** when relevant findings remain open. Failed verification leaves the evidence in the local audit and suppresses the answer and chart. A definition revision or data version change marks saved answers stale.

| View | What the reviewer confirms and what the engine computes |
| --- | --- |
| Compare two periods | Choose the date column, local timezone, reference date and two explicit date ranges. See the totals for A and B, B minus A, and percentage change from A. The planned and observed ranges are both shown. |
| Explore a time series | Group by day, week, month, fiscal quarter or fiscal year. Choose the start weekday for weeks and the first fiscal month for quarters and years. Optional change is relative to the previous observed bucket and indicates nonadjacent buckets. An incomplete bucket is labelled. |
| Derived metric | Select two confirmed metrics. Ratio is ratio of sums. A reviewer can explicitly confirm an average of paired row ratios through the advanced definition. Difference requires compatible units. A share uses the second metric's whole-scope total as the denominator. |
| Rank groups | Select top or bottom, a grouping and the cutoff. Include ties or break them deterministically using group labels. The separate Other row accounts for remaining groups. |
| Multiple metrics | Show up to four confirmed additive measures, grouped by one or two columns or shown as totals. Each measure retains its own approved filters. |
| Distribution | Show non-null count, minimum, maximum, mean, median and continuous p25, p75, p90 and p95. The divergence flag marks an absolute mean–median difference greater than half the absolute median, with a small numerical floor. |
| Relationship | Compute descriptive Pearson correlation on complete numeric pairs in the common confirmed filter scope. Show the number of pairs. An insufficient or constant series gives an undefined correlation. |

## Period and measure rules

Dates use `YYYY-MM-DD` start-inclusive and end-exclusive boundaries. The reviewer-supplied reference date represents the **start** of that date in the chosen timezone. A partial range includes only dates before the reference date. Time-series buckets also stop at that cutoff. Rows on or after it remain in the audit. The engine compares observed totals and reports unequal lengths. It does not extrapolate either period. A date-only cell represents the confirmed local calendar day. Offset timestamps are converted to that timezone. Naive timestamps use that timezone only when the local time is unambiguous. ISO dates or explicitly selected slash formats are supported. Blank, unparseable and ambiguous dates remain in the undated amount with their row IDs.

Specify the date field and cancellation/refund treatment in the confirmed definition. For example, use the original order date for a metric that assigns refunds to the original period. The selected date field and confirmed metric filters determine the executed scope. When treatment requires choosing a different date field on different rows, prepare and approve a single attribution-date column first. For relative questions like “last month,” confirm the exact range in relation to the reference date. A model can ask for the missing definition, and the UI lets the reviewer supply it without guessing.

Module 6 operates on one approved table per definition. Use sum and count metrics for comparison, series, ranking, derived measures and multiple measures. Reviewed joins remain available through Module 5. The existing cleaning flow is the place to confirm numeric/format corrections and unit conversions. Use compatible units and supply a reviewer-approved conversion with rate/date on the base metric where needed. Automatic checks treat clear currency, denomination and UOM column labels as candidates for time-based checks. Also select any unit columns whose names are ambiguous. Observed mixed values or blanks in those columns block the time-based answer. Relevant open mixed-currency or scale findings can also block.

Percentage change uses `(B − A) / A × 100`. A zero or null denominator is undefined. Small bases are flagged and reported with the underlying value. The proposed small-base threshold defaults to `1` in the metric's units and is visible in the definition. The broader minimum sample setting is `broad_minimum_sample`, default `30`. Low-confidence labels are descriptive warnings. The direction-reversal check compares the overall direction with groups that meet this sample threshold in both periods. It reports a reversal when most such groups move in the opposite direction.

## API

Use the existing local review intent header for mutations. The broader definition is proposed through `POST /api/analysis/projects/{project}/broader-definitions` with `{ "spec": {...}, "actor": "Reviewer" }`, then confirmed through `POST /api/analysis/definitions/{id}/confirm` with `{ "actor": "Reviewer", "confirmed": true }`. Read definitions with `GET /api/analysis/projects/{project}/definitions` or `GET /api/analysis/definitions/{id}`. The former includes the `broader` list. Confirmed records have owner, confirmation time and schema signatures.

The existing `/ask`, `/plan`, `/execute`, `/rerun` and question audit endpoints accept the broader workflow. A ready Module 6 plan contains `broad_definition_id`, the confirmed `broad_spec`, `periods_complete`, and its one table alias. The interpreter cannot add filters or change the confirmed boundaries, grouping, aggregation, ties or period completeness. The API returns the plan, SQL bundle and exact parameters at preview. Execute requires explicit confirmation. A replay revalidates stored SQL, reruns it on the approved version, checks an independent computation, and compares the result digest.

The provider receives the same bounded sample and profile through the existing planning interface. The explain request receives verified fact **references** for up to twenty result rows. The engine fills the values locally after checking the fixed sentence shape, label and reference roles. The audit shows exactly what was sent. The synthetic test bank runs with FAKE and does not require a key.

## Validate

```bash
python -m pytest -q
python -m scripts.evaluate_dev_bank
python scripts/evaluate_module6_dev.py
```

The optional local browser check uses Playwright and Chromium. Run `python scripts/validate_module6_browser.py` in an environment where Chromium can launch.

For one external grading run, set `ANALYST_GRADING_BANK` to a directory outside the project and run `python scripts/grade_module6_once.py` after freezing the code. The grader writes a marker in that external directory and records a runtime hash. It expects `module6_questions.json` with a `questions` array. Each entry declares `id`, `type`, a relative `file`, optional ingestion `options` and `table_index`, `question`, confirmed base `metrics`, and a broader `spec` using symbolic `metric0`, `metric1` references. Use `expected_rows`, `expected_status` or `expected_failed_check` as independent reference outcomes. Where needed, use `plan_overrides`, `scripted_code` or `scripted_explanation` to exercise a deliberate failure. The grader reports by question type. Keep inputs and reference outcomes outside the repository and do not tune after grading.

See [the validation report](module6-validation.md) for tested behavior and limits.
