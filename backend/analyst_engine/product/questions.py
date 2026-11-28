"""Turns engine findings into plain-language questions, and finds the fixes that are safe to make.

Safe fixes are only the ones that cannot change meaning: spaces around a value, and labels that
differ only by capitals or spacing. Everything else becomes a question. Large-but-plausible values
are recorded as notes, never changed.
"""

import re
from collections import Counter
from decimal import Decimal

from ..cleaning import apply_step
from ..numbers import exact_sum
from . import formatting as fmt
from .columns import Columns, as_date, as_number, today


def _collapse(value):
    return " ".join(value.split())


def _canonical(variants, counts):
    def rank(v):
        tidy = v == _collapse(v)
        titled = v[:1].isupper() and not v.isupper()
        return (counts[v], tidy, titled, v)

    return max(variants, key=rank)


def auto_fixes(table, disabled=()):
    """Return [(change, step)] in apply order, computed on `table` (the original version)."""
    cols = Columns(table)
    out = []
    current = table
    for cid in cols.order:
        if cols.kind[cid] in ("numeric", "date"):
            continue
        ids = [r["_row_id"] for r in current.rows if r[cid] and r[cid] != r[cid].strip()]
        change_id = f"auto_trim_{cid}"
        if ids and change_id not in disabled:
            step = {
                "op": "trim",
                "column": cid,
                "row_ids": ids,
                "args": {},
                "reason": f"Safe fix: removed spaces around values in '{cols.name[cid]}'.",
            }
            out.append(
                (
                    {
                        "id": change_id,
                        "text": f"Removed extra spaces around values in '{cols.name[cid]}' "
                        f"({fmt.count(len(ids))} cells)",
                        "undoable": True,
                        "column": cid,
                    },
                    step,
                )
            )
            current, _ = apply_step(current, step)
    cols = Columns(current)
    for cid in cols.order:
        if cols.kind[cid] != "category":
            continue
        values = [r[cid] for r in current.rows if r[cid] not in (None, "")]
        counts = Counter(values)
        groups = {}
        for v in counts:
            # Values that still carry outer spaces (their trim was undone) stay out of merges.
            key = (v != v.strip(), _collapse(v).casefold())
            groups.setdefault(key, []).append(v)
        mapping = {}
        parts = []
        for variants in groups.values():
            if len(variants) < 2:
                continue
            target = _canonical(variants, counts)
            others = sorted((v for v in variants if v != target), key=lambda v: -counts[v])
            for v in others:
                mapping[v] = target
            parts.append(", ".join(f"'{v}'" for v in others) + f" → '{target}'")
        change_id = f"auto_merge_{cid}"
        if mapping and change_id not in disabled:
            ids = [r["_row_id"] for r in current.rows if r[cid] in mapping]
            step = {
                "op": "replace_values",
                "column": cid,
                "row_ids": ids,
                "args": {"mapping": mapping},
                "reason": f"Safe fix: merged labels in '{cols.name[cid]}' that differ only by "
                "capitals or spacing.",
            }
            out.append(
                (
                    {
                        "id": change_id,
                        "text": "Merged labels that differ only by capitals/spacing in "
                        f"'{cols.name[cid]}': {'; '.join(parts)} ({fmt.count(len(ids))} cells)",
                        "undoable": True,
                        "column": cid,
                    },
                    step,
                )
            )
            current, _ = apply_step(current, step)
    return out


# ------------------------------------------------------------------ questions


def _preview(table, cols, row_ids, highlight_cols, extra_cols=(), limit=5):
    by_id = {r["_row_id"]: r for r in table.rows}
    ids = [r for r in row_ids if r in by_id]
    if not ids:
        return None
    shown = []
    for cid in [cols.label_column(), cols.date, *extra_cols, *highlight_cols]:
        if cid and cid not in shown:
            shown.append(cid)
    shown = shown[:5]
    rows = [
        {"row_id": rid, "cells": [by_id[rid][c] if by_id[rid][c] is not None else "" for c in shown]}
        for rid in ids[:limit]
    ]
    return {
        "columns": [cols.name[c] for c in shown],
        "rows": rows,
        "highlight": [
            {"row_id": r["row_id"], "column": cols.name[c]} for r in rows for c in highlight_cols if c in shown
        ],
        "more_rows": max(0, len(ids) - limit),
    }


