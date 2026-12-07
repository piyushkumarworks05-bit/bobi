# Quick start definitions

Defining every metric and join by hand was the slowest part of the flow. Quick start reads the
approved tables and **suggests** them. It is deterministic: no AI call, and no data leaves the
machine.

1. Create a project and open it.
2. Under **Quick start: suggest definitions for me**, press **Suggest definitions**.
3. Read the list. Each suggestion says what it does in plain words, how confident the engine is,
   and the evidence (counts, min/max, matched rows). Untick anything you don't want.
4. Tick the review boxes and press **Confirm selected definitions**. If the table versions are not
   yet approved, the first box approves them (same approval as the existing section).
5. Ask a question. The usual plan review, verification checks and audit still apply.

API: `GET /api/analysis/projects/{id}/quick-start` and
`POST /api/analysis/projects/{id}/quick-start/apply` with `{actor, confirmed: true, item_ids?,
approve_versions?}`. `confirmed` must be `true`; unknown ids are refused.

## What it suggests

- A **row count** per table and a **total** per numeric measure column (and an **average** for
  price-like columns).
- A **join** only when the right-hand key is unique and every left value matches. Partial matches
  are listed as "needs your decision" and are not pre-selected. A non-unique right key is never
  suggested, so totals cannot be multiplied.
- **Starter questions** built from the columns (totals, totals by a category, change by month).
  Month questions are skipped when the dates are ambiguous or mixed.

## What it will not guess

Filters (status, date ranges), currency, scaling or units, percentages, and identifier columns.
Those are listed under "Not suggested" with the reason. A suggested measure covers **all rows** in
the units stored in the file, and says so. Blank cells are excluded, not treated as zero.

## How it stays safe

Applying a suggestion calls the same propose-then-confirm path as a hand-written definition. The
confirming person is the one who pressed the button. Schema-drift checks, audit events (plus a
`quick_start_applied` event) and the verification gates all still run. Re-applying is harmless:
already-confirmed definitions are skipped.

## Limits

- Join suggestions rely on matching key names (`customer_id` in both tables, or
  `orders.customer_id` → `customers.id` when the table alias hints at the name). With the UI's
  generic aliases (`t0`, `t1`) only identical key names are matched.
- It suggests simple sums, counts and averages. Rates, ratios, and conditional metrics still need
  a hand-written definition.
- Confidence labels are heuristics from column names and data shape, not proof of meaning.
