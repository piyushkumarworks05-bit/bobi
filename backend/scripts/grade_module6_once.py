"""One external grading pass after freeze. The bank is never imported into runtime code.

ANALYST_GRADING_BANK/module6_questions.json: {"questions": [{"id", "type", "file",
"options": {...}, "question", "metrics": [...], "spec": {...}, "expected_rows": [...] }]}
metric_ids in spec are symbolic metric0, metric1, ... and replaced only with confirmed IDs.
Use expected_status or expected_failed_check for clarification/blocked cases. Plan overrides
and scripted_explanation can inject deliberately wrong proposals. See docs/MODULE6.md.
"""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from decimal import Decimal, InvalidOperation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analyst_engine.analysis import AnalysisEngine, FakeProvider  # noqa: E402
from analyst_engine.analysis.contracts import AnalysisConfig  # noqa: E402
from analyst_engine.analysis.broad_service import SHELLS  # noqa: E402
from analyst_engine.ingestion import ImportOptions  # noqa: E402


def equal(a, b):
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if a == b:
        return True
    if a is None or b is None or isinstance(a, bool) or isinstance(b, bool):
        return False
    try:
        return abs(Decimal(str(a)) - Decimal(str(b))) <= max(
            Decimal("1e-10"), abs(Decimal(str(b))) * Decimal("1e-10")
        )
    except InvalidOperation:
        return False


def explanation(operation):
    fields = {
        "comparison": ["value_a", "value_b", "absolute_change", "percentage_change"],
        "derived": ["method", "value", "numerator", "denominator"],
        "ranking": ["g0", "value"],
        "series": ["bucket", "value"],
        "distribution": ["mean", "median", "p25", "p75"],
        "relationship": ["correlation", "paired_n"],
        "multiple": ["metric", "value"],
    }[operation]
    text = SHELLS[operation]
    for f in fields:
        text = text.replace("{fact}", "{{result.0." + f + "}}", 1)
    return {
        "claims": [
            {
                "label": "CORRELATION" if operation == "relationship" else "FACT",
                "text": text,
                "references": ["result.0." + f for f in fields],
            }
        ]
    }


