"""Module 6 extension of the existing review, provider, sandbox and audit workflow."""

from copy import deepcopy
from pydantic import Field, ValidationError
from ..errors import EngineError, Conflict
from ..store import _json, _now
from .service import AnalysisEngine as BaseEngine, digest, actor_name, parse, SYSTEM
from .contracts import Contract, Plan, Explanation
from .providers import default_provider
from .broad_contracts import BroadPlan, BroadDefinition
from . import broad_compute as compute
from .sandbox import execute_sql
from .sql import validate_sql
from .verify import check, TOKEN

SHELLS = {
    "comparison": "Period A was {fact} and period B was {fact}. The absolute change was {fact} and the percentage change was {fact}.",
    "derived": "Computed {fact}: {fact}; numerator {fact}; denominator {fact}.",
    "ranking": "Ranked group {fact}: {fact}.",
    "series": "Time bucket {fact}: {fact}.",
    "distribution": "Distribution: mean {fact}; median {fact}; lower quartile {fact}; upper quartile {fact}.",
    "relationship": "Descriptive correlation {fact}, using {fact} paired rows; this does not establish causation.",
    "multiple": "Computed metric {fact}: {fact}.",
}


class QueryCode(Contract):
    key: str
    language: str = "sql"
    code: str = Field(min_length=1, max_length=24000)


class QueryBundle(Contract):
    queries: list[QueryCode] = Field(min_length=1, max_length=64)


def explain(explanation, facts, operation):
    rendered = []
    errors = []
    for c in explanation.claims:
        refs = TOKEN.findall(c.text)
        label = "CORRELATION" if operation == "relationship" else "FACT"
        if (
            c.label != label
            or TOKEN.sub("{fact}", c.text) != SHELLS[operation]
            or not refs
            or set(refs) != set(c.references)
            or any(r not in facts for r in refs)
        ):
            errors.append(
                "Use the reviewed sentence shape, claim label and executed fact references only."
            )
            continue
        # Semantic positions are bound, not merely numbers: a model cannot swap A/B or numerator/denominator.
        fields = {
            "comparison": ["value_a", "value_b", "absolute_change", "percentage_change"],
            "derived": ["method", "value", "numerator", "denominator"],
            "ranking": ["g0", "value"],
            "series": ["bucket", "value"],
            "distribution": ["mean", "median", "p25", "p75"],
            "relationship": ["correlation", "paired_n"],
            "multiple": ["metric", "value"],
        }[operation]
        if [r.split(".")[-1] for r in refs] != fields or len(
            {".".join(r.split(".")[:2]) for r in refs}
        ) != 1:
            errors.append("Explanation references have the wrong semantic roles.")
            continue
        rendered.append(
            {
                "label": label,
                "text": TOKEN.sub(
                    lambda m: "not defined" if facts[m[1]] is None else str(facts[m[1]]), c.text
                ),
                "references": c.references,
            }
        )
    return rendered if not errors else [], check(
        "number_match", not errors, {"failures": errors, "claims_checked": len(explanation.claims)}
    )


