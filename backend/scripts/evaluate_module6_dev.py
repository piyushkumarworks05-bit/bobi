"""Evaluate synthetic fixtures only. Expected outcomes never enter production code or model context."""

import importlib.util
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("module6_helpers", ROOT / "tests/test_module6.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
from analyst_engine.analysis import AnalysisEngine  # noqa: E402


def evaluate_case(case, e):
    p, ds, plan = h.setup(e, case)
    before = h.unchanged(e, ds)
    result = h.run(e, p, plan, case["question"])
    unchanged = h.unchanged(e, ds) == before
    matched = True
    try:
        if case.get("status"):
            assert result["status"] == case["status"]
        elif "blocked" in case["expected"]:
            assert result["status"] == "blocked"
            assert any(
                c["check"] == case["expected"]["blocked"] and c["status"] == "FAIL"
                for c in result["verification"]
            )
        else:
            assert result["status"] in ("verified", "preliminary")
            for key, wanted in case["expected"].items():
                if key == "result_count":
                    assert len(result["result"]) == wanted
                elif key == "other":
                    h.assert_value(
                        next(r["value"] for r in result["result"] if r["is_other"]), wanted
                    )
                elif key == "undated":
                    h.assert_value(result["undated"]["0:undated:total"][0]["value"], wanted)
                elif key == "dated_sum":
                    h.assert_value(sum(h.Decimal(r["value"]) for r in result["result"]), wanted)
                elif key == "simpson":
                    assert (
                        next(c for c in result["verification"] if c["check"] == "simpson_guard")[
                            "evidence"
                        ]["flagged"]
                        == wanted
                    )
                else:
                    h.assert_value(result["result"][0][key], wanted)
    except (AssertionError, KeyError, StopIteration):
        matched = False
    return {
        "question_type": case["name"],
        "operation": case.get("spec", {}).get("operation", case.get("status")),
        "status": result["status"],
        "answer_matched": matched,
        "pass": matched and unchanged,
        "definitions_asked": int(result["status"] == "needs_definition"),
        "low_confidence_label": result.get("confidence") == "low-confidence",
        "questions_asked": 1,
        "definition_approval_required": bool(case.get("spec")),
        "unrequested_data_changes": int(not unchanged),
        "unverified_items": [
            {"id": f["id"], "question": f.get("question")}
            for f in result.get("unanswered_findings", [])
        ],
        "verification": [
            {k: c[k] for k in ("check", "status")} for c in result.get("verification", [])
        ],
        "error": result.get("error"),
    }


def main():
    rows = []
    for case in h.CASES:
        with tempfile.TemporaryDirectory() as d:
            e = AnalysisEngine(d)
            try:
                rows.append(evaluate_case(case, e))
            finally:
                e.close()
    attacks = []
    for name in [
        "wrong_period",
        "off_by_one",
        "average_ratio",
        "missing_other",
        "partial_complete",
        "invented_number",
        "wrong_filter",
        "swapped_numbers",
    ]:
        with tempfile.TemporaryDirectory() as d:
            e = AnalysisEngine(d)
            try:
                h.test_bad_plans_caught(e, name)
                caught = True
            except AssertionError:
                caught = False
            finally:
                e.close()
            attacks.append({"type": name, "caught": caught})
    counts = Counter((c["check"], c["status"]) for r in rows for c in r["verification"])
    report = {
        "status": "PASS"
        if all(r["pass"] for r in rows) and all(a["caught"] for a in attacks)
        else "FAIL",
        "provider": "FAKE",
        "network_calls": 0,
        "question_sets": len(rows),
        "answers_matched": sum(r["answer_matched"] for r in rows),
        "definitions_asked": sum(r["definitions_asked"] for r in rows),
        "bad_plans_caught": sum(a["caught"] for a in attacks),
        "bad_plans_total": len(attacks),
        "low_confidence_labels": sum(r["low_confidence_label"] for r in rows),
        "unrequested_data_changes": sum(r["unrequested_data_changes"] for r in rows),
        "by_question_type": rows,
        "bad_plans": attacks,
        "verification_counts": [
            {"check": c, "status": s, "count": n} for (c, s), n in sorted(counts.items())
        ],
    }
    (ROOT / "docs/module6-dev-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: v
                for k, v in report.items()
                if k not in ("by_question_type", "verification_counts", "bad_plans")
            }
        )
    )
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
