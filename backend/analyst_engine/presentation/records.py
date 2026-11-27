"""Metadata-only reads for the Module 8 adapter. Never call analysis_audit or _load here."""

import json

from ..analysis.service import digest
from ..errors import EngineError

EXPORT_SCHEMA_VERSION = 1
COMPARISON_CHECKS = frozenset({
    "code_validation", "recomputation", "comparison_ratio_recomputation", "reconciliation",
    "row_accounting", "period_alignment", "bucket_accounting", "denominator_safety", "small_base",
    "group_coverage", "units_currencies", "unresolved_units", "sample_size", "simpson_guard",
    "sanity", "known_figure", "known_figure_from_review", "join_safety", "number_match",
})
INVESTIGATION_CHECKS = frozenset({
    "module6_comparison", "exact_drivers", "exact_segments", "quality_reviewed",
    "hypotheses_validation", "overlap", "sensitivity", "explanation_validation",
})


def _metadata(engine, project):
    versions, columns = {}, {}
    for alias, dataset in project["tables"].items():
        version = engine._dataset(dataset)["current_version"]
        row = engine.db.execute(
            "SELECT metadata FROM versions WHERE id=? AND dataset_id=?", [version, dataset]
        ).fetchone()
        if row is None:
            raise EngineError("The current data-version metadata is unavailable.")
        versions[dataset] = version
        columns[alias] = json.loads(row[0])["columns"]

    def confirmed(kind):
        return [r for r in engine._list(project["id"], kind) if r["status"] == "confirmed"]

    base = digest({
        "versions": versions,
        "schemas": {alias: digest(fields) for alias, fields in columns.items()},
        "definitions": {r["id"]: r for r in confirmed("metric")},
        "joins": {r["id"]: r["spec"] for r in confirmed("join")},
    })
    broad = confirmed("broad_definition")
    return versions, digest({"base": base, "broader_definitions": broad}) if broad else base


def _review(engine, question, record, dataset):
    stored = record["open_findings"]
    current = engine.review_status(dataset)
    if not current.get("run_id"):
        # Open coverage is distinct from a verified absence of questions.
        return stored or [{
            "id": "review_not_run", "check": "review_not_run",
            "question": "Automated checks have not run on this version.",
        }], [], False

    run_id = current["run_id"]
    _, _, _, payload = engine._run(run_id)
    review = engine.finding_run(run_id)
    answered = {f["id"] for f in review["answered_findings"]}
    # Include held-back and non-metric questions on the investigation's source table.
    findings = [f for f in payload["all_findings"] if f["id"] not in answered]
    # Latest comparable gates are based on stored diagnostics, not a source-data query.
    spec = question["plan"]["broad_spec"]
    metrics = [r["spec"] for r in question["definitions_used"] if r["kind"] == "metric"]
    relevant = set(spec["unit_columns"] + spec["group_by"] + record["plan"]["dimensions"])
    relevant.add(spec["date_column"])
    if record["plan"].get("product_dimension"):
        relevant.add(record["plan"]["product_dimension"])
    wide = any(m["aggregate"] == "count" for m in metrics)
    for metric in metrics:
        relevant.update(f["column"] for f in metric["filters"])
        if metric["column"]:
            relevant.add(metric["table"] + "." + metric["column"])
    target_table = metrics[0]["table"]
    unit_failure = any(
        (wide or any(target_table + "." + c in relevant for c in f["affected_columns"]))
        and (
            f["check"] == "unit_scale"
            or f["check"] == "mixed_formats" and f["pattern"].get("kind") == "currencies"
        )
        for f in findings
    )
    known = payload["config"].get("known_figures", [])
    # A new known figure must have a stored verification against the same review run.
    checked_comparisons = [
        comparison
        for check in question["verification"]
        if check["check"] == "known_figure_from_review"
        for comparison in check["evidence"].get("comparisons", [])
    ]
    unchecked_figure = any(
        item.get("run_id") != run_id for item in checked_comparisons
    ) or bool(known and not checked_comparisons)
    gates = [{"check": "current_unit_review", "status": "FAIL"}] if unit_failure else []
    return findings, gates, unchecked_figure


