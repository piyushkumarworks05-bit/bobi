"""A small declarative transformation language. It cannot run arbitrary code or SQL."""

from copy import deepcopy
from datetime import datetime

from .errors import EngineError
from .numbers import multiply, number, render
from .profiling import metrics

OPS = {
    "trim": set(),
    "casefold": set(),
    "replace_values": {"mapping"},
    "set_value": {"value"},
    "fill_missing": {"tokens", "value"},
    "scale": {"factor"},
    "parse_date": {"formats"},
    "to_number": {"strip"},
    "rename": {"name"},
    "drop_rows": set(),
    "deduplicate": {"columns"},
}


DATE_FORMATS = (
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%Y-%m-%d",
    "%d-%b-%Y",
    "%d-%m-%Y",
    "%m-%d-%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%b %d, %Y",
)
_MINUS = str.maketrans({"\u2212": "-", "\u00a0": " ", "\u202f": " "})


def to_number_text(value, strip):
    """Turn text such as '₹1,23,456.50' or '(250)' into a plain number string, or None if it cannot."""
    text = value.translate(_MINUS).strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    for token in sorted(strip, key=len, reverse=True):
        text = text.replace(token, "")
    text = text.replace(",", "").replace(" ", "").strip()
    if text.startswith("+"):
        text = text[1:]
    if text.endswith("-") and text[:-1].replace(".", "", 1).isdigit():
        text, negative = text[:-1], not negative
    body = text[1:] if text.startswith("-") else text
    if not body or not body.replace(".", "", 1).isdigit() or body.startswith("."):
        return None
    if negative:
        text = body if text.startswith("-") else "-" + body
    try:
        return render(number(text))
    except EngineError:
        return None


def _validate(step, table):
    if not isinstance(step, dict) or set(step) - {"op", "column", "row_ids", "args", "reason"}:
        raise EngineError("A step must have op, reason and optional column, row_ids and args.")
    if step.get("op") not in OPS:
        raise EngineError(f"Unsupported cleaning operation. Choose from {sorted(OPS)}.")
    if not isinstance(step.get("reason"), str) or not step["reason"].strip():
        raise EngineError("Every step needs a reason in plain language.")
    op = step["op"]
    args = step.get("args", {})
    if not isinstance(args, dict) or set(args) != OPS[op]:
        raise EngineError(f"{op} requires exactly these arguments: {sorted(OPS[op])}.")
    cids = {c["id"] for c in table.columns}
    if op not in ("drop_rows", "deduplicate") and step.get("column") not in cids:
        raise EngineError("Choose an existing internal column ID from the profile.")
    ids = step.get("row_ids")
    available = {r["_row_id"] for r in table.rows}
    if ids is not None and (
        not isinstance(ids, list)
        or not all(isinstance(x, str) for x in ids)
        or len(ids) != len(set(ids))
        or not set(ids) <= available
    ):
        raise EngineError("row_ids must contain unique existing row IDs from this step's input.")
    if op in ("set_value", "fill_missing"):
        if args["value"] is not None and not isinstance(args["value"], str):
            raise EngineError(
                "New cell values must be strings or null; numeric strings preserve precision."
            )
    if op == "replace_values" and (
        not isinstance(args["mapping"], dict)
        or not all(
            isinstance(k, str) and (v is None or isinstance(v, str))
            for k, v in args["mapping"].items()
        )
    ):
        raise EngineError("mapping must map exact source strings to strings or null.")
    if op == "fill_missing" and (
        not isinstance(args["tokens"], list)
        or not all(v is None or isinstance(v, str) for v in args["tokens"])
    ):
        raise EngineError('Choose explicit missing tokens, for example [null, ""].')
    if op == "scale":
        number(args["factor"])
    if op == "parse_date" and (
        not isinstance(args["formats"], list)
        or not args["formats"]
        or any(f not in DATE_FORMATS for f in args["formats"])
    ):
        raise EngineError(f"Choose explicit date formats from: {', '.join(DATE_FORMATS)}.")
    if op == "to_number" and (
        not isinstance(args["strip"], list)
        or len(args["strip"]) > 12
        or not all(isinstance(t, str) and 1 <= len(t) <= 8 for t in args["strip"])
    ):
        raise EngineError("strip must list up to 12 short symbols to remove, for example ['₹', 'Rs.'].")
    if op == "rename" and (not isinstance(args["name"], str) or not args["name"].strip()):
        raise EngineError("Choose a nonblank column name.")
    if op == "deduplicate" and (
        not isinstance(args["columns"], list)
        or not args["columns"]
        or not all(c in cids for c in args["columns"])
        or len(set(args["columns"])) != len(args["columns"])
    ):
        raise EngineError("Choose unique explicit columns for duplicate comparison.")
    return op, args, available if ids is None else set(ids)


