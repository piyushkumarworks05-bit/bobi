"""Independent Decimal row path, join accounting and claim number validation."""

from __future__ import annotations
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, localcontext
from ..errors import EngineError
from ..profiling import profile
from .sql import numeric


def check(name, passed, evidence, *, applicable=True):
    return {
        "check": name,
        "status": ("PASS" if passed else "FAIL") if applicable else "NOT_APPLICABLE",
        "evidence": evidence,
    }


def independent(plan, metric, tables, join):
    """No SQL generation or SQL execution in this independent path."""
    first = plan.tables[0]
    source = [{f"{first}.{k}": v for k, v in r.items()} for r in tables[first].rows]
    join_evidence = {"joins": [], "rows_before": len(source), "rows_after": len(source)}
    join_ok = True
    if join:
        left, right = tables[join["left"]].rows, tables[join["right"]].rows
        lk, rk = join["left_key"], join["right_key"]
        left_counts = Counter(r[lk] for r in left if r[lk] is not None)
        right_counts = Counter(r[rk] for r in right if r[rk] is not None)
        duplicate_right = [k for k, count in right_counts.items() if count > 1]
        if duplicate_right:
            # Detect cardinality failure BEFORE materializing a potentially quadratic join.
            orphan_ids = [r["_row_id"] for r in left if r[lk] is None or r[lk] not in right_counts]
            fanout_ids = [r["_row_id"] for r in left if right_counts.get(r[lk], 0) > 1]
            prospective = sum(
                right_counts.get(r[lk], 0) or (1 if join["kind"] == "left" else 0) for r in left
            )
            evidence = {
                "joins": [
                    {
                        **join,
                        "left_rows": len(left),
                        "right_rows": len(right),
                        "left_unique": all(n == 1 for n in left_counts.values()),
                        "right_unique": False,
                        "duplicate_right_keys": duplicate_right,
                        "left_orphan_row_ids": orphan_ids,
                        "fanout_left_row_ids": fanout_ids,
                        "right_orphan_row_ids": [
                            r["_row_id"] for r in right if r[rk] not in left_counts
                        ],
                        "left_null_keys": sum(r[lk] is None for r in left),
                        "right_null_keys": sum(r[rk] is None for r in right),
                    }
                ],
                "rows_before": len(left),
                "prospective_rows_after": prospective,
                "rows_after": None,
                "materialized": False,
            }
            return (
                [],
                check("join_safety", False, evidence),
                {
                    "rows_in": len(left),
                    "rows_filtered": 0,
                    "rows_out": 0,
                    "result_rows": 0,
                    "null_measure_rows": 0,
                    "filtered_reasons": {},
                    "lineage": [],
                },
            )
        lookup = defaultdict(list)
        for row in right:
            if row[rk] is not None:
                lookup[row[rk]].append(row)
        joined, orphans, fanouts = [], [], []
        for row, raw in zip(source, left):
            matches = lookup.get(raw[lk], []) if raw[lk] is not None else []
            if not matches:
                orphans.append(raw["_row_id"])
                if join["kind"] == "left":
                    joined.append(
                        {
                            **row,
                            **{
                                f"{join['right']}.{k}": None
                                for k in ["_row_id"]
                                + [c["id"] for c in tables[join["right"]].columns]
                            },
                        }
                    )
            else:
                if len(matches) > 1:
                    fanouts.append(raw["_row_id"])
                for match in matches:
                    joined.append({**row, **{f"{join['right']}.{k}": v for k, v in match.items()}})
        duplicate_right = [k for k, count in right_counts.items() if count > 1]
        duplicate_left = [k for k, count in left_counts.items() if count > 1]
        join_ok = (
            not duplicate_right
            and not fanouts
            and (join["cardinality"] != "one_to_one" or not duplicate_left)
            and (not orphans or join["allow_orphans"])
        )
        expected_count = len(left) - (len(orphans) if join["kind"] == "inner" else 0)
        join_ok = join_ok and len(joined) == expected_count
        join_evidence = {
            "joins": [
                {
                    **join,
                    "left_rows": len(left),
                    "right_rows": len(right),
                    "left_unique": not duplicate_left,
                    "right_unique": not duplicate_right,
                    "left_null_keys": sum(r[lk] is None for r in left),
                    "right_null_keys": sum(r[rk] is None for r in right),
                    "duplicate_left_keys": duplicate_left,
                    "duplicate_right_keys": duplicate_right,
                    "left_orphan_row_ids": orphans,
                    "fanout_left_row_ids": fanouts,
                    "right_orphan_row_ids": [
                        r["_row_id"] for r in right if r[rk] not in left_counts
                    ],
                    "expected_rows_after": expected_count,
                }
            ],
            "rows_before": len(left),
            "rows_after": len(joined),
        }
        source = joined
    filters = metric.filters + plan.filters + ([plan.time_window] if plan.time_window else [])
    rejected, kept = defaultdict(list), []

    def matches(row, f):
        value = row.get(f.column)
        if f.op in ("is_null", "not_null"):
            return (value is None) if f.op == "is_null" else (value is not None)
        if value is None:
            return False
        expected = f.value
        if f.kind == "number":
            value, expected = numeric(value), numeric(expected)
        elif f.kind == "date":
            value, expected = date.fromisoformat(value), date.fromisoformat(expected)
        if f.op == "ieq":
            # ASCII-only lower() equality is portable between Python and DuckDB.
            if not value.isascii() or not expected.isascii():
                raise EngineError(
                    "Non-ASCII case matching needs an explicit reviewed normalization."
                )
            return value.lower() == expected.lower()
        return {
            "eq": lambda: value == expected,
            "ne": lambda: value != expected,
            "gt": lambda: value > expected,
            "ge": lambda: value >= expected,
            "lt": lambda: value < expected,
            "le": lambda: value <= expected,
        }[f.op]()

    for row in source:
        for i, f in enumerate(filters):
            if not matches(row, f):
                rejected[f"filter_{i}:{f.column}:{f.op}:{f.value}"].append(
                    {a: row.get(a + "._row_id") for a in tables}
                )
                break
        else:
            kept.append(row)
    groups = defaultdict(list)
    if not plan.group_by:
        groups[()] = []
    for row in kept:
        groups[tuple(row.get(g) for g in plan.group_by)].append(row)
    lineage = []
    result = []
    null_values = 0
    factor = numeric(metric.conversion.rate) if metric.conversion else Decimal(1)
    with localcontext() as context:
        context.prec = 80
        for key, rows in groups.items():
            values = [
                numeric(r[metric.table + "." + metric.column])
                for r in rows
                if metric.column and r.get(metric.table + "." + metric.column) is not None
            ]
            null_values += len(rows) - len(values) if metric.column else 0
            if metric.aggregate == "count":
                value = Decimal(len(rows))
            elif not values:
                value = None
            elif metric.aggregate == "sum":
                value = sum(values, Decimal(0))
            elif metric.aggregate == "mean":
                value = sum(values, Decimal(0)) / Decimal(len(values))
            elif metric.aggregate == "min":
                value = min(values)
            else:
                value = max(values)
            item = {f"g{i}": v for i, v in enumerate(key)}
            item["value"] = format(value * factor, "f") if value is not None else None
            result.append(item)
            lineage.append(
                {
                    "group": list(key),
                    "row_ids": [{a: row.get(a + "._row_id") for a in tables} for row in rows],
                }
            )
    result.sort(
        key=lambda r: tuple(
            (r.get(f"g{i}") is not None, r.get(f"g{i}") or "") for i in range(len(plan.group_by))
        )
    )
    row_evidence = {
        "rows_in": len(source),
        "rows_filtered": sum(len(v) for v in rejected.values()),
        "rows_out": len(kept),
        "result_rows": len(result),
        "null_measure_rows": null_values,
        "filtered_reasons": dict(rejected),
        "lineage": lineage,
    }
    return result, check("join_safety", join_ok, join_evidence, applicable=bool(join)), row_evidence


