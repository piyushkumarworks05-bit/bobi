# BOBI business performance release candidate

**Release decision — hold.** The changes are local. Production remains on 632c605. This candidate extends BOBI around the engine. It does not alter the engine packages or landing page. The only frontend changes are scope explanations in Studio, SQL and the dashboard. The existing question cards now also collect metric definitions.

## What changed

| Phase | Implemented in this candidate | Limits and follow-up |
| --- | --- | --- |
| 1. Accuracy | Confirm a customer key and additive revenue. Ask for a reporting date when there are several. Confirmed status exclusions flow into the new reviewed version for SQL, charts, Ask and exports. Require separate order IDs for repeat purchases. | Existing projects keep their history. Reimport older projects with exclusions before comparing scopes. A manually written query can still define a different metric. |
| 2. Performance | Rank observed days, Monday-based weeks, months, quarters and calendar years. Show monthly highs and lows, changes, rolling 7/30/90/365-day comparisons, momentum, recovery, same month last year and customer activity where supported. | Bounds are based on observed dates. Missing activity inside a period may represent missing records. Confirm the reporting calendar and source coverage. Trends show the last 24 comparable months at most. |
| 3. Diagnostics and finance | Reconcile segment changes, separate order volume and average value effects, flag loss-making rows, calculate cost and gross margin, compare additive row targets and show supplied net profit, cash movements and expenses. Show a baseline warning when a driver forecast performs worse. | Profit needs valid cost data. No automatic reconciliation of multiple accounting statements. Use additive row_revenue_target, not a monthly target repeated on every transaction. Explicit financial fields require the stated sign and grain. |
| 4. Consulting | Tailor decision prompts to the business type and goal. Identify concentration, below-cost sales, target gaps and segment declines. Prioritise observed amounts, show sensitivity and propose 30/60/90-day steps. | These are rule-based recommendations. Exposure is not a causal estimate or return on investment. Validate intervention costs, owners and outcomes with the business. Sector coverage is limited. |
| 5. Deliverables | Automatic business review in Insights. Detailed period rankings, diagnostic notes and recommendations feed general PDF, PowerPoint and workbook exports. Reuse evidence rows and existing dashboard controls. | Native briefing and investigation documents remain separate. Alternate measures in Studio may differ from the review. Download and visually inspect representative production deliverables before sign-off. |
| 6. Validation | Automated adapter and native-engine regressions, benchmark prompts, synthetic stress and a public retail case. | Independent business datasets, users and live provider acceptance remain mandatory before launch. |

## Test record

- The final business question bank passed all 200 synthetic prompts. This includes 132 pairwise calendar comparisons, 48 rankings and 20 refusals for missing periods. The bank uses two trading days per month across two regions and two products. The test checks amounts and periods through the native conversation API with BOBI's question normalisation, without external AI. A separate regression checks that the word May remains unchanged when used as a modal verb.
- The earlier benchmark caught an error where comparing May with July silently selected June. BOBI now clarifies the month in explicit comparison wording before passing it to the engine. Raw engine callers outside BOBI still need unambiguous month wording.

- Local production frontend build and TypeScript passed.
- A combined suite of 155 tests passed with two warnings. A later focused run of 82 tests passed with two warnings, including 21 additional cases. The suites overlap.
- Synthetic tests cover 50 variations of a sales fixture, twenty deliberately planted declines, repeated orders, currency mismatches, partial months, gaps, recovery, exposure and 15,000 rows. Variations of a fixture are not independent businesses.
- The hosted workflow simulated Supabase and AI responses. A 22-row input with two excluded orders reconciled to 20 rows and 2,048.00 in the reviewed workflow. The original high-value sale remained in major units. PDF and PowerPoint were parsed locally and Excel values checked.
- Public check used D. Chen, [Online Retail](https://doi.org/10.24432/C5BW33), UCI Machine Learning Repository, 2015, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Transformation excluded cancelled invoices, missing customer IDs, nonpositive quantities and nonpositive prices. December 2010 through June 2011 yielded 172,635 eligible lines aggregated into 8,802 invoices. BOBI and an independent pandas calculation agreed on gross sales of 3,993,805.65, 2,960 buyers and seven monthly totals. This exercised the analytics module, not the full raw workbook upload.
- Original engine check found no content differences against the deployed source after normalising line endings. Twelve files in the deployed package already differ from the v1.1.0 manifest. Those differences were left intact.

## Release gates still open

1. Review 50 independent business datasets against owner-approved definitions and answer keys. Include non-retail businesses, partial histories, repeated invoice lines and returns. Require no critical monetary, identity or scope errors and at least 95% detection of planted high-priority problems. Keep dataset permissions documented.
2. Establish accuracy and trust with five consenting business pilots. Record baseline effort, verified errors, decision usefulness, actions, outcomes and repeat usage. Do not use a synthetic fixture as a pilot.
3. Run the existing scripts/live_check.py separately for Gemini, Groq and NVIDIA in a configured staging environment. Check paid usage limits before invoking a live provider. Complete one real model-assisted investigation, review evidence and rerun it. A test with fallback does not establish which keys work.
4. Validate signed-in Linux hosting, concurrency, account isolation, legacy exclusions, report downloads and visual layout. Independently inspect the full report for unsupported numeric claims. Resolve critical issues and rerun checks on the exact release commit before promoting it.

## Reproducibility

Run commands from backend using the project Python environment. The original public zip is excluded from the code package.

```text
python -B -m pytest -p no:cacheprovider -q tests/test_bobi_performance.py tests/test_bobi_consulting.py tests/test_bobi_forecast.py tests/test_bobi_investigation.py tests/test_bobi_models.py tests/test_bobi_sql.py tests/test_hosted.py tests/test_consult.py tests/test_converse.py tests/test_patterns.py tests/test_relationships.py tests/test_experiment.py tests/test_arithmetic_consistency.py
python -B -m pytest -p no:cacheprovider -q tests/test_bobi_question_bank.py
python -B bobi_public_check.py path/to/online-retail.zip
```