def _effect(option, cols, revenue):
    """One plain sentence for what an option does to the numbers."""
    effect = option.get("effect") or {}
    deltas = effect.get("column_total_deltas") or {}
    removed = -(effect.get("row_count_delta") or 0)
    parts = []
    if removed:
        parts.append(f"Removes {fmt.count(removed)} row(s)")
    target = revenue if revenue in deltas else next(iter(deltas), None)
    delta = deltas.get(target) if target else None
    if delta not in (None, "0") and Decimal(delta) != 0:
        text = f"total {cols.name[target]} changes by {fmt.plain(Decimal(delta))}"
        parts.append(text if parts else text[0].upper() + text[1:])
    return "; ".join(parts) if parts else "No change to your numbers"


def _option(oid, label, effect, steps=(), engine=False):
    return {"id": oid, "label": label, "effect": effect, "steps": list(steps), "engine": engine}


def _q(qid, kind, title, question, why, severity, options, *, preview=None, recommended=None,
       finding=None, row_ids=(), similar_key=None, column=None):
    return {
        "id": qid,
        "kind": kind,
        "title": title,
        "question": question,
        "why": why,
        "severity": severity,
        "preview": preview,
        "options": options,
        "recommended_option": recommended,
        "finding_id": finding["id"] if finding else None,
        "row_ids": list(row_ids),
        "similar_key": similar_key or kind,
        "column": column,
        "answer": None,
    }


HUMAN_CHECK = {
    "outliers": "Unusual values",
    "unit_scale": "Values that may use a different unit",
    "range_plausibility": "Values outside a believable range",
    "mixed_formats": "Mixed formats in one column",
    "duplicates": "Rows that may be repeated",
    "category_variants": "Labels that may mean the same thing",
    "internal_patterns": "An unusual pattern",
    "missing_values": "Blank values",
    "reconciliation": "Totals that don't reconcile",
    "arithmetic_consistency": "Totals that don't add up",
}


