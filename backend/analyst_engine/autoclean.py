"""Guided cleaning: look at the current table and PROPOSE plain cleaning steps for a person to review.

Nothing is changed here. ``plan`` lists what looks wrong and why; ``steps_for`` turns the items a
person selected into the ordinary cleaning steps, which then go through the normal preview and
explicit approval (a new version, always restorable). The proposals are built only from the
declarative cleaning operations, so they can never run code.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter

from .cleaning import to_number_text
from .errors import EngineError
from .numbers import number

MISSING_TOKENS = {
    "n/a",
    "na",
    "n.a.",
    "none",
    "null",
    "nil",
    "-",
    "--",
    "?",
    "tbd",
    "tba",
    "unknown",
    "nan",
    "#n/a",
}
TOTAL_WORDS = {"total", "grand total", "subtotal", "sub total", "sum", "grand-total", "total:"}
SYMBOLS = ["₹", "Rs.", "Rs", "INR", "USD", "$", "€", "£", "/-", "%"]
MIN_SHARE = 0.6
MAX_EXAMPLES = 3
MAX_CATEGORIES = 200

_PATTERNS = [
    (re.compile(r"^\d{4}-\d{2}-\d{2}$"), "iso"),
    (re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"), "slash"),
    (re.compile(r"^\d{1,2}-\d{1,2}-\d{4}$"), "dash"),
    (re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}$"), "dot"),
    (re.compile(r"^\d{1,2}-[A-Za-z]{3}-\d{4}$"), "dmony"),
    (re.compile(r"^\d{1,2} [A-Za-z]{3} \d{4}$"), "d mon y"),
    (re.compile(r"^[A-Za-z]{3} \d{1,2}, \d{4}$"), "mon d, y"),
]
_FIXED = {"dot": "%d.%m.%Y", "dmony": "%d-%b-%Y", "d mon y": "%d %b %Y", "mon d, y": "%b %d, %Y"}


def _is_number(v):
    try:
        number(v)
        return True
    except EngineError:
        return False


def _blank(v):
    return v is None or not str(v).strip()


def _date_kind(v):
    for rx, name in _PATTERNS:
        if rx.match(v.strip()):
            return name
    return None


def _date_format(kind, value, day_first):
    if kind == "slash":
        return "%d/%m/%Y" if day_first else "%m/%d/%Y"
    if kind == "dash":
        return "%d-%m-%Y" if day_first else "%m-%d-%Y"
    return _FIXED[kind]


def _valid(value, fmt):
    try:
        dt.datetime.strptime(value.strip(), fmt)
        return True
    except ValueError:
        return False


def _item(kind, column, name, title, why, rows, steps, default, examples=(), risk="low", note=""):
    return {
        "id": f"{kind}:{column}" if column else kind,
        "kind": kind,
        "column": column,
        "column_name": name,
        "title": title,
        "why": why,
        "rows_affected": rows,
        "examples": [{"before": b, "after": a} for b, a in list(examples)[:MAX_EXAMPLES]],
        "steps": steps,
        "default_selected": default,
        "risk": risk,
        "note": note,
        "phase": {
            "rename": 0,
            "totals": 1,
            "missing": 2,
            "money": 3,
            "date": 4,
            "text": 5,
            "similar": 6,
            "dedupe": 9,
        }[kind.split("_")[0]],
    }


def _total_rows(table):
    ids = []
    for row in table.rows:
        first = next(
            (str(row[c["id"]]).strip() for c in table.columns if not _blank(row[c["id"]])), None
        )
        if first is not None and first.casefold() in TOTAL_WORDS:
            ids.append(row["_row_id"])
    return ids


def _money(table, col, rows):
    vals = [(r["_row_id"], str(r[col["id"]])) for r in rows if not _blank(r[col["id"]])]
    if len(vals) < 5:
        return None
    strict = [x for x in vals if _is_number(x[1].strip())]
    missing = [x for x in vals if x[1].strip().casefold() in MISSING_TOKENS]
    rest = [x for x in vals if x not in strict and x not in missing]
    text = [(i, v, to_number_text(v, SYMBOLS)) for i, v in rest]
    convertible = [t for t in text if t[2] is not None]
    other = [t for t in text if t[2] is None]
    base = len(vals) - len(missing)
    if (
        base == 0
        or not (convertible or missing)
        or (len(strict) + len(convertible)) / base < MIN_SHARE
        or len(strict) + len(convertible) == 0
    ):
        return None
    if not convertible and not (missing and len(strict) / base >= MIN_SHARE):
        return None
    strip = [s for s in SYMBOLS if any(s in v for _, v, _ in convertible)]
    out = []
    if missing:
        tokens = sorted({v for _, v in missing})
        ids = [i for i, _ in missing]
        out.append(
            _item(
                "missing",
                col["id"],
                col["name"],
                f"Blank out placeholders in {col['name']}",
                f"{len(ids)} cells hold placeholders ({', '.join(repr(t) for t in tokens[:4])}) instead of a number.",
                len(ids),
                [
                    {
                        "op": "fill_missing",
                        "column": col["id"],
                        "args": {"tokens": tokens, "value": None},
                        "reason": f"Reviewer confirmed {', '.join(tokens[:4])} in {col['name']} mean no value",
                    }
                ],
                True,
                [(t, "(blank)") for t in tokens],
            )
        )
    if convertible:
        note = ""
        if "%" in strip:
            note = "Percent signs are removed: 12% becomes 12 (percent points), not 0.12."
        if other:
            note += f" {len(other)} cells still cannot be read as numbers (for example {other[0][1]!r}) and are left as they are."
        steps = [
            {
                "op": "to_number",
                "column": col["id"],
                "row_ids": [i for i, _, _ in convertible],
                "args": {"strip": strip},
                "reason": f"Reviewer confirmed {col['name']} holds amounts written with symbols or separators",
            }
        ]
        out.append(
            _item(
                "money",
                col["id"],
                col["name"],
                f"Turn {col['name']} into plain numbers",
                f"{len(convertible)} cells are written as text such as {convertible[0][1]!r}; they cannot be added up until converted.",
                len(convertible),
                steps,
                True,
                [(v, n) for _, v, n in convertible],
                note=note.strip(),
                risk="check" if other else "low",
            )
        )
    return out


def _dates(table, col, rows, day_first):
    vals = [(r["_row_id"], str(r[col["id"]]).strip()) for r in rows if not _blank(r[col["id"]])]
    if len(vals) < 5:
        return None
    kinds = [(i, v, _date_kind(v)) for i, v in vals]
    dated = [k for k in kinds if k[2]]
    non_iso = [k for k in dated if k[2] != "iso"]
    if not non_iso or len(dated) / len(vals) < MIN_SHARE:
        return None
    groups, invalid = {}, []
    for i, v, k in non_iso:
        fmt = _date_format(k, v, day_first)
        (groups.setdefault(fmt, []) if _valid(v, fmt) else invalid).append((i, v))
    numeric = [v for _, v, k in non_iso if k in ("slash", "dash")]
    first_big = sum(int(re.split(r"[/-]", v)[0]) > 12 for v in numeric)
    second_big = sum(int(re.split(r"[/-]", v)[1]) > 12 for v in numeric)
    hint = (
        "day_first"
        if first_big and not second_big
        else "month_first"
        if second_big and not first_big
        else "mixed"
        if first_big and second_big
        else "unclear"
    )
    out = []
    missing = [(i, v) for i, v, k in kinds if not k and v.casefold() in MISSING_TOKENS]
    unknown = [(i, v) for i, v, k in kinds if not k and v.casefold() not in MISSING_TOKENS]
    steps = []
    ex = []
    for fmt, items in sorted(groups.items()):
        steps.append(
            {
                "op": "parse_date",
                "column": col["id"],
                "row_ids": [i for i, _ in items],
                "args": {"formats": [fmt]},
                "reason": f"Reviewer confirmed these {col['name']} values are written as {fmt}",
            }
        )
        ex += [(v, dt.datetime.strptime(v, fmt).date().isoformat()) for _, v in items[:2]]
    n = sum(len(v) for v in groups.values())
    if steps:
        why = f"{n} dates are written in {len(groups)} different layouts; the analysis needs one layout (year-month-day)."
        if hint in ("unclear", "mixed"):
            why += " Slash dates such as 05/06/2026 could be day-first or month-first."
        out.append(
            _item(
                "date",
                col["id"],
                col["name"],
                f"Standardise dates in {col['name']}",
                why,
                n,
                steps,
                True,
                ex,
                risk="check" if hint in ("unclear", "mixed") else "low",
                note=f"Detected: {hint.replace('_', ' ')}.",
            )
        )
    if missing:
        tokens = sorted({v for _, v in missing})
        out.append(
            _item(
                "missing",
                col["id"],
                col["name"],
                f"Blank out placeholders in {col['name']}",
                f"{len(missing)} cells hold placeholders ({', '.join(map(repr, tokens[:4]))}) instead of a date.",
                len(missing),
                [
                    {
                        "op": "fill_missing",
                        "column": col["id"],
                        "args": {"tokens": tokens, "value": None},
                        "reason": f"Reviewer confirmed {', '.join(tokens[:4])} in {col['name']} mean no date",
                    }
                ],
                True,
                [(t, "(blank)") for t in tokens],
            )
        )
    if invalid:
        out.append(
            _item(
                "missing_invalid",
                col["id"],
                col["name"],
                f"Blank out dates that do not exist in {col['name']}",
                f"{len(invalid)} values such as {invalid[0][1]!r} are not real calendar dates.",
                len(invalid),
                [
                    {
                        "op": "set_value",
                        "column": col["id"],
                        "row_ids": [i for i, _ in invalid],
                        "args": {"value": None},
                        "reason": f"Reviewer confirmed these {col['name']} values are not real dates",
                    }
                ],
                False,
                [(v, "(blank)") for _, v in invalid],
                risk="check",
            )
        )
    return {"items": out, "hint": hint, "unknown": len(unknown), "numeric_slash": bool(numeric)}


ALIASES = {
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "calcutta": "kolkata",
    "madras": "chennai",
    "new delhi": "delhi",
    "gurgaon": "gurugram",
    "poona": "pune",
    "baroda": "vadodara",
    "trivandrum": "thiruvananthapuram",
    "cochin": "kochi",
}


def _similar(table, col, rows):
    """Distinct values that probably name the same thing (known alternative names, or one typo apart)."""
    import difflib

    counts = Counter(str(r[col["id"]]).strip() for r in rows if not _blank(r[col["id"]]))
    if not (2 <= len(counts) <= 60) or any(ch.isdigit() for v in counts for ch in v):
        return []
    by_fold = {}
    for v, n in counts.items():
        by_fold.setdefault(v.casefold(), Counter())[v] += n
    totals = {k: sum(c.values()) for k, c in by_fold.items()}
    mapping, seen = {}, set()
    keys = sorted(totals, key=lambda k: (-totals[k], k))
    for k in keys:
        if k in seen:
            continue
        for other in keys:
            if other == k or other in seen or other in mapping:
                continue
            alias = ALIASES.get(other) == k or ALIASES.get(k) == other
            close = (
                len(other) > 4
                and len(k) > 4
                and difflib.SequenceMatcher(None, k, other).ratio() >= 0.88
            )
            if alias or close:
                if alias:
                    keep, drop = (k, other) if ALIASES.get(other) == k else (other, k)
                else:
                    keep, drop = (k, other) if totals[k] >= totals[other] else (other, k)
                forms = by_fold[keep]
                best = sorted(
                    forms,
                    key=lambda f: (
                        -forms[f] * (1.5 if f not in (f.lower(), f.upper()) else 1.0),
                        f,
                    ),
                )[0]
                for form in by_fold[drop]:
                    mapping[form] = best
                seen.add(drop)
    if not mapping:
        return []
    return [
        _item(
            "similar",
            col["id"],
            col["name"],
            f"Merge similar names in {col['name']}",
            f"{len(mapping)} value(s) look like another name for the same thing (for example {next(iter(mapping))!r} and {next(iter(mapping.values()))!r}). Check each pair before approving.",
            sum(counts[f] for f in mapping if f in counts),
            [
                {
                    "op": "replace_values",
                    "column": col["id"],
                    "args": {"mapping": mapping},
                    "reason": f"Reviewer confirmed these {col['name']} names mean the same place or thing",
                }
            ],
            False,
            list(mapping.items()),
            risk="check",
        )
    ]


def _text(table, col, rows):
    vals = [str(r[col["id"]]) for r in rows if not _blank(r[col["id"]])]
    if not vals or sum(_is_number(v.strip()) for v in vals) / len(vals) > 0.5:
        return []
    out = []
    padded = [v for v in vals if v != v.strip()]
    steps = []
    if padded:
        steps.append(
            {
                "op": "trim",
                "column": col["id"],
                "args": {},
                "reason": f"Reviewer confirmed surrounding spaces in {col['name']} are accidental",
            }
        )
    stripped = [v.strip() for v in vals]
    groups = {}
    for v in stripped:
        groups.setdefault(v.casefold(), Counter())[v] += 1
    mapping = {}
    if len(groups) <= MAX_CATEGORIES:
        for forms in groups.values():
            if len(forms) > 1:
                best = sorted(
                    forms,
                    key=lambda f: (
                        -forms[f] * (1.5 if f not in (f.lower(), f.upper()) else 1.0),
                        f,
                    ),
                )[0]
                mapping.update({f: best for f in forms if f != best})
    if mapping:
        steps.append(
            {
                "op": "replace_values",
                "column": col["id"],
                "args": {"mapping": mapping},
                "reason": f"Reviewer confirmed these {col['name']} spellings mean the same thing",
            }
        )
    if steps:
        n = len(padded) + sum(
            c for forms in groups.values() for f, c in forms.items() if f in mapping
        )
        why = []
        if padded:
            why.append(f"{len(padded)} values have extra spaces")
        if mapping:
            why.append(
                f"{len(mapping)} spellings differ only by capital letters (they will be merged into the most common spelling)"
            )
        out.append(
            _item(
                "text",
                col["id"],
                col["name"],
                f"Tidy values in {col['name']}",
                "; ".join(why) + ".",
                n,
                steps,
                True,
                [(a, b) for a, b in list(mapping.items())[:3]] or [(padded[0], padded[0].strip())],
            )
        )
    return out


def plan(table, day_first=True):
    """Everything that looks wrong, as reviewable items (nothing is applied)."""
    items, notes, questions = [], [], []
    ids_total = _total_rows(table)
    skip = set(ids_total)
    rows = [r for r in table.rows if r["_row_id"] not in skip]
    for c in table.columns:
        if c["name"] != c["name"].strip():
            items.append(
                _item(
                    "rename",
                    c["id"],
                    c["name"],
                    f"Remove stray spaces from the column name '{c['name'].strip()}'",
                    "A trailing space in a column name causes lookups to fail later.",
                    0,
                    [
                        {
                            "op": "rename",
                            "column": c["id"],
                            "args": {"name": c["name"].strip()},
                            "reason": "Reviewer confirmed the spaces in the column name are accidental",
                        }
                    ],
                    True,
                    [(c["name"], c["name"].strip())],
                )
            )
    if ids_total:
        items.append(
            _item(
                "totals",
                None,
                None,
                "Remove total rows",
                f"{len(ids_total)} row(s) are totals (for example a final 'Total' line). Keeping them would double every sum.",
                len(ids_total),
                [
                    {
                        "op": "drop_rows",
                        "column": table.columns[0]["id"],
                        "row_ids": ids_total,
                        "args": {},
                        "reason": "Reviewer confirmed these rows are totals, not records",
                    }
                ],
                True,
                [("Total row", "(removed)")],
                risk="check",
            )
        )
    hints = []
    for c in table.columns:
        d = _dates(table, c, rows, day_first)
        if d:
            items += d["items"]
            if d["numeric_slash"]:
                hints.append((c["name"], d["hint"]))
            continue
        m = _money(table, c, rows)
        if m:
            items += m
            continue
        items += _text(table, c, rows)
        items += _similar(table, c, rows)
    if hints:
        det = {h for _, h in hints}
        questions.append(
            {
                "id": "day_first",
                "question": "Are dates like 05/06/2026 written day first (5 June) or month first (6 May)?",
                "options": [
                    {"value": True, "label": "Day first (5 June 2026)"},
                    {"value": False, "label": "Month first (6 May 2026)"},
                ],
                "default": day_first,
                "detected": ", ".join(sorted(det)).replace("_", " "),
                "columns": [n for n, _ in hints],
            }
        )
        if "mixed" in det:
            notes.append(
                "Some date columns contain both day-first and month-first looking values. Check the examples before approving."
            )
    cols = [c["id"] for c in table.columns]
    seen, dup_ids = set(), 0
    for r in rows:
        key = tuple((str(r[c]).strip().casefold() if r[c] is not None else None) for c in cols)
        if key in seen:
            dup_ids += 1
        seen.add(key)
    if dup_ids:
        share = dup_ids / max(1, len(rows))
        items.append(
            _item(
                "dedupe",
                None,
                None,
                "Remove repeated rows",
                f"{dup_ids} rows repeat an earlier row exactly (after tidying). Repeated rows inflate every total; if the same event can truly happen twice, keep them.",
                dup_ids,
                [
                    {
                        "op": "deduplicate",
                        "args": {"columns": cols},
                        "reason": "Reviewer confirmed exact repeats are the same record exported twice",
                    }
                ],
                share <= 0.05,
                [("repeat of an earlier row", "(removed)")],
                risk="check",
            )
        )
    items.sort(key=lambda i: (i["phase"], i["column"] or ""))
    return {
        "items": items,
        "questions": questions,
        "notes": notes,
        "rows": len(table.rows),
        "columns": len(table.columns),
    }


def steps_for(table, item_ids, day_first=True):
    p = plan(table, day_first)
    by = {i["id"]: i for i in p["items"]}
    unknown = [i for i in item_ids if i not in by]
    if unknown:
        raise EngineError("Some chosen cleaning items no longer apply. Reload the list.")
    chosen = sorted(
        (by[i] for i in dict.fromkeys(item_ids)), key=lambda i: (i["phase"], i["column"] or "")
    )
    steps = [s for it in chosen for s in it["steps"]]
    if not steps:
        raise EngineError("Choose at least one cleaning item.")
    if len(steps) > 50:
        raise EngineError("That is more than 50 steps. Apply them in two rounds.")
    return steps
