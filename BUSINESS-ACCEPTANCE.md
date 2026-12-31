# Business consulting release contract

This release targets one reviewed business dataset at a time, with an optional second comparable snapshot for follow-up. The engine distribution, UI, public site and third-party integrations stay unchanged. All new functionality lives in the BOBI adapter. No new paid service is required.

| Area | Acceptance check |
| --- | --- |
| Business context and diagnostics | Use confirmed definitions and the project goal. Calculate industry measures only with explicit matching columns. Distinguish missing or invalid evidence from weak performance. |
| Financial modelling | Reconcile reported amounts, unit contributions, cash and break-even assumptions. Reject mixed currencies and duplicate transaction grain. Compute sensitivities from user assumptions. |
| Forecasting | Benchmark each available horizon against the last observation with expanding windows and held-out periods. Show errors, limitations and a simple fallback when it wins. |
| Consulting | Run the review on confirmation. Rank problems with evidence, alternative explanations, owner, action, threshold and follow-up. Separate risk exposure from estimated benefits. Screen model output against verified findings. |
| Business memory | Keep versioned, owner-scoped decisions, assumptions and goals. Allow correction and removal. Track implementation, deadlines, measured progress and cost. Reject incompatible or stale comparisons. |
| Deliverables | Include business recommendations, methods, limitations, actions and measured outcomes in PDF, PowerPoint and Excel. Private notes stay out of exported material. |
| Verification | Exercise real public cases, adversarial cases, historical regressions, exports and access boundaries. Hold deployment until live AI, hosting, concurrency, visual review and customer pilot gates have evidence. |

The launch criteria in BOBI-launch-review.md remain in effect. Data-dependent conclusions require the relevant fields. No unsupervised external actions, new tracking SDK, new UI or automatic production deployment are included.

## Using this release

Open a reviewed project and use Ask your data. These commands run locally on the BOBI server without contacting a model. The existing chat limits still apply. Use the returned numbers in later commands. In the following example the first saved item is a plan.

```text
/help
/review
/scenario 100000 | 60000 | 20000 | 5 | -2
/plan 1 | revenue | 120000 | Sales lead | 2025-06-30
/start 1 | 2025-04-01
/evaluate 1 | June sales | 4000 | 50
/plans
/close 1
```

Use dates that match your own data. In this example the original extract must end before April 2025. The follow-up project named June sales must have a later, fully covered month. Use identical business types, reporting fields, currency and exclusion rules. For monetary comparisons include an explicit currency. Confirm both projects refer to the same business, territory, accounting basis and coverage. BOBI cannot establish that from matching column names alone.

- /review lists the current summary, priorities and caveats. A priority can be a request to check the baseline when data is insufficient.
- /scenario takes sales, variable cost, allocated fixed cost, volume change percent and price change percent. Price and volume changes are limited to plus or minus 100%. The most recent scenario is exported. Use /clear-scenario to remove it.
- /plan takes priority number, measure, nonnegative target, responsible person and deadline. Supported measures are revenue, gross_profit, net_profit, customers, orders and rows where available. Use /remove ID and recreate a plan to replace it.
- /start records implementation. /evaluate takes plan ID, a unique reviewed project name, intervention cost and contribution percentage. The last input applies only to revenue. Use 0 for other measures. Revenue change times the assumed contribution rate less cost is a sensitivity. Gross profit change less cost assumes the implementation cost was excluded from cost of sales. Net profit already includes reported expenses. Check costs independently.
- The register records the latest complete comparison period, flags late observations and rejects changed overlapping baselines. A full period is inferred from date boundaries. Check for missing activity inside the period. A measured change alone does not establish the cause. Entries remain historical snapshots when a comparison project changes. Limits are 30 plans, 12 observations per plan and 36 periods of comparison history.
- /remember text, /memory, /edit ID | new text and /forget ID manage up to 30 project notes. Notes are separate from exports and model prompts. Keep sensitive personal information out of chat. Plan owners, results, comparison names and scenario details appear in general business reports.
- A new reviewed version retires old baselines. Use the general PDF, deck and Excel exports for business decisions. Native investigation reports remain separate.

## Required inputs

Use additive flows at a consistent grain. Input names below ignore spacing, underscores and case. Use matching cohorts and time windows. Ratios use sums of the paired columns. Supplied values must be valid across the extract. Unsupported measures are skipped or flagged.

| Measure | Numerator | Denominator |
|---|---|---|
| Renewal rate | renewedaccounts | accountsduerenewal |
| Recurring revenue retention | retainedmrr | openingmrr |
| Return rate | unitsreturned | unitssold |
| Order cancellation rate | cancelledorders | ordersplaced |
| Billable utilisation | billablehours | availablehours |
| Defect rate | defectiveunits | unitsproduced |
| On-time delivery | ontimedeliveries | deliveries |
| Room occupancy | occupiedroomnights | availableroomnights |
| Appointment no-show rate | noshowappointments | scheduledappointments |
| Course completion | completions | enrolments |
| Food cost share | foodcost | foodsales |
| Generation capacity utilisation | generatedmwh | availablemwh |
| Win rate | wonopportunities | closedopportunities |
| Paid circulation share | paidcopies | distributedcopies |
| Payment success | successfulpayments | attemptedpayments |

Use revenue, variable_cost, allocated_fixed_cost and units_sold for contribution and break-even, acquisition_spend and new_customers for acquisition cost, gross_profit and cogs for reconciliation, and opening_cash, cash_inflow, cash_outflow and closing_cash for row-level cash checks. Allocate fixed cost once. Do not repeat order totals across line items. These checks do not certify accounting statements.

## Forecast interpretation

The forecast compares last value, trailing mean, linear drift and seasonal repeat when enough history exists. It selects separately at each horizon using up to 24 expanding training windows. It reserves up to three final targets per horizon for evaluation. A simple last-value forecast fills horizons without training examples. Treat those as unvalidated. The headline error is one step ahead. Excel includes per-horizon errors, comparison errors, test counts and empirical bands where calibration permits. Even a lower test error can be chance on a short history. The summary provider selects cited findings and the adapter publishes verified wording. Free-form Ask and SQL still require human review.
