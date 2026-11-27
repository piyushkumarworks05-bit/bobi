# Module 4 validation report

Validated 12 November 2026. **121 tests passed; 11 external-bank legacy tests explicitly skipped** because the normal test run had no grading environment variable. There were zero failures/errors and two third-party dependency deprecation warnings. Runtime: 11.239 seconds. See `test-results.xml` for names and outcomes.

The six original core module files are byte-for-byte unchanged; `core-preservation.json` records the before/after hashes. API/CLI imports and the review page were extended. New check/service code is in `checks.py` and `review.py`.

## Development-bank metrics

Ten independent synthetic files, with annotations planted before scoring. **34/34 planted question patterns found, 34/34 emitted questions matched annotations.** All nine checks meet the requested ≥95% development recall. These small-corpus percentages are not confidence bounds or generalization guarantees.

Metric unit: one check/column/pattern annotation, with all listed planted r-IDs required for a match. A neutral question about a genuine but unusual event is a true finding, not a claimed data error. Precision therefore measures appropriateness of questions under these annotations, not the percentage of rows ultimately proven erroneous.

| Check | Planted patterns found | Recall | Precision |
| --- | ---: | ---: | ---: |
| outliers | 8/8 | 100% | 8/8 (100%) |
| unit_scale | 2/2 | 100% | 2/2 (100%) |
| range_plausibility | 5/5 | 100% | 5/5 (100%) |
| mixed_formats | 4/4 | 100% | 4/4 (100%) |
| duplicates | 4/4 | 100% | 4/4 (100%) |
| category_variants | 4/4 | 100% | 4/4 (100%) |
| internal_patterns | 4/4 | 100% | 4/4 (100%) |
| missing_values | 2/2 | 100% | 2/2 (100%) |
| reconciliation | 1/1 | 100% | 1/1 (100%) |

| Development file | Questions asked | Held back | Unrequested data changes |
| --- | ---: | ---: | ---: |
| odd_values.csv | 9 | 0 | 0 |
| scaled_readings.csv | 2 | 0 | 0 |
| format_samples.csv | 4 | 0 | 0 |
| event_retries.csv | 3 | 0 | 0 |
| category_labels.csv | 3 | 0 | 0 |
| internal_missing.csv | 4 | 0 | 0 |
| reconcile_cases.csv | 5 | 0 | 0 |
| clean_orders.csv | 0 | 0 | 0 |
| clean_ledger.json | 0 | 0 | 0 |
| hostile_legitimate.csv | 4 | 0 | 0 |

Both clean files produced zero questions. The hostile file includes a genuine large order, a genuine tiny amount, real weekend spikes and a legitimate repeated record. The detector asks about them, provides a keep option, defaults to pending review, and never changes them.

## External bank — one frozen run

The runtime was frozen before any Module 4 development read of the external grading bank. The one-shot grader ran all detections before reading annotations. The source hashes in `external-validation.json` still match the final runtime, proving no post-grading tuning. The grading files remain outside the repository and deliverable.

**14/14 mapped annotation families detected.** This is family-level detection, not complete business-answer accuracy or semantic-alias completeness. Where identifiers were supplied, all annotated rows were required to declare detection. The key has no exhaustive labels for every emitted finding, so external precision is **N/A** for every check. Extra questions cannot honestly be classified true/false from that inventory alone.

Reference date: 2026-11-12. No expected answer-key total was supplied to reconciliation; it is explicitly not applicable in this run. Reconciliation is tested in the independent development bank instead.

| Check | Mapped families found | Family recall | Precision | Emitted questions |
| --- | ---: | ---: | ---: | ---: |
| outliers | 1/1 | 100% | N/A | 6 |
| unit_scale | 1/1 | 100% | N/A | 2 |
| range_plausibility | 1/1 | 100% | N/A | 1 |
| mixed_formats | 2/2 | 100% | N/A | 2 |
| duplicates | 2/2 | 100% | N/A | 2 |
| category_variants | 3/3 | 100% | N/A | 3 |
| internal_patterns | 2/2 | 100% | N/A | 2 |
| missing_values | 2/2 | 100% | N/A | 4 |
| reconciliation | N/A | N/A | N/A | 0 |

| External file | Questions shown | Total questions | Held back | Unrequested data changes |
| --- | ---: | ---: | ---: | ---: |
| ecommerce_orders_messy.csv | 10 | 10 | 0 | 0 |
| fintech_transactions_messy.csv | 7 | 7 | 0 | 0 |
| travel_bookings_messy.json | 5 | 5 | 0 | 0 |

| External file | Annotation with explicit identifiers | Annotated row coverage |
| --- | --- | ---: |
| ecommerce_orders_messy.csv | exact_duplicate_rows | 30/30 |
| ecommerce_orders_messy.csv | outlier_typo | 1/1 |
| fintech_transactions_messy.csv | amounts_in_paise | 16/16 |
| travel_bookings_messy.json | missing_currency | 4/4 |

Row coverage above counts physical rows whose cells match an annotated identifier. The grading inventory does not formally declare primary-key columns, so a reference-ID cell can also match; this is not a unique-ID count or a guarantee of complete semantic coverage. Inspect the machine-readable topic records when auditing this measurement.

Additional bank expectations outside the A–I check taxonomy are reported without pretending they passed:

- ecommerce_orders_messy.csv: none.
- fintech_transactions_messy.csv: reversals, pending_status.
- travel_bookings_messy.json: month_definition, nested_json, partial_refunds.