def build(table, run, *, disabled_changes=()):
    """Questions and notes for one finding run. Returns (questions, notes)."""
    cols = Columns(table)
    revenue = cols.revenue
    by_id = {r["_row_id"]: r for r in table.rows}
    findings = run["findings"] + [
        f for f in run.get("answered_findings", []) if f not in run["findings"]
    ]
    questions, notes = [], []
    absorbed = set()

    outlier_rows = {}
    for f in findings:
        if f["check"] == "outliers" and not f["pattern"].get("kind", "").startswith("many_"):
            outlier_rows[f["id"]] = set(f["row_ids"])
    for f in findings:
        if f["check"] == "arithmetic_consistency":
            for oid, rows in outlier_rows.items():
                if set(f["row_ids"]) <= rows:
                    absorbed.add(f["id"])
                    outlier_rows[oid] = rows | {"__arith__"}

    for f in findings:
        if f["id"] in absorbed:
            continue
        check = f["check"]
        kind = f["pattern"].get("kind", "")
        columns = f["affected_columns"]
        cid = columns[0] if columns else None
        name = cols.name.get(cid, "")
        opts = {o["id"]: o for o in f["answer_options"]}
        n = len(f["row_ids"])
        qid = "q_" + f["id"][:10]

        if check == "outliers" and kind.startswith("many_"):
            direction = "larger" if "high" in f["pattern"].get("direction", "high") else "smaller"
            notes.append(
                {
                    "id": "note_" + f["id"][:10],
                    "text": f"Checked {fmt.count(n)} {direction}-than-usual values in '{name}'. "
                    "They look plausible, so I kept them unchanged.",
                    "undoable": False,
                    "finding_id": f["id"],
                    "option_id": "keep",
                }
            )
            continue

        if check == "outliers":
            high = "high" in f["pattern"].get("direction", "high")
            median = Decimal(f["evidence"]["median"])
            question = (
                f"{fmt.count(n)} value(s) in '{name}' are far {'bigger' if high else 'smaller'} "
                f"than usual (typical value: {fmt.plain(median)}). Are they real, or a mistake "
                "such as a different unit?"
            )
            why = "Very large values can distort totals and averages." if high else (
                "Very small values can pull averages down."
            )
            if "__arith__" in outlier_rows.get(f["id"], set()):
                why += " They also don't match quantity × price × discount on the same rows."
            options = []
            recommended = None
            if high and cid == revenue or (high and cols.kind.get(cid) == "numeric" and
                                           {"price", "amount", "revenue", "sales", "total"} & set(re.split(r"\W+|_", name.casefold()))):
                flagged = [as_number(by_id[r][cid]) for r in f["row_ids"] if r in by_id]
                flagged = [v for v in flagged if v is not None]
                others = [
                    v for r in table.rows if r["_row_id"] not in set(f["row_ids"])
                    for v in [as_number(r[cid])] if v is not None
                ]
                if flagged and others:
                    scaled = [v / 100 for v in flagged]
                    fits = all(min(others) <= v <= max(others) for v in scaled)
                    total = exact_sum(flagged)
                    step = {"op": "scale", "column": cid, "row_ids": list(f["row_ids"]),
                            "args": {"factor": "0.01"},
                            "reason": f"You confirmed these '{name}' values were in paise or cents."}
                    options.append(_option(
                        "scale_100", "Yes, they're in paise or cents. Divide these by 100",
                        f"Total {name} changes by {fmt.plain(total / 100 - total)}", [step]))
                    if fits:
                        recommended = "scale_100"
            options.append(_option("keep", "They're real. Keep them as they are",
                                   "No change to your numbers", engine="keep" in opts))
            questions.append(_q(
                qid, "outliers", f"Unusually {'large' if high else 'small'} values in '{name}'",
                question, why, f["severity"], options, recommended=recommended, finding=f,
                preview=_preview(table, cols, f["row_ids"], [cid]), row_ids=f["row_ids"],
                similar_key="outliers_" + ("high" if high else "low"), column=cid))
            continue

        if check == "duplicates" and kind == "exact":
            excess = f["evidence"].get("excess_rows", n)
            excess = len(excess) if isinstance(excess, list) else excess
            remove = opts.get("remove_exact")
            options = []
            if remove:
                options.append(_option("remove_exact", "They're accidental. Remove the copies",
                                       _effect(remove, cols, revenue), remove["candidate_steps"], True))
            options.append(_option("legitimate_repeats", "They're genuine repeat orders. Keep them",
                                   "No change to your numbers", engine=True))
            has_id = cols.order_id in columns if cols.order_id else False
            questions.append(_q(
                qid, "duplicates", "Some rows appear twice",
                f"{fmt.count(excess)} row(s) are exact copies of other rows. Are these accidental "
                "duplicates, or genuine repeat orders?",
                "Duplicates inflate revenue and order counts.", f["severity"], options,
                recommended="remove_exact" if remove and has_id else None, finding=f,
                preview=_preview(table, cols, f["row_ids"], [], extra_cols=columns[:5], limit=6),
                row_ids=f["row_ids"]))
            continue

        if check == "missing_values":
            zero = opts.get("zero")
            options = []
            if zero:
                options.append(_option("zero", "They mean zero",
                                       f"Fills {fmt.count(n)} blank(s) with 0", zero["candidate_steps"], True))
            for oid, label in (("unknown", "Unknown. Leave them blank"),
                               ("not_applicable", "Not applicable. Leave them blank")):
                if oid in opts:
                    options.append(_option(oid, label, "No change to your numbers", engine=True))
            questions.append(_q(
                qid, "missing_values", f"Blanks in '{name}'",
                f"{fmt.count(n)} row(s) have no value in '{name}'. What does a blank mean here?",
                "Blanks can be read as zero or as unknown, which changes averages.", f["severity"],
                options, finding=f, preview=_preview(table, cols, f["row_ids"], [cid]),
                row_ids=f["row_ids"], column=cid))
            continue

        if check == "range_plausibility" and kind == "future":
            first = by_id.get(f["row_ids"][0], {}).get(cid, "") if f["row_ids"] else ""
            remove_step = {"op": "drop_rows", "row_ids": list(f["row_ids"]), "args": {},
                           "reason": f"You confirmed these future '{name}' dates were mistakes."}
            options = [
                _option("valid_planned_or_historical",
                        "They're real. Keep them (they're left out of monthly trends)",
                        "No change to your numbers", engine=True),
                _option("remove_rows", "They're mistakes. Remove these rows",
                        f"Removes {fmt.count(n)} row(s)", [remove_step]),
            ]
            questions.append(_q(
                qid, "future_dates", "A date in the future" if n == 1 else "Dates in the future",
                f"{fmt.count(n)} row(s) in '{name}' are dated after today"
                f"{f' (for example {first})' if first else ''}. Are they real, or a typo?",
                "Future dates can stretch trends past today.", f["severity"], options, finding=f,
                preview=_preview(table, cols, f["row_ids"], [cid]), row_ids=f["row_ids"], column=cid))
            continue

        if check == "category_variants":
            confirm = opts.get("confirm_grouping")
            mapping = {}
            for step in (confirm or {}).get("candidate_steps", []):
                mapping.update(step.get("args", {}).get("mapping", {}))
            shown = "; ".join(f"'{a}' → '{b}'" for a, b in list(mapping.items())[:6])
            options = []
            if confirm:
                options.append(_option("confirm_grouping", "Yes, they're the same. Merge them",
                                       f"Relabels {fmt.count(sum(1 for r in table.rows if r[cid] in mapping))} cell(s); "
                                       "totals stay the same", confirm["candidate_steps"], True))
            options.append(_option("distinct_categories", "No, they're different. Keep them",
                                   "No change to your numbers", engine=True))
            ids = [r["_row_id"] for r in table.rows if r[cid] in mapping]
            questions.append(_q(
                qid, "category_variants", f"Labels that may mean the same thing in '{name}'",
                f"Some labels in '{name}' look like the same thing written differently: {shown}. "
                "Should they be treated as one?",
                "Split labels divide one group's numbers across several rows.", f["severity"],
                options, finding=f, preview=_preview(table, cols, ids, [cid]), row_ids=ids, column=cid))
            continue

        if check == "arithmetic_consistency":
            drop = {"op": "drop_rows", "row_ids": list(f["row_ids"]), "args": {},
                    "reason": "You chose to leave rows with inconsistent totals out."}
            options = [
                _option("keep", "They're right. Keep them as they are", "No change to your numbers",
                        engine="keep" in opts),
                _option("exclude_rows", "Leave these rows out", f"Removes {fmt.count(n)} row(s)", [drop]),
            ]
            questions.append(_q(
                qid, "arithmetic", "Some totals don't add up",
                f"{fmt.count(n)} row(s) don't match quantity × price × discount, which holds on most "
                "other rows. Are these totals right as they are?",
                "If totals are wrong, revenue and averages will be off.", f["severity"], options,
                finding=f, preview=_preview(table, cols, f["row_ids"], columns[-1:], extra_cols=columns[:-1]),
                row_ids=f["row_ids"]))
            continue

        # Anything else: the engine's own wording and its options that need no extra input.
        options = [
            _option(o["id"], o["label"], _effect(o, cols, revenue), o["candidate_steps"], True)
            for o in f["answer_options"]
            if o["id"] != "ask_senior" and not o["requires"]
        ]
        if not options:
            options = [_option("keep", "Keep the data as it is", "No change to your numbers")]
        questions.append(_q(
            qid, check, HUMAN_CHECK.get(check, "Something to confirm") + (f" in '{name}'" if name else ""),
            re.sub(r"\s+", " ", f["question"]).strip(),
            "I'd rather ask than guess when the answer changes your numbers.", f["severity"],
            options, finding=f, preview=_preview(table, cols, f["row_ids"], columns[:2]),
            row_ids=f["row_ids"], column=cid))

    # Spaces whose automatic fix was undone and that no engine question already covers.
    covered = {q["column"] for q in questions}
    for change_id in disabled_changes:
        if not change_id.startswith("auto_trim_"):
            continue
        cid = change_id[len("auto_trim_"):]
        if cid not in cols.name or cid in covered:
            continue
        ids = [r["_row_id"] for r in table.rows if r[cid] and r[cid] != r[cid].strip()]
        if not ids:
            continue
        step = {"op": "trim", "column": cid, "row_ids": ids, "args": {},
                "reason": f"You confirmed spaces around values in '{cols.name[cid]}' can go."}
        questions.append(_q(
            f"q_spaces_{cid}", "spaces", f"Extra spaces in '{cols.name[cid]}'",
            f"{fmt.count(len(ids))} value(s) in '{cols.name[cid]}' have spaces before or after them. "
            "Remove the spaces?",
            "'Mumbai ' and 'Mumbai' are counted as two different places.", "low",
            [_option("trim", "Yes, remove the spaces", f"Tidies {fmt.count(len(ids))} cell(s); totals stay the same", [step]),
             _option("keep", "No, keep them as they are", "No change to your numbers")],
            preview=_preview(table, cols, ids, [cid]), row_ids=ids, column=cid))

    questions.extend(definition_questions(table, cols))
    order = {"high": 0, "medium": 1, "low": 2}
    questions.sort(key=lambda q: order.get(q["severity"], 3))
    return questions, notes