class AnalysisEngine(BaseEngine):
    def _snapshot(self, project, require_approved=True):
        values = list(super()._snapshot(project, require_approved))
        broad = [r for r in self._list(project, "broad_definition") if r["status"] == "confirmed"]
        if broad:
            values[6] = digest({"base": values[6], "broader_definitions": broad})
        return tuple(values)

    def definitions(self, project):
        with self.lock:
            return {
                **super().definitions(project),
                "broader": self._list(project, "broad_definition"),
            }

    def propose_broad_definition(self, project, spec, actor):
        with self.lock:
            actor = actor_name(actor)
            try:
                definition = BroadDefinition.model_validate(spec)
                _, tables, _, schemas, metrics, *_ = self._snapshot(project, False)
                if any(i not in metrics for i in definition.metric_ids):
                    raise EngineError(
                        "Confirm each base metric before proposing this analysis definition."
                    )
                compute.prepare(definition, tables, metrics)
            except (ValidationError, ValueError) as exc:
                raise EngineError(str(exc)) from exc
            record = self._put(
                "broad_definition",
                project,
                {
                    "spec": definition.model_dump(),
                    "status": "proposed",
                    "schemas": schemas,
                    "created_at": _now(),
                    "proposed_by": actor,
                    "periods_complete": compute.completeness(definition),
                },
            )
            self._log(
                project, "broader_definition_proposed", actor, {"definition_id": record["id"]}
            )
            return record

    def confirm_definition(self, record_id, actor, confirmed=False):
        with self.lock:
            record = self._get(record_id)
            if record["kind"] != "broad_definition":
                return super().confirm_definition(record_id, actor, confirmed)
            actor = actor_name(actor)
            if not confirmed or record["status"] != "proposed":
                raise EngineError("Review and explicitly confirm this analysis definition.")
            _, tables, _, schemas, metrics, *_ = self._snapshot(record["project_id"], False)
            if schemas != record["schemas"] or any(
                i not in metrics for i in record["spec"]["metric_ids"]
            ):
                raise Conflict("Schema or base definitions changed; propose again.")
            compute.prepare(BroadDefinition.model_validate(record["spec"]), tables, metrics)
            with self._transaction():
                for old in self._list(record["project_id"], "broad_definition"):
                    if (
                        old["status"] == "confirmed"
                        and old["spec"]["name"] == record["spec"]["name"]
                    ):
                        self._put(
                            "broad_definition",
                            record["project_id"],
                            {**old, "status": "superseded"},
                            old["id"],
                        )
                record.update(status="confirmed", confirmed_by=actor, confirmed_at=_now())
                record = self._put("broad_definition", record["project_id"], record, record_id)
                self._log(
                    record["project_id"],
                    "broader_definition_confirmed",
                    actor,
                    {"definition_id": record_id, "spec": record["spec"]},
                )
            return record

    def _context(self, project, tables, versions, definitions, joins):
        context = super()._context(project, tables, versions, definitions, joins)
        context["confirmed_broader_definitions"] = [
            r for r in self._list(project, "broad_definition") if r["status"] == "confirmed"
        ]
        context["broader_missing_definition_questions"] = [
            "Which confirmed metric definitions and units?",
            "Which date column and date format define the period?",
            "Which timezone and reviewer reference date?",
            "What exact start-inclusive/end-exclusive ranges does the relative phrase mean?",
            "Which week start or fiscal-year start?",
            "Do cancellations/refunds belong to the original period or the event period?",
        ]
        return context

    def _call(self, provider, model, phase, data, record):
        if model is Plan:
            model = BroadPlan
        if model is BroadPlan or record.get("module") == 6:
            extension = "\nFor broader analysis copy broad_definition_id, broad_spec, and periods_complete from one confirmed record. Do not add ordinary metric_id, filters, time_window or joins to broader plans. If no confirmed definition fits, return needs_definition and list specific reviewer questions in choices. Never infer calendar or business meanings. For Module 6 explanations, use the sentence shape provided in the request in place of the earlier shells. Use only FACT or descriptive CORRELATION and never make causal claims."
            sent = {
                "phase": phase,
                "messages": [
                    {"role": "system", "content": SYSTEM + extension},
                    {"role": "user", "content": _json({"phase": phase, "DATA": data})},
                ],
                "json_schema": model.model_json_schema(),
            }
            if len(_json(sent).encode()) > self.analysis_config.max_payload_bytes:
                raise EngineError("Provider context exceeds the configured privacy/payload limit.")
            record["provider_requests"].append(sent)
            self._put("question", record["project_id"], record, record["id"])
            result = parse(model, provider.complete(sent["messages"], sent["json_schema"]))
            if model is BroadPlan and not result.broad_definition_id and not result.broad_spec:
                if result.periods_complete:
                    raise EngineError(
                        "Period completeness requires a confirmed broader definition."
                    )
                return Plan.model_validate(
                    result.model_dump(
                        exclude={"broad_definition_id", "broad_spec", "periods_complete"}
                    )
                )
            return result
        return super()._call(provider, model, phase, data, record)

    def _prepare_broad(self, record, plan, tables, definitions):
        record["module"] = 6
        available = {
            r["id"]: r
            for r in self._list(record["project_id"], "broad_definition")
            if r["status"] == "confirmed"
        }
        definition = available.get(plan.broad_definition_id)
        if not definition:
            record.update(
                status="needs_definition",
                definition_questions=["Review and confirm a broader analysis definition first."],
            )
            return
        spec = BroadDefinition.model_validate(definition["spec"])
        if (
            not plan.broad_spec
            or plan.broad_spec.model_dump() != spec.model_dump()
            or plan.periods_complete != compute.completeness(spec)
        ):
            raise EngineError(
                "Plan differs from the confirmed periods, completeness, aggregation or grouping definition."
            )
        if any(i not in definitions for i in spec.metric_ids):
            raise Conflict("A base metric changed; reconfirm the broader definition.")
        metrics, _, queries = compute.prepare(spec, tables, definitions)
        if (
            plan.metric_id
            or plan.filters
            or plan.group_by
            or plan.time_window
            or plan.join_id
            or plan.tables != [metrics[0].table]
        ):
            raise EngineError(
                "Broader plans take tables, groups and filters only from their confirmed definitions."
            )
        record.update(
            status="needs_interpretation" if plan.choices else "awaiting_plan_approval",
            queries=queries,
            canonical_sql="\n\n".join(q["sql"] for q in queries),
            parameters={q["key"]: q["parameters"] for q in queries},
            definition_ids=[definition["id"]] + spec.metric_ids,
            definitions_used=[definition] + [definitions[i] for i in spec.metric_ids],
            plan_hash=digest(plan.model_dump()),
            interpretations={
                "date_column": spec.date_column,
                "date_format": spec.date_format,
                "timezone": spec.timezone,
                "reference_date": spec.reference_date,
                "event_policy": spec.event_policy,
                "periods": [
                    {**p.model_dump(), "used_end": compute.effective_end(p, spec)}
                    for p in spec.periods
                ],
                "periods_complete": compute.completeness(spec),
                "ratio_method": spec.ratio_method,
                "ties": spec.ties,
                "units_statement": spec.units_statement,
            },
        )

    def revise_plan(self, question_id, revised, actor, confirmed=False):
        with self.lock:
            r = self._get(question_id, "question")
            if r.get("module") != 6:
                return super().revise_plan(question_id, revised, actor, confirmed)
            actor = actor_name(actor)
            if not confirmed or r["status"] not in (
                "awaiting_plan_approval",
                "needs_interpretation",
            ):
                raise EngineError("Review the plan before submitting changes.")
            _, tables, _, _, defs, _, signature, approvals = self._snapshot(r["project_id"])
            if signature != r["signature"] or approvals:
                raise Conflict("Data or definitions changed; ask again.")
            try:
                plan = BroadPlan.model_validate(revised)
            except ValidationError as exc:
                raise EngineError("Invalid broader plan.") from exc
            if plan.status != "ready" or plan.choices:
                raise EngineError("Resolve all interpretation choices first.")
            self._prepare_broad(r, plan, tables, defs)
            r.setdefault("interpretation_decisions", []).append(
                {
                    "previous_plan": r["plan"],
                    "revised_plan": plan.model_dump(),
                    "actor": actor,
                    "recorded_at": _now(),
                }
            )
            r["plan"] = plan.model_dump()
            self._log(
                r["project_id"],
                "analysis_interpretation_reviewed",
                actor,
                {"record_id": question_id},
            )
            return self._put("question", r["project_id"], r, question_id)

    def _broad_pending(self, project, spec, metrics):
        pending = {}
        cols = list(
            dict.fromkeys(
                spec.group_by + spec.unit_columns + ([spec.date_column] if spec.date_column else [])
            )
        )
        # _pending's group_by only collects references here; it does not compile a query.
        for m in metrics:
            p = Plan(
                status="ready",
                tables=[m.table],
                interpretation="Confirmed broader analysis",
                group_by=[],
            )
            for finding in self._pending(project, p.model_copy(update={"group_by": cols}), m):
                pending[finding["id"]] = finding
        return list(pending.values())

    def _review_gates(self, project, spec, metrics, tables, pending):
        uncertain = [
            f
            for f in pending
            if f.get("check") == "unit_scale"
            or (
                f.get("check") == "mixed_formats"
                and f.get("pattern", {}).get("kind") == "currencies"
            )
        ]
        return [
            self._review_reference_checks(project, {metrics[0].table: tables[metrics[0].table]}),
            check(
                "unresolved_units",
                not uncertain,
                {
                    "findings": uncertain,
                    "question": "Resolve suspected mixed units or currencies before comparing.",
                },
                applicable=spec.operation in ("comparison", "derived", "series", "multiple"),
            ),
        ]

    def execute(self, question_id, actor, confirmed=False, provider=None):
        with self.lock:
            r = self._get(question_id, "question")
            if r.get("module") != 6:
                return super().execute(question_id, actor, confirmed, provider)
            actor = actor_name(actor)
            if not confirmed or r["status"] != "awaiting_plan_approval":
                raise EngineError("Review the shown plan and explicitly approve execution.")
            _, tables, versions, _, definitions, _, signature, approvals = self._snapshot(
                r["project_id"]
            )
            if signature != r["signature"] or approvals:
                raise Conflict("Data or definitions changed; ask again.")
            provider = provider or default_provider()
            plan = BroadPlan.model_validate(r["plan"])
            spec = plan.broad_spec
            r.update(result=[], claims=[], verification=[], chart=None, cache_used=False)
            try:
                self._prepare_broad(r, plan, tables, definitions)
                metrics, copied, queries = compute.prepare(spec, tables, definitions)
                if sum(len(t.rows) for t in copied.values()) > self.analysis_config.max_source_rows:
                    raise EngineError("Source row cap exceeded.")
                pending = self._broad_pending(r["project_id"], spec, metrics)
                r.update(unanswered_findings=pending, preliminary=bool(pending))
                gates = self._review_gates(r["project_id"], spec, metrics, tables, pending)
                r["verification"] += gates
                if any(c["status"] == "FAIL" for c in gates):
                    raise EngineError(
                        "Review the failed reconciliation or unit check before running this plan."
                    )
                key = digest(
                    {
                        "signature": signature,
                        "plan": r["plan"],
                        "config": self.analysis_config.model_dump(),
                        "implementation": self._implementation_digest(),
                        "review_gates": gates,
                    }
                )
                cached = next(
                    (
                        c
                        for c in self._list(r["project_id"], "question")
                        if c.get("cache_key") == key
                        and c.get("status") in ("verified", "preliminary")
                        and c.get("result_digest") == digest(c.get("result"))
                    ),
                    None,
                )
                if cached:
                    for field in (
                        "result",
                        "executed_queries",
                        "query_results",
                        "accounting",
                        "verification",
                        "claims",
                        "explanation_template",
                        "chart",
                        "confidence",
                        "undated",
                        "lineage",
                    ):
                        r[field] = deepcopy(cached.get(field))
                    r.update(cache_used=True, cached_from=cached["id"])
                    if r["chart"]:
                        r["chart"]["source_query_id"] = r["id"]
                else:
                    bundle = self._call(
                        provider,
                        QueryBundle,
                        "generate",
                        {
                            "plan": r["plan"],
                            "queries": queries,
                            "instruction": "Return every key and canonical SQL exactly, in the supplied order. SQL only.",
                        },
                        r,
                    )
                    if [(x.key, x.language) for x in bundle.queries] != [
                        (q["key"], "sql") for q in queries
                    ]:
                        raise EngineError(
                            "Generated query bundle is incomplete or changes the reviewed query order."
                        )
                    validated = [
                        validate_sql(x.code, q["sql"]) for x, q in zip(bundle.queries, queries)
                    ]
                    r["verification"].append(
                        check("code_validation", True, {"queries_checked": len(validated)})
                    )
                    expected, accounting = compute.independent_queries(
                        spec, metrics, copied, queries
                    )
                    actual = {}
                    executed = []
                    for sql, q in zip(validated, queries):
                        actual[q["key"]] = [
                            {
                                k: (str(v) if isinstance(v, (int, float)) else v)
                                for k, v in row.items()
                            }
                            for row in execute_sql(
                                copied, sql, q["parameters"], self.analysis_config
                            )
                        ]
                        executed.append(
                            {
                                "key": q["key"],
                                "language": "sql",
                                "code": sql,
                                "parameters": q["parameters"],
                            }
                        )
                    result = compute.presentation(spec, metrics, actual)
                    if (
                        len(result) > self.analysis_config.max_result_rows
                        or len(_json(result).encode()) > self.analysis_config.output_bytes
                    ):
                        raise EngineError("Result exceeds output limits.")
                    r.update(
                        result=result,
                        executed_queries=executed,
                        query_results=actual,
                        accounting=accounting,
                        lineage={k: v["lineage"] for k, v in accounting.items()},
                        undated={k: v for k, v in actual.items() if ":undated:total" in k},
                    )
                    r["verification"] += compute.verification(
                        spec,
                        metrics,
                        copied,
                        queries,
                        actual,
                        expected,
                        accounting,
                        result,
                        self.analysis_config.broad_minimum_sample,
                    )
                    if any(c["status"] == "FAIL" for c in r["verification"]):
                        raise EngineError(
                            "Verification failed; inspect the failed checks before using this result."
                        )
                    facts = {
                        f"result.{i}.{k}": v for i, row in enumerate(result) for k, v in row.items()
                    }
                    explanation = self._call(
                        provider,
                        Explanation,
                        "explain",
                        {
                            "verified_fact_references": [
                                path for path in facts if int(path.split(".")[1]) < 20
                            ],
                            "sentence_shape": SHELLS[spec.operation],
                            "claim_label": "CORRELATION"
                            if spec.operation == "relationship"
                            else "FACT",
                            "instruction": "Replace each {fact} with an executed {{result.index.field}} reference in the stated semantic order. No literal numbers or other prose.",
                        },
                        r,
                    )
                    r["explanation_template"] = explanation.model_dump()
                    r["claims"], matched = explain(explanation, facts, spec.operation)
                    r["verification"].append(matched)
                    if matched["status"] == "FAIL":
                        raise EngineError(
                            "Explanation failed the executed-fact and semantic-role check."
                        )
                    samples = next(c for c in r["verification"] if c["check"] == "sample_size")[
                        "evidence"
                    ]["samples"]
                    r["confidence"] = (
                        "low-confidence"
                        if any(s["confidence"] == "low-confidence" for s in samples)
                        else "descriptive"
                    )
                    r["chart"] = {
                        "source_query_id": r["id"],
                        "type": "line" if spec.operation == "series" else "bar",
                        "rows": result,
                        "x": "bucket" if spec.operation == "series" else "g0",
                        "y": "value",
                        "operation": spec.operation,
                    }
                r.update(
                    status="preliminary" if pending else "verified",
                    cache_key=key,
                    result_digest=digest(r["result"]),
                )
            except (EngineError, ValueError, ArithmeticError, KeyError) as exc:
                r.update(status="blocked", error=str(exc), result=[], claims=[], chart=None)
                if not any(c["status"] == "FAIL" for c in r["verification"]):
                    r["verification"].append(check("execution", False, {"error": str(exc)}))
            for name in (
                "code_validation",
                "recomputation",
                "comparison_ratio_recomputation",
                "reconciliation",
                "row_accounting",
                "period_alignment",
                "bucket_accounting",
                "denominator_safety",
                "small_base",
                "group_coverage",
                "units_currencies",
                "unresolved_units",
                "sample_size",
                "simpson_guard",
                "sanity",
                "known_figure",
                "known_figure_from_review",
                "join_safety",
                "number_match",
            ):
                if not any(c["check"] == name for c in r["verification"]):
                    r["verification"].append(
                        {
                            "check": name,
                            "status": "NOT_RUN",
                            "evidence": {"reason": "An earlier gate blocked execution."},
                        }
                    )
            r["completed_at"] = _now()
            self._put("question", r["project_id"], r, r["id"])
            self._log(
                r["project_id"],
                "analysis_completed",
                actor,
                {"record_id": r["id"], "status": r["status"], "module": 6},
                versions,
            )
            return r

    def analysis_audit(self, question_id):
        with self.lock:
            r = self._get(question_id, "question")
            if r.get("module") != 6:
                return super().analysis_audit(question_id)
            _, tables, _, _, defs, _, signature, _ = self._snapshot(r["project_id"], False)
            r["stale"] = signature != r["signature"]
            if not r["stale"] and r["status"] in ("verified", "preliminary"):
                spec = BroadDefinition.model_validate(r["plan"]["broad_spec"])
                metrics, _, _ = compute.prepare(spec, tables, defs)
                pending = self._broad_pending(r["project_id"], spec, metrics)
                gates = self._review_gates(r["project_id"], spec, metrics, tables, pending)
                gate_names = {c["check"] for c in gates}
                r["verification"] = [
                    c for c in r["verification"] if c["check"] not in gate_names
                ] + gates
                r.update(
                    unanswered_findings=pending,
                    preliminary=bool(pending),
                    status="preliminary" if pending else "verified",
                )
                if any(c["status"] == "FAIL" for c in gates):
                    r.update(
                        status="blocked",
                        result=[],
                        chart=None,
                        claims=[],
                        error="A newer review raised a unit or reconciliation issue.",
                    )
            r["definition_links"] = [
                "/api/analysis/definitions/" + i for i in r.get("definition_ids", [])
            ]
            return r

    def rerun(self, question_id, actor):
        with self.lock:
            r = self._get(question_id, "question")
            if r.get("module") != 6:
                return super().rerun(question_id, actor)
            actor = actor_name(actor)
            audit = self.analysis_audit(question_id)
            if audit["stale"]:
                raise Conflict("Stored query is stale; data or definitions changed.")
            if audit["status"] not in ("verified", "preliminary"):
                raise EngineError("Only verified computations can be rerun.")
            _, tables, versions, _, defs, _, _, approvals = self._snapshot(r["project_id"])
            if approvals:
                raise Conflict("Latest version needs approval.")
            spec = BroadDefinition.model_validate(r["plan"]["broad_spec"])
            metrics, copied, queries = compute.prepare(spec, tables, defs)
            actual = {}
            if len(r["executed_queries"]) != len(queries):
                raise EngineError("Stored code bundle is incomplete.")
            for stored, q in zip(r["executed_queries"], queries):
                if stored["key"] != q["key"] or stored["parameters"] != q["parameters"]:
                    raise EngineError("Stored query parameters changed.")
                sql = validate_sql(stored["code"], q["sql"])
                actual[q["key"]] = [
                    {k: (str(v) if isinstance(v, (int, float)) else v) for k, v in row.items()}
                    for row in execute_sql(copied, sql, q["parameters"], self.analysis_config)
                ]
            expected, accounting = compute.independent_queries(spec, metrics, copied, queries)
            result = compute.presentation(spec, metrics, actual)
            checks = compute.verification(
                spec,
                metrics,
                copied,
                queries,
                actual,
                expected,
                accounting,
                result,
                self.analysis_config.broad_minimum_sample,
            )
            checks += self._review_gates(
                r["project_id"], spec, metrics, tables, audit["unanswered_findings"]
            )
            facts = {f"result.{i}.{k}": v for i, row in enumerate(result) for k, v in row.items()}
            _, numbers = explain(
                Explanation.model_validate(r["explanation_template"]), facts, spec.operation
            )
            checks.append(numbers)
            identical = digest(result) == r["result_digest"] and not any(
                c["status"] == "FAIL" for c in checks
            )
            replay = self._put(
                "replay",
                r["project_id"],
                {
                    "source_query_id": question_id,
                    "identical_result": identical,
                    "result": result,
                    "verification": checks,
                    "actor": actor,
                    "created_at": _now(),
                    "versions": versions,
                    "preliminary": audit.get("preliminary", True),
                    "status": audit["status"] if identical else "blocked",
                    "data_changes": 0,
                },
            )
            self._log(
                r["project_id"],
                "analysis_replayed",
                actor,
                {"replay_id": replay["id"], "identical_result": identical},
            )
            return replay