Those include business definitions/status treatment and nested-item analysis. The module does not decide reversal accounting, pending activity, revenue month, refund policy or booking/item aggregation. These require explicit reviewer definitions and later analysis functionality. Semantic city aliases beyond text similarity also require manual confirmation; a category-family hit is not proof of complete alias coverage.

## Per-check limits

| Check | Known limits |
| --- | --- |
| outliers | At least 5 strict numeric cells. Median/MAD with an outer-IQR check and a configurable 2.5× exposure threshold; ≥20× positives are separated as extreme. A heavy-tailed distribution or a real promotion may legitimately trigger questions. Negative and zero medians make multiplicative interpretation weak; undefined median multiples are null, never fabricated. |
| unit_scale | At least 6 positive cells, ≥3 in the lower group and ≥2 in the higher group. Candidate median ratios near 10/100/1000 (log tolerance 0.13), evidence of a gap or paired-value support and ≥25% robust log-loss improvement. At most roughly 96 split locations are inspected for large inputs. Overlapping denominations, continuous bands and several interleaved populations can be missed or confused with genuine tiers. No denomination is established by the detector. |
| range_plausibility | Label-derived roles are hypotheses. Default percent bounds are 0–100; use the explicit ratio role for 0–1. Returns and free items can be valid. Default future/past windows are 30/3650 days around a reviewer-set date (server today when omitted). Timestamps normalize to UTC; business timezones are not inferred. Ambiguous dates are not declared out of range unless every supported interpretation violates the threshold. |
| mixed_formats | Slash dates and ISO dates/timestamps are covered. Candidate numeric parsing supports dot/comma decimal marks, Western 3-digit thousands groups and valid space groups. Indian grouping and other locales need explicit source mappings. Currency symbols are ambiguous and no rate is fetched. A mapping can cover only part of a mixed column; inspect the exact replacements. Source JSON type differences are column-level evidence, not reconstructed per-cell original types. |
| duplicates | Exact equality includes all raw cells, so otherwise identical events with different IDs are not exact duplicates. Near-event keys/time columns are explicit or disclosed label-based candidates; inappropriate keys or absent/unparseable timestamps limit recall. Groups are bounded by their first timestamp, not transitive adjacent gaps. Retry/status semantics remain undecided; no status is automatically counted or discarded. |
| category_variants | Case/space normalization, SequenceMatcher similarity (default 0.84), prefix abbreviations and initialisms are hypotheses. Numeric/date/identifier/structured fields are excluded from spelling comparisons. Pairwise work is bounded to 200 distinct values per column by default; high-cardinality columns are explicitly listed in diagnostics. Semantic aliases requiring world knowledge, transliteration and chained similarity groups need manual verification. A family hit in the external inventory is not proof every alias was grouped correctly. |
| internal_patterns | Generic prefix/domain/phone/concentration heuristics can match genuine data. Concentration needs ≥3 distinct identifiers, ≥5 rows for a value, >5× the median identifier frequency and ≥20% of rows. Name hints are English-centric; explicit roles help unusual schemas. A phone number with a repeated last 7 digits is only suspicious, including with a country prefix. |
| missing_values | All observed null/blank groups are asked about, including columns without a clear mode. The observed mode is evidence, never an imputation rule. Zero, unknown and not-applicable are recorded separately as interpretations. Not-applicable/unknown keep the missing cell rather than silently inserting a category token. |
| reconciliation | Requires a reviewer-supplied exact figure, column and explicit interpretation; optional row IDs define scope. It does not infer March, revenue, successful transactions, refunds or exchange rates. Totals include strict numeric raw cells only, with coverage shown. Candidate test-row exclusion, higher-cluster scaling and exact-duplicate exclusion are evaluated separately and ranked by absolute-gap reduction; combinations are not exhaustively searched. Closing a gap is not causation. |

## State, traceability and zero-change evidence

- Pure detector tests and every development-bank case compare all raw table data before/after; zero changes.
- Recording an answer compares original bytes, current version, full working rows and version count; zero changes until an explicitly approved Module 3 decision.
- Pending senior referrals, rejected previews, held-back questions and stale runs keep results pending.
- Answers persist with reviewer, UTC timestamp and reuse provenance across restart. Reused answers are visibly suggested for confirmation; source-specific correction values are never reused.
- A revised answer supersedes its previous unapproved proposal. A simulated storage failure rolls back answer, proposal and audit metadata together.
- Every check has a completion/applicability record. Insufficient samples, unparsed timestamps, structured columns, numeric coverage and bounded category comparisons are disclosed; no check silently disappears.
- Effects and evidence use code-computed decimal strings; statistical logs/similarity scores are approximate deterministic statistics, never financial totals from an LLM.
- The finding cache includes the detector source hash, so a detector upgrade cannot reuse an older cached run accidentally.
- Runtime boundary tests reject grading filenames/key references in the runtime and require `tests/holdout/` to be absent.
- Ruff checks passed. JavaScript syntax validation passed.

## Browser verification

The local Chrome page displayed grouped preliminary findings with raw r-IDs and conditional effects. A missing-value answer was first referred to a senior and remained pending. Choosing zero then created an exact one-row cleaning preview, retaining 4 rows and the amount sum 0.50. The original approval button stayed disabled until explicit confirmation; Module 4 itself applied nothing.

## Scope and remaining work

No LLM, code sandbox, joins, root-cause engine or insights layer was added. There is no public/multi-tenant deployment or authenticated identity; reviewer names are audit labels. The existing local file limits and single-process DuckDB constraints remain. Large-scale memory/latency testing, non-English role inference, full locale support and exhaustive false-positive annotation remain future validation work. Never interpret these small synthetic-corpus scores as a promise of 100% accuracy on arbitrary datasets.
