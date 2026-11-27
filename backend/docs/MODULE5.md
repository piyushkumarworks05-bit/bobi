# Module 5 — verified analysis

Module 5 extends `ReviewEngine` through `AnalysisEngine`. Modules 1–4 retain their ingestion,
profiling, pure cleaning, immutable versions, existing proposal approvals, findings and r-IDs.
The only preparation API change is wiring the subclass and registering additional routes.
The local application has no authentication and must remain on your machine.

## Start

Use the existing README installation commands, including `pip install -e '.[test]'`.
SQL/Python workers require **Linux with libseccomp.so.2**. On Windows use WSL2 or a Linux
container. Other platforms fail closed when a worker is requested; preparation still works.
No API key or network is required to run the complete automated test suite:

```bash
python -m pytest -q
python scripts/evaluate_module5_dev.py
analyst-engine --data-dir data serve --port 8000
```

For actual Gemini questions, set `GEMINI_API_KEY` in the server environment. `GEMINI_MODEL`
can override the default model. Do not paste keys into the question box or save them in
source control. Missing credentials produce an actionable, audited blocked request.
The real Gemini service was not exercised in this delivery; HTTP requests were mock tested.
The adapter uses Google's documented `generateContent` JSON-schema interface:
[Google API reference](https://ai.google.dev/api/generate-content) and
[structured-output reference](https://ai.google.dev/gemini-api/docs/structured-output).

## Reviewer flow

1. Import and clean with Modules 1–4. Open the analysis section below the review console.
2. Create a project with table aliases mapped to existing dataset IDs. Select more than one
   file when needed. Approve the **latest** version after reviewing its profile. An existing
   explicitly applied cleaning version also qualifies; ingestion alone never implies approval.
3. Propose and confirm named metric definitions. They contain the explanation, base table,
   measure column, aggregation, filters, owner and timestamps. Currency conversion additionally
   requires source/target currencies, a positive supplied rate, rate date and owner.
4. For multiple tables, propose and confirm key columns, join kind, expected cardinality and
   orphan policy. Join confirmation is not proof the keys are safe: each run checks them again.
5. Ask a question. The schema/profile/bounded sample and exact outbound messages are shown.
   A missing business definition prompts `needs_definition`; missing data produces
   `cannot_answer`. Every ready plan waits for explicit approval. Unresolved interpretation
   choices require a separately recorded reviewer plan revision before it can run.
6. Inspect code, parameters, filters, definitions, version IDs and verification outcomes.
   Failed verification blocks explanatory claims and charts. Executed diagnostic results remain
   visible with their failures. `NOT_RUN` identifies phases blocked by an earlier gate;
   `NOT_APPLICABLE` is explicit for absent joins/known figures or nonadditive reconciliation.
7. Unanswered relevant findings, including findings beyond the Module 4 display cap, make a
   successful computation **PRELIMINARY**. Internal-data/duplicate concerns affect row selection
   even if their identifier column is not in the metric. Missing review runs also remain preliminary.
8. Follow the query audit link to see contributing r-IDs by result group, excluded r-IDs with
   first-matching filter reasons, exact sent messages, provider/model, definitions and results.
   Replay re-executes stored code and revalidates, comparing an exact canonical result digest.

An `ask_senior` answer stays unresolved in Module 4 and therefore remains preliminary here.
Changing a definition supersedes its earlier revision and marks existing answers stale.
Changing any project data/schema or confirmed definitions invalidates its query cache.
Cached computations disclose their source record, retain the source query evidence and refresh
current pending findings. The cache additionally keys on implementation and resource settings.

## Supported analytical grammar and honest limits

- One confirmed metric per query: sum, count, mean, minimum or maximum. Up to three direct
  column grouping keys; explicit typed equality/inequality/null filters; ISO-date bounds.
  Supply two date predicates for a half-open time interval. Date interpretation/normalization
  belongs to the prior approved cleaning flow. No implicit fiscal/calendar definition.
- Up to two selected tables and one reviewed equality join per query. Projects may contain
  additional files. Many-to-one and one-to-one left/inner joins are supported. Right-key
  duplicates, fan-out, unexpected dropped rows or unapproved left orphans block execution.
  Right-side unused rows are reported as evidence. Many-to-many, cross joins and arbitrary
  CTEs are deliberately unsupported; they are rejected rather than silently approximated.
- SQL is parsed with SQLGlot. It must have the exact AST of the deterministic query compiled
  from the approved plan and metric. This restrictive allow-list excludes unsupported SQL,
  writes, paths, extensions, table functions, additional statements and model-added filters.
  It also rejects otherwise harmless equivalent rewrites. Generated Python, if explicitly
  enabled in settings, must pass its AST/capability gate and match the independent plan result.
- Decimal inputs are finite, bounded in size, with at most ten meaningful decimal places.
  No silent rounding: unsupported precision blocks the answer. SUM/count/min/max use exact
  comparisons. DuckDB AVG returns floating point; non-terminating or inexact means can fail
  exact independent Decimal comparison and are blocked. This is a reported limitation, not
  an automatic tolerance that could conceal an error.
- Explanation numbers are inserted from executed fact placeholders such as
  `{{result.0.value}}`. Numeric literals, Unicode numeric characters and common English number
  words are rejected in model-authored text. Only approved grammatical shells with executed
  placeholders can render; unrestricted prose is rejected, including spelled-out numbers in
  other languages. This is stricter than accepting matching literals. It does not attempt
  general natural-language theorem proving. Correlation claims require a computed statistic and are rejected by this
  aggregate-only implementation. Hypotheses retain their label. Causal FACT wording is blocked.
- Reviewer approval establishes the question's intended semantics. The engine cannot prove
  that an arbitrary English question was interpreted correctly. It verifies the approved plan,
  not an unreviewed natural-language intention. A wrongly approved business definition can
  produce a mathematically correct but commercially inappropriate answer.

## Privacy and provider contract

All providers implement `complete(messages, json_schema) -> text`.
`GeminiProvider` is default; `SecondProviderStub` proves the interchangeable contract and
fails clearly until configured; `FakeProvider` consumes a deterministic scripted queue.
No temperature/top-p/top-k setting is sent. Validation and exact cache keys control reuse.

Raw samples default to twenty rows, configurable from zero to one hundred. At least one row
is always omitted, even for a small table; singleton tables send no source sample. Zero sends
no sampled cell values. Profiles send types/counts, not unbounded distinct values, duplicates,
full row groups or individual cell lists. Schema names and values are quoted inside JSON
DATA as untrusted content; the trusted instructions never promote cell text to instructions.
Full source tables never enter the provider. Aggregate results may be sent for explanation,
bounded by the same payload cap. Local workers may read selected approved tables on this machine.

The exact messages and response schema are stored before each attempted outbound request,
including blocked/timeout requests. API keys are excluded. Applied cleaning operation metadata
is included; complete transformation diffs remain in the local preparation audit to avoid
shipping their potentially unbounded row values. The privacy audit shows the exact distinction.

Gemini uses explicit HTTP timeouts, a bounded backoff/retry count for rate limits/service
unavailability, a conservative UTF-8-byte input token bound and output token allowance.
Each attempt reserves its full token allowance before sending, because a timed-out attempt
may still have been billed. Optional cost budgets require reviewer-configured input/output
prices; prices are never fetched or guessed. Exhaustion blocks the request without data changes.
The adapter exposes actual usage metadata when returned. Environment/application-level
request scheduling, production quotas and live-provider availability are not established here.

## Sandbox boundary

A trusted parent constructs a temporary DuckDB containing only selected approved tables.
A disposable isolated Python process opens it read-only, with external access, automatic
extension installation/loading and disk spilling disabled. Configuration is then locked.
A Linux seccomp filter with `no_new_privs` and thread synchronization denies file opening,
network sockets, process execution/creation, destructive filesystem operations and selected
kernel escape capabilities across existing threads. Generated code runs after restrictions.
Original DuckDB connections, secrets and source paths never enter the worker.

Python is disabled by default. When enabled, only pandas, numpy, math, statistics and datetime
imports are allowed, with a narrow attribute allow-list, no introspection/dunders, dynamic
imports or filesystem/network helpers. Trusted libraries load before kernel restrictions.
The worker gets a private temporary working directory and sanitized environment.
Wall time, CPU time, address space, DuckDB memory, result rows, source rows, input bytes and
captured output are bounded. The parent kills the entire worker process group on overruns.
Default address-space cap is 768 MB, DuckDB memory is 128 MB, wall time is eight seconds and
CPU time four seconds. `MALLOC_ARENA_MAX=1` prevents glibc thread arenas consuming the virtual
address cap. These are per-query caps, not a multi-user admission controller.

This is a defense-in-depth local process boundary, not a VM, security certification or proof
against native-library/kernel vulnerabilities. Native Windows/macOS execution, adversarial
native-memory exploits, production load and multi-user isolation remain untested. Do not
expose this unauthenticated application publicly. User-generated analysis has no write API.

## Nested JSON expansion

Propose an expansion of an array-of-objects column. Its preview shows parent counts/totals
before and after, child count, and the fact that no parent measure columns are copied.
Approval imports a separate child table through Module 1, preserving the original parent and
its r-IDs. Child rows have their own existing-engine r-IDs and a `parent_row_id` column.
The explicit expansion approval/audit is separate from cleaning existing source rows.
The expansion supports scalar child fields. Recursively nested objects require another
explicit step; empty or scalar arrays do not silently become analytical rows.
Child-to-parent joins still need reviewed key definitions and row/cardinality verification.

## Verification coverage

| Check | Computed evidence | Limits |
|---|---|---|
| Plan/code | Confirmed definitions, aliases, exact SQL AST | Human still verifies intended question semantics |
| Re-computation | Independent Python Decimal row aggregation versus worker DuckDB/Python | Shared input data and declared definitions; AVG can fail exactness |
| Reconciliation | Approved profile total, scoped total, grand total and excluded source amount | Only sum/count are additive; not proof of business meaning |
| Known figure | Metric reference versus scoped total; existing Module 4 references independently recomputed in their explicit source-row/unit scope | Metric reference must describe the query scope/currency; original Module 4 scope is preserved, never silently reused as a filtered or converted total |
| Rows | In/filtered/out, reasons, group lineage, null measure rows | SQL-null measures do not contribute; their membership stays visible |
| Join safety | Both-side uniqueness/null counts, left/right orphans, fan-out and row counts | One equality join; no many-to-many support |
| Sanity | Empty/nonnumeric outputs; reviewer-declared nonnegative/percentage/share constraints | No invented domain plausibility rules |
| Sample size | Overall and each group's contributing rows versus configured minimum | Small groups are blocked until explicitly reviewed/configured |
| Number match | Executed fact references only; rejected numeric literals | Not full semantic verification of unrestricted prose |
| Replay/cache | Result digest, source/data/schema/definition/implementation signatures | Local audit store is not cryptographically signed against an administrator |

## API

All mutations retain `X-Review-Intent: local-review` and same-origin protection.

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/api/analysis/projects` | List/create a project, `{name,tables:{alias:dataset_id},actor}` |
| POST | `/api/analysis/projects/{id}/versions/approve` | `{table,version,actor,confirmed:true}` |
| GET | `/api/analysis/projects/{id}/definitions` | Metrics and join records |
| POST | `/api/analysis/projects/{id}/metrics` | Propose `{spec,actor}` using `Metric` contract |
| POST | `/api/analysis/projects/{id}/joins` | Propose `{spec,actor}` using `Join` contract |
| GET | `/api/analysis/definitions/{id}` | Definition, owner, confirmation and timestamp |
| POST | `/api/analysis/definitions/{id}/confirm` | `{actor,confirmed:true}` |
| POST | `/api/analysis/projects/{id}/ask` | `{question,actor}`; interpretation only |
| POST | `/api/analysis/questions/{id}/plan` | Explicit reviewer revision `{spec,actor}` |
| POST | `/api/analysis/questions/{id}/execute` | Approve shown plan with `{actor,confirmed:true}` |
| POST | `/api/analysis/questions/{id}/rerun` | Re-execute stored code with `{actor}` |
| GET | `/api/analysis/questions/{id}` | Full audit, exact provider payloads and current stale/pending status |
| POST | `/api/analysis/projects/{id}/expansions` | Preview `{table,column,actor}` |
| POST | `/api/analysis/expansions/{id}/approve` | `{alias,actor,confirmed:true}` |
| GET/POST | `/api/analysis/settings` | Full validated `AnalysisConfig` record; process-local settings |

## Independent external grading

`tests/holdout/` is absent. Development uses only `tests/dev_bank/module5/`; the existing
Module 4 bank is preserved. External tests skip clearly when `ANALYST_GRADING_BANK` is unset.
After freezing the runtime, invoke **once**:

```bash
ANALYST_GRADING_BANK=/outside/repository/bank python scripts/grade_module5_once.py
```

The outside directory supplies `module5_questions.json` with a `questions` list. Each record
has `id`, `type`, `question`, `files:{alias:{path,options?,table_index?}}`, explicit reviewer
`metric`/`join` records if applicable, and a structured `plan`. The runner injects generated
metric/join IDs. Include `expected_rows`, `expected_status` or `expected_failed_check`.
Optional `generated_sql` and `explanation` can plant attacks; optional `config` sets test limits.
Expected references are read only by this grading script after execution, never passed to the
provider or production engine. Paths must remain in the external directory. An exclusive
marker outside the repository prevents another grading run on that bank. No tuning afterward.
A legacy raw-file bank without Module 5 questions is reported as not evaluable; correct
business questions and expected answers cannot be invented from filenames.

The delivery's grading run was skipped because the environment variable is unset. No grading
files were opened. The optional live Gemini check was not run because the key is absent.
See `module5-validation.md`, `module5-dev-validation.json` and the full suite JUnit report.
