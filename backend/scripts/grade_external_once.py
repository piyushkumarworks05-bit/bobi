"""One-shot external evaluation. Never import this script into production code.

Detection completes before the grading annotations are opened. An external marker
prevents this evaluation being used as an iterative tuning loop.
"""

import argparse
import hashlib
import json
import os
import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path

from analyst_engine.checks import CHECK_NAMES, CheckConfig, run_checks
from analyst_engine.ingestion import ImportOptions, ingest_file

ROOT = Path(__file__).resolve().parents[1]


def topic_check(topic):
    value = topic.lower()
    if "outlier" in value:
        return "outliers"
    if any(k in value for k in ("paise", "scale", "unit_mismatch")):
        return "unit_scale"
    if any(k in value for k in ("future", "past_date", "negative", "impossible")):
        return "range_plausibility"
    if any(k in value for k in ("blank", "missing")):
        return "missing_values"
    if "test_" in value or "internal" in value:
        return "internal_patterns"
    if "duplicate" in value or "retr" in value:
        return "duplicates"
    if "format" in value or "mixed_currency" in value:
        return "mixed_formats"
    if any(k in value for k in ("variant", "spelling")):
        return "category_variants"
    return None


def matched(topic, annotation, check, findings, table):
    candidates = [f for f in findings if f["check"] == check]
    names = {c["id"]: (c["name"] or "").lower() for c in table.columns}
    # Column labels here are annotation matching, never detector configuration.
    hints = [h for h in ("city", "status", "discount", "currency", "date") if h in topic]
    if hints:
        candidates = [
            f
            for f in candidates
            if any(h in names[c] for h in hints for c in f["affected_columns"])
        ]
    if "future" in topic:
        candidates = [f for f in candidates if f["pattern"].get("kind") == "future"]
    if "retr" in topic:
        candidates = [f for f in candidates if f["pattern"].get("kind") == "near"]
    if "exact" in topic:
        candidates = [f for f in candidates if f["pattern"].get("kind") == "exact"]
    identifiers = []
    if isinstance(annotation, dict):
        for key, value in annotation.items():
            if key.endswith("_id") and isinstance(value, str):
                identifiers.append(value)
            if key.endswith("_ids") and isinstance(value, list):
                identifiers.extend(value)
    expected_rows = {
        r["_row_id"]
        for r in table.rows
        if any(v in identifiers for c, v in r.items() if not c.startswith("_"))
    }
    found_rows = {r for f in candidates for r in f["row_ids"]}
    return {
        "detected": bool(candidates) and (not expected_rows or expected_rows <= found_rows),
        "annotated_row_count": len(expected_rows) if expected_rows else None,
        "annotated_rows_found": len(expected_rows & found_rows) if expected_rows else None,
        "matched_finding_ids": [f["id"] for f in candidates],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", default="docs/external-validation.json")
    p.add_argument("--reference-date", default=date.today().isoformat())
    args = p.parse_args()
    configured = os.environ.get("ANALYST_GRADING_BANK")
    if not configured:
        print("SKIPPED: set ANALYST_GRADING_BANK to a grading bank outside the repository.")
        return 0
    bank = Path(configured).resolve()
    if bank == ROOT or ROOT in bank.parents or not bank.is_dir():
        raise SystemExit("Grading bank must be an existing directory outside the repository.")
    marker = Path(tempfile.gettempdir()) / (
        "analyst-module4-grading-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:16] + ".lock"
    )
    try:
        with marker.open("x") as f:
            f.write("One external evaluation started. Do not retune and rerun.\n")
    except FileExistsError:
        raise SystemExit(
            "External grading already attempted for this checkout. Refusing a repeat tuning run."
        )
    source = {
        str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted((ROOT / "analyst_engine").rglob("*"))
        if f.is_file() and "__pycache__" not in f.parts
    }
    config = CheckConfig(reference_date=args.reference_date)
    runs = []
    for path in sorted(bank.iterdir()):
        if path.suffix.lower() not in {".csv", ".json", ".xlsx", ".xlsm", ".tsv"} or path.name in {
            "answer_key.json",
            "config.json",
            "manifest.json",
        }:
            continue
        bundle = ingest_file(path, ImportOptions(header=True))
        for table in bundle.tables:
            before = asdict(table)
            result = run_checks(table, config)
            runs.append((path.name, table, result, before == asdict(table)))
    # The annotation file is opened only now, after ALL detections have finished.
    key_path = bank / "answer_key.json"
    annotations = json.loads(key_path.read_text()) if key_path.exists() else {}
    score = {
        c: {
            "annotated_topics": 0,
            "detected_topics": 0,
            "questions": 0,
            "precision": None,
            "precision_note": "N/A: the supplied issue inventory is not an exhaustive positive/negative finding annotation.",
        }
        for c in CHECK_NAMES
    }
    files = []
    for name, table, result, unchanged in runs:
        topics = []
        unsupported = []
        for topic, annotation in annotations.get(name, {}).get("injected_issues", {}).items():
            check = topic_check(topic)
            if not check:
                unsupported.append(topic)
                continue
            grade = matched(topic, annotation, check, result["all_findings"], table)
            score[check]["annotated_topics"] += 1
            score[check]["detected_topics"] += int(grade["detected"])
            topics.append({"topic": topic, "check": check, **grade})
        for f in result["all_findings"]:
            score[f["check"]]["questions"] += 1
        files.append(
            {
                "file": name,
                "table": table.name,
                "questions_shown": len(result["findings"]),
                "total_questions": result["total_findings"],
                "held_back": result["held_back_count"],
                "data_changes": 0 if unchanged else 1,
                "topics": topics,
                "outside_check_taxonomy": unsupported,
                "questions_by_check": {
                    c: sum(f["check"] == c for f in result["all_findings"]) for c in CHECK_NAMES
                },
                "check_runs": result["check_runs"],
            }
        )
    for s in score.values():
        s["topic_recall"] = (
            s["detected_topics"] / s["annotated_topics"] if s["annotated_topics"] else None
        )
    output = {
        "evaluation_count": 1,
        "reference_date": args.reference_date,
        "source_sha256": source,
        "checks": score,
        "files": files,
        "method": "Annotation-family detection, with row coverage where the key supplies identifiers. Not a complete row-level or semantic-alias score.",
        "reconciliation_note": "No reviewer-supplied known figure or scope was provided to detection; reconciliation is explicitly not applicable, not silently skipped.",
        "no_tuning_after_this_run": True,
    }
    Path(args.output).write_text(json.dumps(output, indent=2))
    print(
        json.dumps(
            {
                "checks": score,
                "files": [
                    {
                        k: f[k]
                        for k in ("file", "questions_shown", "total_questions", "data_changes")
                    }
                    for f in files
                ],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