def same(actual, expected):
    if len(actual) != len(expected):
        return False
    for left, right in zip(actual, expected):
        if set(left) != set(right):
            return False
        for key in left:
            a, b = left[key], right[key]
            if key == "value" and a is not None and b is not None:
                try:
                    a, b = Decimal(str(a)), Decimal(str(b))
                except Exception:
                    return False
                # DuckDB AVG uses floating point. This is displayed, never called exact agreement.
                if a != b:
                    return False
            elif a != b:
                return False
    return True


def verify_result(actual, expected, metric, accounting, table):
    checks = [
        check(
            "recomputation",
            same(actual, expected),
            {
                "independent_result": expected,
                "method": "Python Decimal row iteration vs DuckDB aggregate; exact equality required",
            },
        ),
        check(
            "row_accounting",
            accounting["rows_in"] == accounting["rows_filtered"] + accounting["rows_out"],
            accounting,
        ),
    ]
    values = [Decimal(str(r["value"])) for r in actual if r.get("value") is not None]
    source_values = [
        numeric(r[metric.column])
        for r in table.rows
        if metric.column and r[metric.column] is not None
    ]
    with localcontext() as context:
        context.prec = 80
        raw_total = sum(source_values, Decimal(0)) if metric.column else Decimal(len(table.rows))
        scoped = sum((Decimal(r["value"]) for r in expected if r["value"] is not None), Decimal(0))
        total = sum(values, Decimal(0))
    additive = metric.aggregate in ("sum", "count")
    evidence = {
        "approved_column_total": format(raw_total, "f"),
        "scoped_total": format(scoped, "f"),
        "result_grand_total": format(total, "f"),
        "scope_note": "Raw total includes all approved rows; scoped total applies explicit filters, join and currency rate.",
        "currency_conversion": metric.conversion.model_dump() if metric.conversion else None,
    }
    approved_profile_total = raw_total
    if metric.column:
        p = next(c for c in profile(table)["columns"] if c["id"] == metric.column)
        if p.get("numeric"):
            approved_profile_total = Decimal(p["numeric"]["sum"])
    evidence["approved_profile_total"] = format(approved_profile_total, "f")
    if metric.aggregate == "sum":
        rate = numeric(metric.conversion.rate) if metric.conversion else Decimal(1)
        with localcontext() as context:
            context.prec = 80
            evidence["excluded_or_unmatched_source_total"] = format(raw_total - scoped / rate, "f")
    checks.append(
        check(
            "reconciliation",
            total == scoped and raw_total == approved_profile_total,
            evidence,
            applicable=additive,
        )
    )
    checks.append(
        check(
            "known_figure",
            total == numeric(metric.known_figure) if metric.known_figure is not None else True,
            {"reviewer_figure": metric.known_figure, "computed_total": format(total, "f")},
            applicable=metric.known_figure is not None and additive,
        )
    )
    issues = []
    if not actual or not values or accounting["rows_out"] == 0:
        issues.append("Empty result or no contributing numeric values.")
    if metric.nonnegative and any(v < 0 for v in values):
        issues.append("Negative result conflicts with the confirmed nonnegative definition.")
    if metric.percentage and any(v < 0 or v > 100 for v in values):
        issues.append("Result outside the confirmed percentage range.")
    if metric.shares and total != 100:
        issues.append("Confirmed shares do not sum to a whole percentage.")
    checks.append(check("sanity", not issues, {"issues": issues, "definition_bounds_only": True}))
    return checks