def apply_step(table, step):
    op, args, ids = _validate(step, table)
    result = deepcopy(table)
    changes = []
    col = step.get("column")
    if op == "rename":
        c = next(c for c in result.columns if c["id"] == col)
        if c["name"] != args["name"]:
            changes.append(
                {
                    "row_id": None,
                    "column_id": col,
                    "before": c["name"],
                    "after": args["name"],
                    "kind": "column_name",
                }
            )
            c["name"] = args["name"]
        return result, changes
    seen = set()
    kept = []
    for row in result.rows:
        if row["_row_id"] not in ids:
            kept.append(row)
            continue
        if op == "deduplicate":
            key = tuple(row[c] for c in args["columns"])
            drop = key in seen
            seen.add(key)
        else:
            drop = op == "drop_rows"
        if drop:
            changes.append(
                {
                    "row_id": row["_row_id"],
                    "source_row": row["_source_row"],
                    "kind": "row_removed",
                    "before": deepcopy(row),
                    "after": None,
                }
            )
            continue
        if op != "deduplicate":
            before = row[col]
            after = before
            if op == "set_value":
                after = args["value"]
            elif op == "fill_missing":
                if before in args["tokens"]:
                    after = args["value"]
            elif before is not None:
                if op == "trim":
                    after = before.strip()
                elif op == "casefold":
                    after = before.casefold()
                elif op == "replace_values":
                    after = args["mapping"].get(before, before)
                elif op == "scale":
                    after = render(multiply(number(before), number(args["factor"])))
                    number(after)  # refuse results outside the supported numeric range
                elif op == "to_number":
                    after = to_number_text(before, args["strip"])
                    if after is None:
                        raise EngineError(
                            f"Value at {row['_row_id']} cannot be read as a number after removing "
                            "the approved symbols; no step applied."
                        )
                elif op == "parse_date":
                    possibilities = set()
                    for fmt in args["formats"]:
                        try:
                            possibilities.add(datetime.strptime(before, fmt).date().isoformat())
                        except ValueError:
                            pass
                    if len(possibilities) != 1:
                        raise EngineError(
                            f"Date at {row['_row_id']} has {len(possibilities)} valid "
                            "interpretations under the approved formats; no step applied."
                        )
                    after = possibilities.pop()
            if after != before:
                row[col] = after
                changes.append(
                    {
                        "row_id": row["_row_id"],
                        "source_row": row["_source_row"],
                        "column_id": col,
                        "kind": "cell",
                        "before": before,
                        "after": after,
                    }
                )
        kept.append(row)
    result.rows = kept
    # A partial-column transformation cannot declare the entire column's type.
    if op == "parse_date" and ids == {r["_row_id"] for r in table.rows}:
        metadata = next(c for c in result.columns if c["id"] == col)
        if metadata["declared_type"] != "date":
            changes.append(
                {
                    "row_id": None,
                    "column_id": col,
                    "kind": "column_type",
                    "before": metadata["declared_type"],
                    "after": "date",
                }
            )
            metadata["declared_type"] = "date"
    return result, changes


def preview_steps(table, steps):
    if not isinstance(steps, list) or not steps or len(steps) > 50:
        raise EngineError("Supply 1–50 ordered cleaning steps.")
    current = table
    logs = []
    for index, step in enumerate(steps):
        before = metrics(current)
        current, changes = apply_step(current, step)
        logs.append(
            {
                "step_index": index,
                "step": deepcopy(step),
                "before": before,
                "after": metrics(current),
                "changes": changes,
                "rows_affected": len({c["row_id"] for c in changes if c["row_id"] is not None}),
                "columns_changed": sorted({c["column_id"] for c in changes if "column_id" in c}),
            }
        )
    return current, {
        "classification": "fact",
        "before": metrics(table),
        "after": metrics(current),
        "steps": logs,
        "interpretation": "Only the listed transformations are proposed. "
        "No changes are committed until this proposal is explicitly approved.",
    }