def load_records(engine, investigation_id):
    """Read one consistent cut of the legacy Module 7 record and its stored dependencies."""
    with engine.lock:
        record = engine._get(investigation_id, "investigation")
        # Module 7's untagged, stored contract is the documented legacy input to v1.
        if type(record.get("export_schema_version", EXPORT_SCHEMA_VERSION)) is not int or (
            record.get("export_schema_version", EXPORT_SCHEMA_VERSION) != EXPORT_SCHEMA_VERSION
        ):
            raise EngineError("Unsupported investigation export schema version.")
        question = engine._get(record["source_query_id"], "question")
        project = engine._get(record["project_id"], "project")
        if question["project_id"] != project["id"] or question.get("module") != 6 or (
            question["plan"]["broad_spec"]["operation"] != "comparison"
        ):
            raise EngineError("The stored investigation must reference a Module 6 comparison.")
        metric_id = record["comparison"]["metric_definition_id"]
        metric = next(
            (r for r in question["definitions_used"] if r["id"] == metric_id), None
        )
        if metric is None:
            raise EngineError("The comparison's stored metric definition is unavailable.")
        table = project["tables"][metric["spec"]["table"]]
        versions, signature = _metadata(engine, project)
        stale = []
        if versions != record["versions"]:
            stale.append("The project's data versions changed.")
        if signature != record["source_signature"]:
            stale.append("The project's saved data, schema or confirmed definitions changed.")
        if (
            question["signature"] != record["source_signature"]
            or question["versions"] != record["versions"]
            or question["plan"]["broad_spec"]["periods"] != record["comparison"]["periods"]
            or question["plan_hash"] != digest(question["plan"])
            or question.get("result_digest") is not None
            and question["result_digest"] != digest(question["result"])
        ):
            stale.append("The stored comparison changed.")
        # Module 7 already saves the independent replay ID with the compare check.
        replay_id = next((c["evidence"].get("query_replay") for c in record["verification"]
                          if c["check"] == "module6_comparison"), None)
        comparison_result = question["result"]
        if replay_id:
            replay = engine._get(replay_id, "replay")
            comparison_result = replay["result"]
            if replay["source_query_id"] != question["id"] or (
                digest(replay["result"]) != question.get("result_digest")
            ):
                stale.append("The comparison differs from the stored verification replay.")
        findings, gates, unchecked_figure = _review(engine, question, record, table)
        # For a historical draft, use the recorded snapshot's findings plus the separately
        # identified current findings. Never invent answer effects for new findings.
        if not stale and unchecked_figure:
            stale.append("The reviewer reconciliation changed and needs a fresh verification.")
        checks = [
            {**c, "origin": "Stored comparison"} for c in question["verification"]
        ] + [
            {**c, "origin": "Stored investigation"} for c in record["verification"]
        ] + [
            {**c, "origin": "Source gate at investigation"} for c in record["source_failures"]
        ] + [{**c, "origin": "Current review"} for c in gates]
        audit = []
        for dataset in record["versions"]:
            events = engine.db.execute(
                "SELECT event_id,dataset_id,version_id,event,actor,recorded_at,details "
                "FROM audit WHERE dataset_id=? AND "
                "(json_extract_string(details, '$.investigation_id')=? OR "
                "json_extract_string(details, '$.record_id')=? OR "
                "json_extract_string(details, '$.replay_id')=?) ORDER BY recorded_at,event_id",
                [dataset, record["id"], question["id"], replay_id],
            ).fetchall()
            for event_id, ds, version, event, actor, at, details in events:
                if json.loads(details).get("project_id") == project["id"]:
                    audit.append({
                        "id": event_id, "dataset": ds, "version": version, "event": event,
                        "actor": actor, "at": at,
                    })
        audit.sort(key=lambda row: (row["at"], row["id"]))
        # Use pinned metadata for privacy decisions on stale records, too.
        pin = engine.db.execute(
            "SELECT metadata FROM versions WHERE id=? AND dataset_id=?",
            [record["versions"][table], table],
        ).fetchone()
        if not pin:
            raise EngineError("The pinned data-version metadata is unavailable.")
        columns = {f["id"]: f["name"] for f in json.loads(pin[0])["columns"]}
        return (record, question, metric, checks, findings, stale, replay_id, audit,
                columns, comparison_result)
