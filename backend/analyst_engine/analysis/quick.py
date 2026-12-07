"""Quick start: propose metric definitions, joins and starter questions from the data itself.

The point is fewer blank forms, not fewer safeguards. Everything here is deterministic (no model
call, no data leaves the machine) and nothing takes effect until the reviewer confirms the shown
list. Applying a suggestion uses the same propose-then-confirm path as a hand-written definition,
so the engine's schema-drift checks, audit events and verification gates all still run.

Rules the suggestions follow:
- No filters, currencies, scaling or business conditions are guessed. A suggested measure covers
  all rows, in the units of the source cells, and says so.
- Identifier-like columns, percentages and ambiguous dates are never suggested as measures; they
  are listed under ``skipped`` with the reason.
- A join is suggested only when the right-hand key is unique and every left value finds a match.
  Partial matches are listed as decisions for the reviewer and are not selected by default.
"""

from __future__ import annotations

import re
from collections import Counter

from ..errors import EngineError
from ..profiling import profile
from .contracts import Join, Metric

MONEY = {"amount", "revenue", "total", "sales", "value", "balance", "fee", "fees", "cost", "price"}
QUANTITY = {"qty", "quantity", "units", "count", "volume"}
PRICE_LIKE = {"price", "rate", "cost"}
PERCENT = {"pct", "percent", "percentage", "discount", "ratio", "share"}
IDENT = {
    "id",
    "uuid",
    "guid",
    "zip",
    "pincode",
    "postcode",
    "phone",
    "mobile",
    "number",
    "no",
    "sku",
}


def _words(name):
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name or "")
    return [w for w in re.split(r"[^a-z0-9]+", spaced.casefold()) if w]


def _title(name):
    return " ".join(_words(name)).capitalize() or "Value"


def _key(item_id):
    return re.sub(r"[^a-z0-9]+", "-", item_id.casefold()).strip("-")