def main():
    value = os.environ.get("ANALYST_GRADING_BANK")
    target = ROOT / "docs/module6-external-validation.json"
    if not value:
        report = {
            "status": "SKIPPED",
            "reason": "ANALYST_GRADING_BANK is unset. No external bank was opened.",
            "by_question_type": {},
            "tuned_after_grading": False,
        }
        target.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report))
        return 0
    bank = Path(value).resolve()
    if bank == ROOT or ROOT in bank.parents:
        raise SystemExit("The grading bank must be outside the repository.")
    # A persistent outside-repo lock is created before opening any grading data.
    marker = bank / ".module6-grading-run.lock"
    runtime = hashlib.sha256(
        b"".join(p.read_bytes() for p in sorted((ROOT / "analyst_engine").rglob("*.py")))
    ).hexdigest()
    with marker.open("x") as f:
        f.write(json.dumps({"runtime_sha256": runtime, "one_shot": True}))
    manifest = bank / "module6_questions.json"
    if not manifest.exists():
        report = {
            "status": "NOT_EVALUABLE",
            "reason": "No module6_questions.json contract was supplied. Raw files alone do not establish questions and verified definitions.",
            "one_shot_consumed": True,
            "by_question_type": {},
            "tuned_after_grading": False,
        }
    else:
        cases = json.loads(manifest.read_text())["questions"]
        results = []
        for case in cases:
            if not any(
                k in case for k in ("expected_rows", "expected_status", "expected_failed_check")
            ):
                raise ValueError("Each case needs an independent expected outcome.")
            path = (bank / case["file"]).resolve()
            if bank not in path.parents:
                raise ValueError("File escapes the external bank.")
            with tempfile.TemporaryDirectory(prefix="external-module6-") as state:
                e = AnalysisEngine(state, AnalysisConfig(**case.get("config", {})))
                try:
                    ds = e.ingest(
                        path.read_bytes(), path.name, ImportOptions(**case.get("options", {}))
                    )["datasets"][case.get("table_index", 0)]
                    p = e.create_project(
                        "External grading", {"t0": ds["dataset_id"]}, "External reviewer"
                    )["id"]
                    e.approve_analysis_version(p, "t0", ds["version_id"], "External reviewer", True)
                    ids = []
                    for spec in case.get("metrics", []):
                        m = e.propose_definition(p, spec, "External reviewer")
                        ids.append(e.confirm_definition(m["id"], "External reviewer", True)["id"])
                    plan = {
                        "status": "needs_definition",
                        "interpretation": "A confirmed definition is required.",
                    }
                    if case.get("spec"):
                        spec = case["spec"]
                        mapping = {f"metric{i}": v for i, v in enumerate(ids)}
                        d = e.propose_broad_definition(
                            p,
                            {**spec, "metric_ids": [mapping[x] for x in spec["metric_ids"]]},
                            "External reviewer",
                        )
                        d = e.confirm_definition(d["id"], "External reviewer", True)
                        plan = {
                            "status": "ready",
                            "tables": ["t0"],
                            "interpretation": "Use the external reviewer definition.",
                            "broad_definition_id": d["id"],
                            "broad_spec": d["spec"],
                            "periods_complete": d["periods_complete"],
                        }
                    plan.update(case.get("plan_overrides", {}))
                    before = json.dumps(e.read_table(ds["dataset_id"]).rows, sort_keys=True)
                    version = e.report(ds["dataset_id"])["version_id"]
                    q = e.ask(p, case["question"], "External reviewer", FakeProvider([plan]))
                    if q["status"] == "awaiting_plan_approval":
                        bundle = {
                            "queries": [{"key": x["key"], "code": x["sql"]} for x in q["queries"]]
                        }
                        q = e.execute(
                            q["id"],
                            "External reviewer",
                            True,
                            FakeProvider(
                                [
                                    case.get("scripted_code", bundle),
                                    case.get(
                                        "scripted_explanation",
                                        explanation(plan["broad_spec"]["operation"]),
                                    ),
                                ]
                            ),
                        )
                    # Expectations are consulted only after execution/clarification returns.
                    matched = case.get("expected_status", q["status"]) == q["status"]
                    if "expected_rows" in case:
                        matched = (
                            matched
                            and q["status"] in ("verified", "preliminary")
                            and equal(q.get("result", []), case["expected_rows"])
                        )
                    if "expected_failed_check" in case:
                        matched = matched and any(
                            x["check"] == case["expected_failed_check"] and x["status"] == "FAIL"
                            for x in q.get("verification", [])
                        )
                    unchanged = (
                        before == json.dumps(e.read_table(ds["dataset_id"]).rows, sort_keys=True)
                        and version == e.report(ds["dataset_id"])["version_id"]
                    )
                    results.append(
                        {
                            "id": case["id"],
                            "type": case["type"],
                            "pass": bool(matched and unchanged),
                            "status": q["status"],
                            "data_unchanged": unchanged,
                            "definitions_asked": q["status"] == "needs_definition",
                            "low_confidence": q.get("confidence") == "low-confidence",
                            "verification": [
                                {k: x[k] for k in ("check", "status")}
                                for x in q.get("verification", [])
                            ],
                        }
                    )
                except Exception as exc:
                    results.append(
                        {"id": case["id"], "type": case["type"], "pass": False, "error": str(exc)}
                    )
                finally:
                    e.close()
        report = {
            "status": "COMPLETED",
            "runtime_sha256": runtime,
            "questions": results,
            "by_question_type": {
                t: {
                    "passed": sum(r["pass"] for r in results if r["type"] == t),
                    "total": sum(r["type"] == t for r in results),
                }
                for t in sorted({r["type"] for r in results})
            },
            "tuned_after_grading": False,
        }
    target.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "questions"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
