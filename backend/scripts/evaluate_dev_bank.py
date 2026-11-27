"""Question-level metrics against independently planted dev annotations."""

import json
from dataclasses import asdict
from pathlib import Path

from analyst_engine.checks import CHECK_NAMES, CheckConfig, run_checks
from analyst_engine.ingestion import ImportOptions, ingest_file

ROOT = Path(__file__).resolve().parents[1]


def matches(issue, finding, names):
    return (
        issue["check"] == finding["check"]
        and any(
            names[c] == issue["column"] or names[c] == "/" + issue["column"]
            for c in finding["affected_columns"]
        )
        and (issue.get("kind") is None or finding["pattern"].get("kind") == issue["kind"])
        and set(f"r{n:08d}" for n in issue.get("row_numbers", [])) <= set(finding["row_ids"])
    )


def evaluate():
    manifest = json.loads((ROOT / "tests/dev_bank/manifest.json").read_text())
    scores = {c: {"planted": 0, "found": 0, "findings": 0, "true_findings": 0} for c in CHECK_NAMES}
    files = []
    for case in manifest["cases"]:
        table = ingest_file(
            ROOT / "tests/dev_bank" / case["file"], ImportOptions(header=True)
        ).tables[0]
        before = asdict(table)
        result = run_checks(table, CheckConfig(**case["config"]))
        findings = result["all_findings"]
        names = {c["id"]: c["name"] for c in table.columns}
        missed = []
        false = []
        for issue in case["issues"]:
            score = scores[issue["check"]]
            score["planted"] += 1
            if any(matches(issue, f, names) for f in findings):
                score["found"] += 1
            else:
                missed.append(issue)
        for f in findings:
            score = scores[f["check"]]
            score["findings"] += 1
            if any(matches(i, f, names) for i in case["issues"]):
                score["true_findings"] += 1
            else:
                false.append(
                    {
                        "check": f["check"],
                        "pattern": f["pattern"],
                        "columns": [names[c] for c in f["affected_columns"]],
                        "rows": f["row_ids"],
                    }
                )
        files.append(
            {
                "file": case["file"],
                "hostile": case["hostile"],
                "questions": len(result["findings"]),
                "total_findings": len(findings),
                "held_back": result["held_back_count"],
                "questions_by_check": {
                    c: sum(f["check"] == c for f in findings) for c in CHECK_NAMES
                },
                "data_changes": 0 if before == asdict(table) else 1,
                "missed": missed,
                "false_findings": false,
            }
        )
    for score in scores.values():
        score["recall"] = score["found"] / score["planted"] if score["planted"] else None
        score["precision"] = (
            score["true_findings"] / score["findings"] if score["findings"] else None
        )
    return {
        "metric_unit": manifest["metric_unit"],
        "checks": scores,
        "files": files,
        "planted_issues": sum(s["planted"] for s in scores.values()),
        "found_issues": sum(s["found"] for s in scores.values()),
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
