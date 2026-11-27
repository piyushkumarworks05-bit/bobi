# Module 7 · Investigate an observed change

Run a Module 6 comparison on an approved dataset. From its result, choose **Investigate this change**. Confirm that the two periods are complete and comparable, choose approved segment columns, and select a confirmed order measure for orders × AOV or a confirmed quantity measure and product column for price, volume and mix. The investigation uses the comparison's date column, timezone, metric and filters.

1. **What happened?** The engine replays the approved comparison in its existing read-only worker and independently recomputes the amounts. It checks ordinary variation. A result within that range pauses the flow until the reviewer explicitly continues.
2. **What contributes?** Review the exact driver and segment arithmetic. Confirm the order or quantity measure and review the formula shown in the result. A segment-only view is available if the business has not confirmed a driver definition.
3. **Where and when?** Inspect top segments, all others, new and lost segments, optional parent-to-child drill-down, observed buckets, the candidate level shift and isolated events.
4. **Rule out data issues.** Inspect open findings and recomputations under their executable answer options. This works on copies. Answers needing source information are marked pending. Source incompatibility blocks business ranking. A plausible artifact that substantially removes the change needs explicit acknowledgement before continuing.
5. **Tell me what you know.** Add dated business events with their scope, source and reviewer. Select the general, e-commerce, fintech or travel question pack. It supplies questions and example metric patterns.
6. **Test possible reasons.** The provider proposes bounded structured tests using verified target IDs. The catalog highlights the top segments, and every segment in the decomposition remains eligible. The engine applies the same confidence and robustness checks to each segment. The null and source checks are recorded even if the provider proposes no business hypothesis.
7. **What can and cannot be said?** Inspect the ranked hypotheses, supporting and contrary evidence, overlap, unexplained share, sensitivity, and questions for the business. Open the audit to see row IDs, the approved version, exact computation and model inputs. Replay uses the saved inputs and scripted provider responses.

## Definitions and interpretation

**Orders × AOV.** The default is additive log-mean Divisia (LMDI). AOV is revenue divided by orders for each period. Let `L = (R_B − R_A) / ln(R_B / R_A)` and use `L = R_A` when revenue is equal. The orders and AOV effects are `L × ln(Orders_B / Orders_A)` and `L × ln(AOV_B / AOV_A)`. The report shows the log mean and both ratios of sums. Logs are evaluated at high precision and displayed to 34 significant digits. An explicit rounding residual keeps the displayed reconciliation exact. Nonpositive revenue or incomplete or nonpositive order totals leave the decomposition unavailable and preserve the change as an unattributed residual.

**Price, volume and mix.** Let `P_p = revenue_p / units_p`, `U` be total units and `s_Ap` each product's baseline unit share. Compute these effects over matched products only:

- Price: `Σ U_Bp × (P_Bp − P_Ap)`
- Volume: `(U_B − U_A) × (R_A / U_A)`
- Mix: `Σ P_Ap × (U_Bp − U_B × s_Ap)`

Here `R_A` and `U_A` refer to matched products. New products contribute their current revenue and lost products contribute the negative of their baseline revenue. Both have separate lines. Exact rational arithmetic gives zero residual when matched-product inputs are valid. The product column is selected independently of the segment grouping.

**Segment contribution.** Each row is its segment's current metric minus its baseline metric. New and lost segments have separate presence labels. A segment can group by region while product attribution uses a different column.

A custom tree may explicitly opt in to Shapley using `custom_factor_method: "shapley"`. The standard confirmed factor pair of orders and `target / orders` resolves to LMDI automatically. All factor measures must use the same table and filters. A custom product that differs from observed endpoints exposes its residual, and the factor tests are marked low confidence. A distinct customer or order count requires a separately prepared approved measure in this version.

Segment ranks use absolute movement with well-supported counts first. Top-one, top-three and top-five concentration uses gross absolute movement. Signed contribution uses the net change. These are different denominators and offsets can give a signed factor share above 100%. Hypothesis credit is restricted to movement in the direction of the observed change and capped at the remaining net amount. The engine conservatively avoids double counting by excluding extra credit for hypotheses with overlapping evidence rows. It can leave more movement unexplained than a fully specified causal model.

