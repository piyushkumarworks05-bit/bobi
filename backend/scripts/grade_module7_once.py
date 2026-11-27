"""Grade independent Module 7 scenarios once after code freeze. No grading imports in the app."""

import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analyst_engine.analysis import AnalysisEngine, FakeProvider  # noqa: E402
from analyst_engine.analysis.broad_service import SHELLS  # noqa: E402
from analyst_engine.analysis.investigation_compute import LMDI_METHOD  # noqa: E402
from analyst_engine.checks import CheckConfig  # noqa: E402
from analyst_engine.errors import EngineError  # noqa: E402
from analyst_engine.ingestion import ImportOptions  # noqa: E402


def run_case_steps(engine, record, case, reviewer):
    skipped = []
    for request in case["steps"]:
        phase = request["step"]
        if (
            record["stage"] == "data_quality"
            and record.get("step_results", {}).get("define", {}).get("status") == "blocked"
            and phase in ("decompose", "locate")
        ):
            skipped.append(phase)
            continue
        answers = case.get("fake_outputs", {})
        provider = FakeProvider([answers[phase]]) if phase in answers else None
        try:
            if phase in ("hypotheses", "present") and provider is None:
                raise ValueError(
                    "External grading steps that use a model need scripted FAKE output."
                )
            if phase == "context" and record["stage"] == phase:
                for annotation in case.get("annotations", []):
                    engine.investigation_annotation(record["id"], annotation, reviewer)
            record = engine.run_investigation_step(
                record["id"],
                phase,
                reviewer,
                acknowledge=request.get("acknowledge", False),
                override=request.get("override", False),
                provider=provider,
            )
        except EngineError as err:
            return record, skipped, {"step": phase, "stage": record["stage"], "message": str(err)}
        if record.get("step_error"):
            return (
                record,
                skipped,
                {
                    "step": phase,
                    "stage": record["stage"],
                    "message": record["step_error"],
                },
            )
    if skipped and "data_quality" not in record.get("step_results", {}):
        return (
            record,
            skipped,
            {
                "step": "data_quality",
                "stage": record["stage"],
                "message": "The script skipped blocked comparison steps without running data-quality review.",
            },
        )
    return record, skipped, None


def driver_matches(key, actual, expected, method):
    actual, expected = Fraction(actual), Fraction(expected)
    if method == LMDI_METHOD and key in ("orders", "aov"):
        return abs(actual - expected) <= Fraction("1e-30") * max(1, abs(expected))
    return actual == expected


