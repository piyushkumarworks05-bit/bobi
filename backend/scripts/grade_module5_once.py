"""One-shot external question contract, evaluated only after freezing the implementation.

Set ANALYST_GRADING_BANK to an outside directory containing module5_questions.json.
See docs/MODULE5.md for the independent-bank manifest contract. No production code imports
this script or receives expected results. An exclusive external marker prevents a second run.
"""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analyst_engine.analysis import AnalysisEngine, FakeProvider  # noqa: E402
from analyst_engine.analysis.contracts import AnalysisConfig  # noqa: E402
from analyst_engine.analysis.verify import same  # noqa: E402
from analyst_engine.ingestion import ImportOptions  # noqa: E402


def main():
    value = os.getenv("ANALYST_GRADING_BANK")
    output = ROOT / "docs" / "module5-external-validation.json"
    if not value:
        report = {
            "status": "SKIPPED",
            "reason": "ANALYST_GRADING_BANK is unset. No external bank was opened.",
            "by_question_type": {},
            "tuned_after_grading": False,
        }
        output.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report))
        return 0
    bank = Path(value).resolve()
    if bank == ROOT or ROOT in bank.parents:
        raise SystemExit("The grading bank must stay outside the repository.")
    marker = Path(tempfile.gettempdir()) / (
        "analysis-module5-grade-" + hashlib.sha256(str(bank).encode()).hexdigest()[:24] + ".lock"
    )
    with marker.open("x") as f:
        f.write(
            json.dumps(
                {
                    "bank": str(bank),
                    "runtime_sha": hashlib.sha256(
                        b"".join(
                            p.read_bytes()
                            for p in sorted((ROOT / "analyst_engine" / "analysis").glob("*.py"))
                        )
                    ).hexdigest(),
                }
            )
        )
    manifest = bank / "module5_questions.json"
    if not manifest.is_file():
        report = {
            "status": "NOT_EVALUABLE",
            "reason": "No independent Module 5 question manifest was supplied. Existing raw files alone do not define business questions or correct answers.",
            "by_question_type": {},
            "one_shot_consumed": True,
            "tuned_after_grading": False,
        }
    else:
        questions = json.loads(manifest.read_text())["questions"]
        if not isinstance(questions, list) or any(
            not any(k in c for k in ("expected_rows", "expected_status", "expected_failed_check"))
            for c in questions
        ):
            raise SystemExit(
                "Every independent question must supply a reference outcome; no outcome is assumed."
            )
        results = []
        for case in questions:
            with tempfile.TemporaryDirectory(prefix="external-analysis-") as temporary:
                e = AnalysisEngine(temporary, AnalysisConfig(**case.get("config", {})))
                try:
                    selected = {}
                    for alias, source in case["files"].items():
                        path = (bank / source["path"]).resolve()
                        if bank not in path.parents:
                            raise ValueError("External file path escapes the bank.")
                        ds = e.ingest(
                            path.read_bytes(), path.name, ImportOptions(**source.get("options", {}))
                        )["datasets"][source.get("table_index", 0)]
                        selected[alias] = ds
                    p = e.create_project(
                        "Independent external question",
                        {a: d["dataset_id"] for a, d in selected.items()},
                        "External reviewer fixture",
                    )
                    for alias, d in selected.items():
                        e.approve_analysis_version(
                            p["id"], alias, d["version_id"], "External reviewer fixture", True
                        )
                    metric_id = None
                    if case.get("metric"):
                        metric = e.propose_definition(
                            p["id"], case["metric"], "External reviewer fixture"
                        )
                        metric_id = e.confirm_definition(
                            metric["id"], "External reviewer fixture", True
                        )["id"]
                    join_id = None
                    if case.get("join"):
                        join = e.propose_join(p["id"], case["join"], "External reviewer fixture")
                        join_id = e.confirm_definition(
                            join["id"], "External reviewer fixture", True
                        )["id"]
                    plan = {**case["plan"], "metric_id": metric_id, "join_id": join_id}
                    before = {a: e.read_table(d["dataset_id"]).rows for a, d in selected.items()}
                    q = e.ask(
                        p["id"], case["question"], "External reviewer fixture", FakeProvider([plan])
                    )
                    if q["status"] == "awaiting_plan_approval":
                        q = e.execute(
                            q["id"],
                            "External reviewer fixture",
                            True,
                            FakeProvider(
                                [
                                    {
                                        "language": "sql",
                                        "code": case.get("generated_sql", q["canonical_sql"]),
                                    },
                                    case.get(
                                        "explanation",
                                        {
                                            "claims": [
                                                {
                                                    "label": "FACT",
                                                    "text": "Computed result {{result.0.value}}.",
                                                    "references": ["result.0.value"],
                                                }
                                            ]
                                        },
                                    ),
                                ]
                            ),
                        )
                    # Reference rows are consulted only after the frozen engine has produced its answer.
                    matches = q["status"] == case.get("expected_status", q["status"])
                    if "expected_rows" in case:
                        matches = (
                            matches
                            and q["status"] in ("verified", "preliminary")
                            and same(q.get("result", []), case["expected_rows"])
                        )
                    if "expected_failed_check" in case:
                        matches = matches and any(
                            c["check"] == case["expected_failed_check"] and c["status"] == "FAIL"
                            for c in q.get("verification", [])
                        )
                    unchanged = all(
                        before[a] == e.read_table(d["dataset_id"]).rows for a, d in selected.items()
                    )
                    results.append(
                        {
                            "id": case["id"],
                            "type": case["type"],
                            "pass": bool(matches and unchanged),
                            "status": q["status"],
                            "verification": q.get("verification", []),
                            "data_unchanged": unchanged,
                        }
                    )
                finally:
                    e.close()
        by_type = {
            t: {
                "passed": sum(r["pass"] for r in results if r["type"] == t),
                "total": sum(r["type"] == t for r in results),
            }
            for t in {r["type"] for r in results}
        }
        report = {
            "status": "COMPLETED",
            "by_question_type": by_type,
            "questions": results,
            "tuned_after_grading": False,
        }
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "questions"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
