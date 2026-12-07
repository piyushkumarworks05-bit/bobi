"""Deterministic observations, never business definitions or automatic correction."""

import functools
from collections import Counter, defaultdict
from datetime import datetime
import re

from .errors import EngineError
from .ingestion import RawTable
from .numbers import NUMBER, exact_sum, number, render


def _date_formats(value):
    return list(_date_formats_cached(value))


@functools.lru_cache(maxsize=65536)
def _date_formats_cached(value):
    formats = []
    for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d"):
        # Each pattern contains a literal separator; skip the slow parse when it cannot match.
        if ("/" if "/" in fmt else "-") not in value:
            continue
        try:
            datetime.strptime(value, fmt)
            formats.append(fmt)
        except ValueError:
            pass
    try:
        if "T" in value or (len(value) > 10 and " " in value):
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            formats.append("ISO datetime (timezone retained if present)")
    except ValueError:
        pass
    return tuple(formats)


def _flag(code, column, ids, message, suggested_default="leave unchanged; ask the source owner"):
    return {
        "code": code,
        "column_id": column,
        "row_ids": ids,
        "count": len(ids),
        "message": message,
        "suggested_default": suggested_default,
        "classification": "fact",
        "resolution": "unresolved",
    }


def profile(table: RawTable):
    row_ids = [r["_row_id"] for r in table.rows]
    cols, flags = [], list(table.structural_flags)
    grouped = defaultdict(list)
    for row in table.rows:
        grouped[tuple(row[c["id"]] for c in table.columns)].append(row["_row_id"])
    duplicate_groups = [ids for ids in grouped.values() if len(ids) > 1]
    if duplicate_groups:
        flags.append(
            {
                "code": "duplicate_rows",
                "classification": "fact",
                "groups": duplicate_groups,
                "excess_rows": sum(len(g) - 1 for g in duplicate_groups),
                "message": "Exact duplicate cell values. Repeated events may be legitimate; "
                "confirm before removal.",
                "resolution": "unresolved",
            }
        )
    for col in table.columns:
        cid = col["id"]
        pairs = [(r["_row_id"], r[cid]) for r in table.rows]
        present = [(rid, v) for rid, v in pairs if v is not None and v != ""]
        nulls = [rid for rid, v in pairs if v is None]
        blanks = [rid for rid, v in pairs if v == ""]
        whitespace = [rid for rid, v in present if not v.strip()]
        counts = Counter(v for _, v in pairs if v is not None)
        numeric, dates = [], []
        format_counts = Counter()
        ambiguous = []
        leading_zero = []
        unsupported_numbers = []
        invalid_dates = []
        for rid, v in present:
            is_numeric = False
            try:
                n = number(v)
                is_numeric = True
                numeric.append((rid, n))
                format_counts["integer" if n == n.to_integral_value() else "decimal"] += 1
                if len(v) > 1 and v.startswith("0") and v[1].isdigit() and "." not in v:
                    leading_zero.append(rid)
            except EngineError:
                if NUMBER.fullmatch(v):
                    unsupported_numbers.append(rid)
            fmts = _date_formats(v)
            if fmts:
                dates.append((rid, fmts))
                format_counts.update(fmts)
            elif re.fullmatch(r"(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})", v):
                invalid_dates.append(rid)
            if "%d/%m/%Y" in fmts and "%m/%d/%Y" in fmts:
                a = datetime.strptime(v, "%d/%m/%Y")
                b = datetime.strptime(v, "%m/%d/%Y")
                if a != b:
                    ambiguous.append(rid)
            if v.startswith(("=", "+", "-", "@")) and not is_numeric:
                format_counts["formula_like_text"] += 1
            if any(s in v for s in ("₹", "$", "€", "£", "INR", "AED")):
                format_counts["currency_looking_text"] += 1
            if isinstance(v, str) and v.startswith(("[", "{")):
                format_counts["structured_looking_text"] += 1
        variants = defaultdict(list)
        for v in counts:
            variants[v.strip().casefold()].append(v)
        variants = [g for g in variants.values() if len(g) > 1]
        if numeric and len(numeric) == len(present):
            candidate_type = (
                "integer" if all(n == n.to_integral_value() for _, n in numeric) else "decimal"
            )
        elif dates and len(dates) == len(present):
            candidate_type = "date_or_datetime"
        elif "structured" in col["source_kinds"]:
            candidate_type = "structured"
        elif not present:
            candidate_type = "unknown"
        elif numeric or dates:
            candidate_type = "mixed"
        else:
            candidate_type = "text"
        numeric_stats = None
        if numeric:
            values = [v for _, v in numeric]
            numeric_stats = {
                "count": len(values),
                "min": render(min(values)),
                "max": render(max(values)),
                "sum": render(exact_sum(values)),
                "excluded_non_numeric_count": len(present) - len(values),
                "classification": "fact",
                "business_meaning": "unconfirmed",
                "interpretation": "Provisional arithmetic over strictly numeric raw cells only; "
                "no currency conversion, scaling, business filters or missing-value fill. "
                "Do not use as a business metric; even numeric IDs are included.",
            }
        if nulls:
            flags.append(
                _flag("nulls", cid, nulls, "Null values observed. Zero and unknown differ.")
            )
        if blanks:
            flags.append(
                _flag(
                    "blank_values",
                    cid,
                    blanks,
                    "Empty strings observed. Confirm zero, missing or valid blank.",
                )
            )
        if whitespace:
            flags.append(
                _flag("whitespace_only", cid, whitespace, "Whitespace-only values preserved.")
            )
        if ambiguous:
            flags.append(
                _flag(
                    "ambiguous_dates",
                    cid,
                    ambiguous,
                    "These dates support both DD/MM/YYYY and MM/DD/YYYY with different results.",
                )
            )
        if dates:
            families = set(f for _, fs in dates for f in fs)
            if "%Y-%m-%d" in families and ("%d/%m/%Y" in families or "%m/%d/%Y" in families):
                flags.append(
                    _flag(
                        "mixed_date_formats",
                        cid,
                        [r for r, _ in dates],
                        "Both slash dates and ISO dates occur. Confirm source formats explicitly.",
                    )
                )
        if numeric and len(numeric) != len(present):
            flags.append(
                _flag(
                    "mixed_numeric_text",
                    cid,
                    [r for r, _ in present],
                    "Only some nonblank values are strict numbers; a numeric total would be partial.",
                )
            )
        if leading_zero:
            flags.append(
                _flag(
                    "leading_zero_numbers",
                    cid,
                    leading_zero,
                    "Number-looking text has leading zeroes. It may be an identifier.",
                )
            )
        if unsupported_numbers:
            flags.append(
                _flag(
                    "unsupported_numeric_range",
                    cid,
                    unsupported_numbers,
                    "These cells look numeric but exceed exact-arithmetic limits. "
                    "They remain text and are excluded from numeric statistics.",
                )
            )
        if invalid_dates:
            flags.append(
                _flag(
                    "invalid_date_looking_values",
                    cid,
                    invalid_dates,
                    "These cells look like dates but are invalid under all supported "
                    "date formats. Check the source; no values were changed.",
                )
            )
        if variants:
            variant_values = {v for group in variants for v in group}
            ids = [rid for rid, v in present if v in variant_values]
            f = _flag(
                "category_variants",
                cid,
                ids,
                "Values differ by case or surrounding whitespace. Confirm whether they are equivalent.",
            )
            f["groups"] = variants
            flags.append(f)
        cols.append(
            {
                **col,
                "meaning": {"status": "unconfirmed", "source_label": col["name"]},
                "candidate_type": candidate_type,
                "physical_type": "VARCHAR (raw text)",
                "null_count": len(nulls),
                "blank_count": len(blanks),
                "whitespace_only_count": len(whitespace),
                "distinct_non_null": len(counts),
                "duplicate_non_null_values": sum(counts.values()) - len(counts),
                "distinct_values": [{"value": v, "count": n} for v, n in counts.most_common(20)],
                "distinct_values_truncated": len(counts) > 20,
                "lexical_min": min(counts) if counts else None,
                "lexical_max": max(counts) if counts else None,
                "format_counts": dict(format_counts),
                "numeric": numeric_stats,
            }
        )
    return {
        "classification": "fact",
        "stage": "preliminary_unverified",
        "table": table.name,
        "row_count": len(table.rows),
        "column_count": len(table.columns),
        "row_ids": row_ids,
        "duplicate_excess_rows": sum(len(g) - 1 for g in duplicate_groups),
        "duplicate_groups": duplicate_groups,
        "columns": cols,
        "flags": flags,
        "interpretations": table.interpretations,
        "limitations": [
            "Column meanings, units and business definitions require confirmation.",
            "Statistical/unit/business checks and the full clarification loop are later modules.",
            "Category variants cover case/whitespace, not semantic aliases such as Bombay/Mumbai.",
        ],
    }


def metrics(table):
    """Before/after facts with coverage; decimal strings are safe across JSON/JavaScript."""
    result = profile(table)
    return {
        "row_count": result["row_count"],
        "column_count": result["column_count"],
        "columns": {
            c["id"]: {
                "name": c["name"],
                "null_count": c["null_count"],
                "blank_count": c["blank_count"],
                "numeric": c["numeric"],
            }
            for c in result["columns"]
        },
    }