**Daily noise check.** Welch's t-statistic compares the two periods' daily means using their separate sample variances. It always uses calendar days in the approved timezone, regardless of the timing chart's bucket. Empty days enter as zero and are listed by period. Dates with rows but no observed value stay unknown and are listed separately. The result includes a two-sided p-value and uses 0.05 as a screening threshold. With fewer than two usable days per period, the result is insufficient. For two constant daily series, t and p are undefined and the workflow reports whether the constant levels differ. The reviewer can select two matched earlier ranges. The report retains the unadjusted Welch result and shows a separate check against the selected prior-cycle mean shift when those ranges are aligned and complete. Change-point detection compares adjacent three-bucket means and reports an eligible candidate. Daily timing sensitivity switches to shifted two-day buckets. For a coarser calendar, sensitivity shifts the bucket boundary by one day. Exact-date totals do not depend on timing buckets.

The default minimum is 30 observed rows per side. Wide scans use a stricter count floor and compare against seeded random groupings. Sensitivity shifts period edges by a day where comparable coverage exists, removes the largest absolute transaction, tries available finding answers, and uses a seeded row bootstrap within each period. Rank retention is evaluated within driver, segment or event families. An unavailable check is explicit and prevents a `holds` rating. These are descriptive stability rules.

## API

All mutations use `X-Review-Intent: local-review` and a named reviewer. Start with `POST /api/analysis/questions/{question}/investigations` and `{"actor":"Reviewer","spec":{"comparable":true,"dimensions":[]}}`. The plan can include `orders_metric` for LMDI or `quantity_metric` and `product_dimension` for product attribution. Existing quantity plans with one grouping column use that column as the product. Custom trees use a `factors` array with `label`, `numerator` and optional `denominator`, `prior_cycles`, `pack` and supported calendar options. Use `hierarchy: true` for two dimensions in parent/child order. Set `max_hypotheses` in the advanced options to change the proposal limit.

| Endpoint under `/api/analysis/investigations/{id}` | Body or result |
| --- | --- |
| `GET` | Current audited record, version state, evidence and next step |
| `POST /steps` | `actor`, the exact current `step`, and when requested `acknowledge` or `override` |
| `POST /annotations` | `actor` and `spec` with `event_type`, ISO `start` and `end`, `scope`, `source`, and optional `note`. The event end is inclusive. |
| `POST /replay` | `actor`. Replays the recorded verified computation with the same source and definition signatures and uses saved provider responses. |

Unapproved, stale, incomplete or overlapping periods cannot start a business investigation. A blocked Module 6 comparison can open a read-only source diagnostic so the reviewer can see why it failed. No SQL or mutation instructions from the provider run in Module 7. The investigation's sandbox entry point is the Module 6 replay. Trusted application code operates on the matching snapshot for the remaining calculations. The provider sees catalog IDs, reviewed definition excerpts, period metadata and annotation type/dates. Raw notes, row IDs and segment cell values are omitted from Module 7 provider requests.

## Validate

Use `python -m pytest tests/test_module7.py tests/test_module7_api.py -q` for the workflow suite. Run `python -m pytest tests/test_module7_methods.py -q` for direct formula and approved-investigation tests. Synthetic sources and planted reference outcomes are under `tests/dev_bank/module7/`. Use `python scripts/make_module7_dev_bank.py` to regenerate them.

For one independent grading run after freezing the runtime, set `ANALYST_GRADING_BANK` to a writable directory outside this project, then run `python scripts/grade_module7_once.py`. The grader writes a one-shot marker with a runtime hash. The external manifest `module7_scenarios.json` has a `scenarios` array. Each case supplies `name`, a relative dataset `file`, optional `import_options` or `table_index`, `metrics` keyed by `target` and any additional driver aliases, a reviewed `comparison`, the investigation `plan`, ordered `steps`, and independently prepared `expected` fields. Models use `fake_outputs` for hypothesis proposals and explanation shapes. Supply optional `checks` and dated `annotations`. Expected fields can include `stage`, exact `change`, `drivers`, `residual`, `ranked_first`, `robustness`, `noise` and `artifact_first`. A blocked comparison may go straight to data-quality review. The grader records skipped decomposition or location steps and still checks the manifest assertions against the observed outcome. If a step fails, the report includes its stage and original error. LMDI orders and AOV effects use a tolerance of 10⁻³⁰ × max(1, |expected|). Other numeric checks remain exact. Keep the manifest and expected outcomes with the external bank. Validate fixes on development fixtures and use a fresh bank for a new independent grade.

See [the Module 7 validation report](module7-validation.md) for the outcomes and limits of this release.