def graded_case(bank, case, engine):
    source = (bank / case["file"]).resolve()
    if bank not in source.parents:
        raise ValueError("Scenario file escapes the external directory.")
    reviewer = "External reviewer"
    dataset = engine.ingest(
        source.read_bytes(), source.name, ImportOptions(**case.get("import_options", {}))
    )["datasets"][case.get("table_index", 0)]
    dataset_id, version = dataset["dataset_id"], dataset["version_id"]
    before = engine.read_table(dataset_id).rows
    project = engine.create_project("External investigation grading", {"t0": dataset_id}, reviewer)[
        "id"
    ]
    engine.approve_analysis_version(project, "t0", version, reviewer, True)
    definitions = {}
    for key, spec in case["metrics"].items():
        proposed = engine.propose_definition(project, spec, reviewer)
        definitions[key] = engine.confirm_definition(proposed["id"], reviewer, True)["id"]
    spec = {**case["comparison"], "metric_ids": [definitions["target"]], "operation": "comparison"}
    d = engine.propose_broad_definition(project, spec, reviewer)
    d = engine.confirm_definition(d["id"], reviewer, True)
    engine.checks(dataset_id, CheckConfig(**case.get("checks", {})))
    broad = {
        "status": "ready",
        "tables": ["t0"],
        "interpretation": "Use the external reviewer comparison.",
        "broad_definition_id": d["id"],
        "broad_spec": d["spec"],
        "periods_complete": d["periods_complete"],
    }
    question = engine.ask(project, "Compare the approved periods.", reviewer, FakeProvider([broad]))
    queries = {"queries": [{"key": q["key"], "code": q["sql"]} for q in question["queries"]]}
    refs = [
        "result.0." + key for key in ("value_a", "value_b", "absolute_change", "percentage_change")
    ]
    text = SHELLS["comparison"]
    for ref in refs:
        text = text.replace("{fact}", "{{" + ref + "}}", 1)
    engine.execute(
        question["id"],
        reviewer,
        True,
        FakeProvider([queries, {"claims": [{"label": "FACT", "text": text, "references": refs}]}]),
    )
    plan = dict(case["plan"])
    for field in ("quantity_metric", "orders_metric"):
        if plan.get(field):
            plan[field] = definitions[plan[field]]
    for factor in plan.get("factors", []):
        for field in ("numerator", "denominator"):
            if factor.get(field) and factor[field] != "target":
                factor[field] = definitions[factor[field]]
    r = engine.start_investigation(question["id"], plan, reviewer)
    r, skipped, step_failure = run_case_steps(engine, r, case, reviewer)
    results = r["step_results"]
    decomposition = results.get("decompose", {})
    drivers = {d["id"]: d["contribution"] for d in decomposition.get("drivers", [])}
    hypotheses = results.get("hypotheses", {}).get("ranked", [])
    actual = {
        "stage": r["stage"],
        "change": results.get("define", {}).get("change"),
        "drivers": drivers,
        "ranked_first": hypotheses[0]["id"] if hypotheses else None,
        "robustness": hypotheses[0]["robustness"]["label"] if hypotheses else None,
        "noise": results.get("define", {}).get("noise", {}).get("verdict"),
        "artifact_first": results.get("data_quality", {}).get("data_artifact_priority"),
        "residual": results.get("decompose", {}).get("residual"),
        "method": decomposition.get("method"),
    }
    expected = case["expected"]
    comparisons = {}
    for key, value in expected.items():
        if key == "drivers":
            comparisons[key] = all(
                k in drivers and driver_matches(k, drivers[k], v, actual["method"])
                for k, v in value.items()
            )
        elif key in ("change", "residual") and value is not None and actual[key] is not None:
            comparisons[key] = Fraction(value) == Fraction(actual[key])
        else:
            comparisons[key] = actual.get(key) == value
    stable = (
        engine.read_table(dataset_id).rows == before
        and engine.report(dataset_id)["version_id"] == version
    )
    return {
        "name": case["name"],
        "passed": not step_failure and bool(comparisons) and all(comparisons.values()) and stable,
        "expected": expected,
        "actual": actual,
        "matched": comparisons,
        "source_unchanged": stable,
        "skipped_blocked_steps": skipped,
        "step_failure": step_failure,
    }


def main():
    target = ROOT / "docs" / "module7-external-validation.json"
    configured = os.environ.get("ANALYST_GRADING_BANK")
    if not configured:
        status = {
            "status": "SKIPPED",
            "reason": "ANALYST_GRADING_BANK is unset. No external bank was opened.",
        }
    else:
        bank = Path(configured).resolve()
        if not bank.is_dir() or bank == ROOT or ROOT in bank.parents:
            raise ValueError("Set the bank to a directory outside this repository.")
        manifest = bank / "module7_scenarios.json"
        if not manifest.is_file():
            raise ValueError("The external bank has no module7_scenarios.json.")
        paths = sorted(
            p for p in (ROOT / "analyst_engine").rglob("*") if p.suffix in (".py", ".js", ".html")
        )
        frozen = hashlib.sha256(b"".join(p.read_bytes() for p in paths)).hexdigest()
        with (bank / ".module7-grading-started").open("x") as lock:
            lock.write(frozen + "\n")
        outcomes = []
        for case in json.loads(manifest.read_text())["scenarios"]:
            with TemporaryDirectory(prefix="external-module7-") as work:
                engine = AnalysisEngine(work)
                try:
                    outcomes.append(graded_case(bank, case, engine))
                except (ValueError, KeyError, TypeError) as err:
                    outcomes.append({"name": case.get("name"), "passed": False, "error": str(err)})
                finally:
                    engine.close()
        status = {
            "status": "PASS" if outcomes and all(x["passed"] for x in outcomes) else "FAIL",
            "source_sha256": frozen,
            "scenarios": outcomes,
            "tuned_after_grading": False,
        }
    target.write_text(json.dumps(status, indent=2) + "\n")
    print(status["status"])
    return int(status["status"] == "FAIL")


if __name__ == "__main__":
    raise SystemExit(main())
