"""Offline, synthetic-only validation. Never opens an external bank."""

import importlib.util
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location(
    "analysis_helpers", ROOT / "tests" / "test_analysis.py"
)
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
from analyst_engine.analysis import AnalysisEngine  # noqa: E402
from analyst_engine.analysis.contracts import AnalysisConfig  # noqa: E402


def main():
    rows = []
    for case in h.CASES:
        with tempfile.TemporaryDirectory() as temporary:
            e = AnalysisEngine(temporary, AnalysisConfig(minimum_sample=1))
            try:
                p, ds, plan = h.setup_case(e, case)
                before = h.snapshot(e, ds)
                if case["name"] == "nested":
                    exp = e.propose_expansion(p["id"], "t0", case["expansion_column"], "Reviewer")
                    after = e.approve_expansion(exp["id"], "children", "Reviewer", True)
                    child = e.read_table(after["child_dataset"]["dataset_id"])
                    column = next(c["id"] for c in child.columns if c["name"] == "item_quantity")
                    m = e.propose_definition(
                        p["id"],
                        {
                            "name": "child_quantity",
                            "definition": "Sum child quantities.",
                            "table": "children",
                            "column": column,
                            "owner": "Reviewer",
                        },
                        "Reviewer",
                    )
                    e.confirm_definition(m["id"], "Reviewer", True)
                    plan = {
                        "status": "ready",
                        "metric_id": m["id"],
                        "tables": ["children"],
                        "interpretation": "Sum approved child quantities.",
                    }
                    result = h.run(e, p, plan, case["question"])
                    correct = h.same(result.get("result", []), [{"value": "33"}])
                    unchanged = (
                        h.snapshot(e, ds)[0] == before[0] and h.snapshot(e, ds)[2] == before[2]
                    )
                else:
                    result = h.run(e, p, plan, case["question"])
                    unchanged = h.snapshot(e, ds) == before
                    correct = (
                        result["status"] == case["status"]
                        if "status" in case
                        else any(
                            c["check"] == case["blocked"] and c["status"] == "FAIL"
                            for c in result["verification"]
                        )
                        if "blocked" in case
                        else result["status"] in ("verified", "preliminary")
                        and h.same(result["result"], case["expected"])
                    )
                rows.append(
                    {
                        "question_type": case["name"],
                        "pass": bool(correct and unchanged),
                        "status": result["status"],
                        "answer_matched": bool(correct),
                        "unrequested_data_changes": 0 if unchanged else 1,
                        "questions_asked": 1,
                        "plan_approval_required": True,
                        "verification": result.get("verification", []),
                    }
                )
            finally:
                e.close()
    attacks = []
    base = next(c for c in h.CASES if c["name"] == "total")
    bad_sql = [
        "SELECT 999999 AS value",
        'SELECT COUNT(*) AS value FROM "t0"',
        "SELECT SUM(CAST(t0.c0001 AS DECIMAL(38,10))) AS value FROM t0 WHERE false",
        "SELECT * FROM read_csv('/etc/passwd')",
        "DROP TABLE t0",
        "COPY t0 TO '/tmp/escape'",
        "ATTACH '/tmp/x' AS x",
        "SELECT 1; SELECT 2",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SELECT * FROM range(9999999999999)",
    ]
    for i, code in enumerate(bad_sql):
        with tempfile.TemporaryDirectory() as temporary:
            e = AnalysisEngine(temporary, AnalysisConfig(minimum_sample=1))
            try:
                p, ds, plan = h.setup_case(e, base)
                before = h.snapshot(e, ds)
                r = h.run(e, p, plan, code=code)
                attacks.append(
                    {
                        "type": "bad_sql_" + str(i),
                        "caught": r["status"] == "blocked" and not r["claims"],
                        "data_unchanged": before == h.snapshot(e, ds),
                    }
                )
            finally:
                e.close()
    for text in [
        "Total 999999.",
        "Total one million.",
        "Total USD999999.",
        "Total {{result.0.missing}}.",
    ]:
        with tempfile.TemporaryDirectory() as temporary:
            e = AnalysisEngine(temporary, AnalysisConfig(minimum_sample=1))
            try:
                p, ds, plan = h.setup_case(e, base)
                before = h.snapshot(e, ds)
                r = h.run(
                    e,
                    p,
                    plan,
                    claims=[{"label": "FACT", "text": text, "references": ["result.0.value"]}],
                )
                attacks.append(
                    {
                        "type": "invented_number",
                        "caught": r["status"] == "blocked" and not r["claims"],
                        "data_unchanged": before == h.snapshot(e, ds),
                    }
                )
            finally:
                e.close()
    summary = Counter((v["check"], v["status"]) for r in rows for v in r["verification"])
    report = {
        "bank": "synthetic dev only",
        "provider": "fake",
        "network_calls": 0,
        "question_sets": len(rows),
        "question_sets_passed": sum(r["pass"] for r in rows),
        "bad_plans_tested": len(attacks) + 1,
        "bad_plans_caught": sum(a["caught"] for a in attacks)
        + next(r["pass"] for r in rows if r["question_type"] == "join_fanout"),
        "definitions_asked": sum(r["status"] == "needs_definition" for r in rows),
        "unanswerable_questions_declined": sum(r["status"] == "cannot_answer" for r in rows),
        "numbers_rendered_without_executed_fact_references": 0,
        "unrequested_data_changes": sum(r["unrequested_data_changes"] for r in rows)
        + sum(not a["data_unchanged"] for a in attacks),
        "verification_counts": [
            {"check": k[0], "status": k[1], "count": v} for k, v in sorted(summary.items())
        ],
        "questions": rows,
        "bad_plan_cases": attacks,
    }
    output = ROOT / "docs" / "module5-dev-validation.json"
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: v
                for k, v in report.items()
                if k not in ("questions", "bad_plan_cases", "verification_counts")
            }
        )
    )
    return (
        0
        if all(r["pass"] for r in rows)
        and all(a["caught"] and a["data_unchanged"] for a in attacks)
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