def fact_catalog(result, accounting):
    facts = {}
    for i, row in enumerate(result):
        for column, value in row.items():
            facts[f"result.{i}.{column}"] = value
    for key in ("rows_in", "rows_filtered", "rows_out", "result_rows", "null_measure_rows"):
        facts[f"accounting.{key}"] = accounting[key]
    return facts


TOKEN = re.compile(r"\{\{([a-zA-Z0-9_.]+)\}\}")
DIGITS = re.compile(r"(?<![\w.])[+-]?(?:\d[\d,]*)(?:\.\d+)?(?:[eE][+-]?\d+)?")
WORDS = re.compile(
    r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|lakh|crore|half|double|triple)\b",
    re.I,
)


# Fixed grammatical shells prevent numeric assertions hidden in unrecognized languages,
# encodings or prose. The model selects evidence and a shell; code inserts every value.
FACT_SHELLS = {
    "The executed result is {fact}.",
    "The returned group total is {fact}.",
    "The executed value for {fact} is {fact}.",
    "Computed result {fact}.",
    "Total {fact}.",
    "Computed value: {fact}.",
    "{fact}: {fact}.",
    "Rows included: {fact}; rows filtered: {fact}.",
}
HYPOTHESIS_SHELLS = {"Further review may be needed.", "This result may need source confirmation."}


def validate_explanation(explanation, facts):
    claims, failures = [], []
    for claim in explanation.claims:
        refs = claim.references
        if any(r not in facts for r in refs):
            failures.append("Unknown executed fact reference.")
            continue
        placeholder_refs = TOKEN.findall(claim.text)
        if any(r not in refs for r in placeholder_refs):
            failures.append("A placeholder was not linked to its evidence.")
            continue
        text_without_refs = TOKEN.sub("", claim.text)
        # Numbers are rendered only from explicit executed references, never literal model text.
        if any(ch.isnumeric() for ch in text_without_refs) or WORDS.search(text_without_refs):
            failures.append(
                "Explanation contains an unverified numeric claim; use executed fact placeholders."
            )
            continue
        if claim.label == "CORRELATION":
            failures.append("A correlation statistic has not been computed by this aggregate plan.")
            continue
        if claim.label == "FACT" and re.search(
            r"\b(caused|causes|because|due to|proves)\b", claim.text, re.I
        ):
            failures.append("Causal statements cannot be represented as aggregate facts.")
            continue
        shell = TOKEN.sub("{fact}", claim.text)
        allowed = HYPOTHESIS_SHELLS if claim.label == "HYPOTHESIS" else FACT_SHELLS
        if shell not in allowed:
            failures.append(
                "Unverifiable prose is rejected; choose an approved explanation shell and executed references."
            )
            continue
        claims.append(
            {
                "label": claim.label,
                "text": TOKEN.sub(lambda m: str(facts[m[1]]), claim.text),
                "references": refs,
            }
        )
    return claims if not failures else [], check(
        "number_match",
        not failures,
        {"failures": failures, "claims_checked": len(explanation.claims)},
    )