def definition_questions(table, cols):
    """What counts as revenue, and in which currency: business definitions, not data errors."""
    out = []
    revenue = cols.revenue
    status = cols.status
    if status and revenue:
        counts = Counter(r[status] for r in table.rows if r[status])
        excluded = sorted(v for v in counts if re.search(r"cancel|return|refund|fail|void", v, re.I))
        if excluded:
            ids = [r["_row_id"] for r in table.rows if r[status] in excluded]
            listed = ", ".join(excluded)
            out.append(_q(
                "q_status", "status", f"Should {listed.lower()} orders count?",
                f"{fmt.count(len(ids))} row(s) are marked {listed}. Should they count towards "
                f"{cols.name[revenue]}?",
                "Counting cancelled or returned orders overstates revenue.", "medium",
                [_option("exclude", "No, leave them out of the analysis",
                         f"Leaves out {fmt.count(len(ids))} row(s) from the analysis; your data isn't changed"),
                 _option("include", "Yes, count them", "No change to your numbers")],
                recommended="exclude", preview=_preview(table, cols, ids, [status], extra_cols=[revenue]),
                row_ids=ids, column=status))
    if revenue:
        out.append(_q(
            "q_currency", "currency", "Which currency is this?",
            f"Which currency are the amounts in '{cols.name[revenue]}'? I'll use it to label your numbers.",
            "Labels only. No numbers change.", "low",
            [_option("INR", "Indian rupee (₹)", "Display only"),
             _option("USD", "US dollar ($)", "Display only"),
             _option("EUR", "Euro (€)", "Display only"),
             _option("NONE", "No currency symbol", "Display only")],
            column=revenue))
    return out


def public(question, questions):
    """The API shape: internal fields removed, similar_count computed."""
    similar = [
        q for q in questions
        if q is not question and q["similar_key"] == question["similar_key"] and not q["answer"]
    ]
    return {
        "id": question["id"],
        "title": question["title"],
        "question": question["question"],
        "why": question["why"],
        "severity": question["severity"],
        "similar_count": len(similar),
        "preview": question["preview"],
        "options": [{"id": o["id"], "label": o["label"], "effect": o["effect"]} for o in question["options"]],
        "recommended_option": question["recommended_option"],
        "answer": question["answer"],
    }


def future_row_ids(table, cols):
    if not cols.date:
        return set()
    t = today()
    return {r["_row_id"] for r in table.rows if (d := as_date(r[cols.date])) and d > t}