def _column_kind(col, rows):
    words = set(_words(col["name"]))
    ctype = col["candidate_type"]
    if ctype in ("integer", "decimal"):
        if words & IDENT or (words and _words(col["name"])[-1] in IDENT):
            return "identifier", "name looks like an identifier"
        if (
            ctype == "integer"
            and rows > 20
            and col["duplicate_non_null_values"] == 0
            and not words & (MONEY | QUANTITY)
        ):
            return "identifier", "every value is distinct, like an identifier"
        if words & PERCENT:
            return "percentage", "percentages need an explicit definition of their base"
        return "measure", ""
    if ctype == "date_or_datetime":
        return "date", ""
    if ctype == "text":
        distinct = col["distinct_non_null"]
        if 1 < distinct <= 30 and distinct <= max(2, rows // 2):
            return "dimension", ""
        return "text", "free text or too many distinct values to group by"
    return "other", "mixed or unrecognized values"


def _ambiguous_dates(prof, cid):
    bad = {"ambiguous_dates", "mixed_date_formats", "invalid_date_looking_values"}
    return any(f.get("column_id") == cid and f.get("code") in bad for f in prof["flags"])


def _metric_items(alias, table, prof):
    items, skipped = [], []
    rows = prof["row_count"]
    items.append(
        _item(
            "metric",
            f"count:{alias}",
            f"Row count · {alias}",
            f"Counts every row in {alias} ({rows:,} rows). No filters.",
            {
                "name": f"Row count · {alias}",
                "definition": f"Number of rows in table {alias}, with no filters.",
                "table": alias,
                "column": None,
                "aggregate": "count",
            },
            "high",
            {"rows": rows},
        )
    )
    for col in prof["columns"]:
        kind, why = _column_kind(col, rows)
        cid = col["id"]
        if kind in ("identifier", "percentage", "other") and col["candidate_type"] != "text":
            skipped.append({"table": alias, "column": col["name"], "reason": why})
            continue
        if kind != "measure":
            continue
        words = set(_words(col["name"]))
        named = bool(words & (MONEY | QUANTITY))
        pretty = _title(col["name"])
        numeric = col.get("numeric", {})
        evidence = {
            "numeric_cells": numeric.get("count"),
            "min": numeric.get("min"),
            "max": numeric.get("max"),
            "raw_sum": numeric.get("sum"),
            "blank_or_null": col["null_count"] + col["blank_count"],
        }
        confidence = "high" if named and not col["null_count"] + col["blank_count"] else "medium"
        note = "" if named else " The column name does not say what it measures; check it adds up."
        items.append(
            _item(
                "metric",
                f"sum:{alias}.{cid}",
                f"Total {pretty.lower()} · {alias}",
                f"Adds up {col['name']} over all rows of {alias}, in the units stored in the "
                f"file (no currency or scale applied; blanks are excluded, not treated as zero)."
                + note,
                {
                    "name": f"Total {pretty.lower()} · {alias}",
                    "definition": f"Sum of {col['name']} across all rows of {alias}, "
                    "in the source units, with no filters; blank cells excluded.",
                    "table": alias,
                    "column": cid,
                    "aggregate": "sum",
                },
                confidence,
                evidence,
            )
        )
        if words & PRICE_LIKE or not named:
            items.append(
                _item(
                    "metric",
                    f"mean:{alias}.{cid}",
                    f"Average {pretty.lower()} · {alias}",
                    f"Mean of {col['name']} across rows of {alias}, blanks excluded.",
                    {
                        "name": f"Average {pretty.lower()} · {alias}",
                        "definition": f"Arithmetic mean of {col['name']} across rows of {alias}, "
                        "blank cells excluded, no filters.",
                        "table": alias,
                        "column": cid,
                        "aggregate": "mean",
                    },
                    "medium",
                    evidence,
                    default_selected=bool(words & PRICE_LIKE),
                )
            )
    return items, skipped


def _item(
    kind, ident, title, plain, spec, confidence, evidence, default_selected=True, decision=None
):
    return {
        "id": _key(f"{kind}-{ident}"),
        "kind": kind,
        "title": title,
        "plain_language": plain,
        "spec": spec,
        "confidence": confidence,
        "evidence": evidence,
        "needs_decision": decision,
        "default_selected": default_selected and decision is None,
    }


def _join_items(tables, profiles):
    items = []
    aliases = list(tables)
    for left in aliases:
        for right in aliases:
            if left == right:
                continue
            for lc in profiles[left]["columns"]:
                for rc in profiles[right]["columns"]:
                    lw, rw = _words(lc["name"]), _words(rc["name"])
                    same = lw == rw and bool(set(lw) & IDENT)
                    # orders.customer_id -> customers.id (or customers.customer_id)
                    ref_style = (
                        len(lw) >= 2
                        and lw[-1] == "id"
                        and rw in (["id"], lw)
                        and "_".join(lw[:-1]).rstrip("s") in right.rstrip("s")
                    )
                    if not (same or ref_style):
                        continue
                    lvals = [
                        r[lc["id"]] for r in tables[left].rows if r[lc["id"]] not in (None, "")
                    ]
                    rvals = [
                        r[rc["id"]] for r in tables[right].rows if r[rc["id"]] not in (None, "")
                    ]
                    if not lvals or not rvals:
                        continue
                    counts = Counter(rvals)
                    if any(n > 1 for n in counts.values()):
                        continue  # right key not unique: many-to-many risk, never suggested
                    matched = sum(v in counts for v in lvals)
                    coverage = matched / len(lvals)
                    if coverage < 0.5:
                        continue
                    orphans = len(lvals) - matched
                    decision = None
                    if orphans:
                        decision = (
                            f"{orphans:,} of {len(lvals):,} rows in {left} have no match in "
                            f"{right}. Decide whether to keep them (they would be unmatched) "
                            "before confirming."
                        )
                    items.append(
                        _item(
                            "join",
                            f"{left}.{lc['id']}->{right}.{rc['id']}",
                            f"Join {left}.{lc['name']} → {right}.{rc['name']}",
                            f"Each row of {left} looks up one row of {right} by "
                            f"{lc['name']} = {rc['name']}. {right}.{rc['name']} is unique, so "
                            "totals are not multiplied.",
                            {
                                "left": left,
                                "right": right,
                                "left_key": lc["id"],
                                "right_key": rc["id"],
                                "kind": "left",
                                "cardinality": "many_to_one",
                                "allow_orphans": bool(orphans),
                            },
                            "high" if not orphans else "low",
                            {
                                "left_rows_with_key": len(lvals),
                                "matched": matched,
                                "orphans": orphans,
                                "right_key_unique": True,
                            },
                            decision=decision,
                        )
                    )
    return items


def _question_items(profiles):
    questions = []
    for alias, prof in profiles.items():
        rows = prof["row_count"]
        kinds = {c["id"]: (c, *_column_kind(c, rows)) for c in prof["columns"]}
        measures = [c for c, k, _ in kinds.values() if k == "measure"]
        dims = [c for c, k, _ in kinds.values() if k == "dimension"]
        dates = [
            c for c, k, _ in kinds.values() if k == "date" and not _ambiguous_dates(prof, c["id"])
        ]
        for m in measures[:2]:
            questions.append(f"What is the total {m['name']} in {alias}?")
            for d in dims[:2]:
                questions.append(f"What is the total {m['name']} by {d['name']} in {alias}?")
            for d in dates[:1]:
                questions.append(f"How did total {m['name']} change by month in {alias}?")
    seen, out = set(), []
    for q in questions:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out[:8]


def suggest(engine, project):
    with engine.lock:
        _, tables, _, _, definitions, joins, _, approvals = engine._snapshot(project, True)
        profiles = {alias: profile(table) for alias, table in tables.items()}
        items, skipped = [], []
        for alias, table in tables.items():
            more, skip = _metric_items(alias, table, profiles[alias])
            items += more
            skipped += skip
        if len(tables) > 1:
            items += _join_items(tables, profiles)
        have_metric = {d["spec"]["name"]: d["spec"] for d in definitions.values()}
        have_join = [j for j in joins.values()]
        for item in items:
            spec = item["spec"]
            if item["kind"] == "metric":
                item["already_defined"] = have_metric.get(spec["name"]) is not None
            else:
                item["already_defined"] = any(
                    all(j.get(k) == spec[k] for k in ("left", "right", "left_key", "right_key"))
                    for j in have_join
                )
            if item["already_defined"]:
                item["default_selected"] = False
        return {
            "project_id": project,
            "mode": "quick_start",
            "note": "Suggestions only. Nothing is defined until you review and confirm them. "
            "No filters, currencies or scaling are assumed.",
            "tables": {
                a: {"rows": p["row_count"], "columns": p["column_count"]}
                for a, p in profiles.items()
            },
            "approvals_needed": approvals,
            "suggestions": items,
            "skipped_columns": skipped,
            "starter_questions": _question_items(profiles),
        }


def apply(engine, project, actor, confirmed, item_ids=None, approve_versions=False):
    if confirmed is not True:
        raise EngineError("Review the suggested definitions and confirm them explicitly.")
    result = {"applied": [], "skipped": [], "failed": [], "approved_versions": []}
    with engine.lock:
        plan = suggest(engine, project)
        wanted = (
            {i["id"] for i in plan["suggestions"] if i["default_selected"]}
            if item_ids is None
            else set(item_ids)
        )
        known = {i["id"] for i in plan["suggestions"]}
        unknown = sorted(wanted - known)
        if unknown:
            raise EngineError("Unknown suggestion id; refresh the suggestions and try again.")
        if approve_versions:
            for entry in plan["approvals_needed"]:
                record = engine.approve_analysis_version(
                    project, entry["table"], entry["version"], actor, True
                )
                result["approved_versions"].append(record["id"])
        ordered = sorted(
            (i for i in plan["suggestions"] if i["id"] in wanted),
            key=lambda i: i["kind"] != "metric",
        )
        for item in ordered:
            if item["already_defined"]:
                result["skipped"].append({"id": item["id"], "reason": "already confirmed"})
                continue
            try:
                if item["kind"] == "metric":
                    spec = Metric.model_validate({**item["spec"], "owner": actor}).model_dump()
                    record = engine.propose_definition(project, spec, actor)
                else:
                    spec = Join.model_validate({**item["spec"], "owner": actor}).model_dump()
                    record = engine.propose_join(project, spec, actor)
                engine.confirm_definition(record["id"], actor, True)
                result["applied"].append({"id": item["id"], "definition_id": record["id"]})
            except (EngineError, ValueError) as exc:
                result["failed"].append({"id": item["id"], "error": str(exc)})
        engine._log(
            project,
            "quick_start_applied",
            actor,
            {
                "applied": [a["id"] for a in result["applied"]],
                "failed": [f["id"] for f in result["failed"]],
                "approved_versions": result["approved_versions"],
            },
        )
    return result
