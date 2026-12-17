"""Link a second table (for example customers) so a briefing can group by its columns.

A link is a many-to-one lookup: every row of the main table looks up at most one row of the other
table by a key. The main table's rows are never added, dropped or repeated, so totals cannot be
multiplied. A key that is not unique in the other table is refused. Rows with no match are counted,
shown as "(no match)", and only allowed when the person accepts them. The lookup is re-done by an
independent database join before the briefing can be VERIFIED.
"""

from __future__ import annotations

from collections import Counter

import duckdb

from ..errors import EngineError

NO_MATCH = "(no match)"
MAX_LINKS = 2
MAX_LINK_COLUMNS = 3


def key_of(value):
    """One exact, case-sensitive key: surrounding spaces ignored, empty means no key."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def linked_id(right, column):
    return f"{right}.{column}"


def check_link(left_rows, right_rows, left_key, right_key, left_name="", right_name=""):
    """Count what the lookup would do. Raises when it could multiply or mix up rows."""
    right_keys = [key_of(r.get(right_key)) for r in right_rows]
    counts = Counter(k for k in right_keys if k is not None)
    duplicated = sorted(k for k, n in counts.items() if n > 1)
    if duplicated:
        shown = ", ".join(repr(k) for k in duplicated[:3])
        raise EngineError(
            f"'{right_name or right_key}' is not unique: {len(duplicated):,} value(s) appear more "
            f"than once (for example {shown}). Linking would repeat rows and inflate totals, so "
            "this link is refused. Remove the duplicates or choose another key."
        )
    left_keys = [key_of(r.get(left_key)) for r in left_rows]
    with_key = [k for k in left_keys if k is not None]
    matched = sum(1 for k in with_key if k in counts)
    used = {k for k in with_key if k in counts}
    return {
        "left_rows": len(left_rows),
        "left_without_key": len(left_keys) - len(with_key),
        "matched": matched,
        "orphans": len(left_rows) - matched,
        "right_rows": len(right_rows),
        "right_without_key": len(right_keys) - sum(counts.values()),
        "right_unused": len(counts) - len(used),
        "rows_after": len(left_rows),
        "right_key_unique": True,
    }


def apply_links(rows, tables, links):
    """Return copies of the main rows with the linked columns added, plus one report per link."""
    out = [dict(r) for r in rows]
    reports = []
    for link in links:
        right = tables[link["right_table"]]
        report = check_link(
            rows,
            right.rows,
            link["left_key"],
            link["right_key"],
            right_name=_name(right, link["right_key"]),
        )
        if report["orphans"] and not link["accept_orphans"]:
            raise EngineError(
                f"{report['orphans']:,} of {report['left_rows']:,} rows have no match in "
                f"'{link['right_table']}'. Confirm that you accept them (they are shown as "
                f"'{NO_MATCH}') or fix the keys."
            )
        lookup = {key_of(r.get(link["right_key"])): r for r in right.rows}
        lookup.pop(None, None)
        for row, src in zip(out, rows):
            hit = lookup.get(key_of(src.get(link["left_key"])))
            for column in link["columns"]:
                value = hit.get(column) if hit else None
                row[linked_id(link["right_table"], column)] = (
                    value if hit and (value or "").strip() else (None if hit else NO_MATCH)
                )
        reports.append({**report, "right_table": link["right_table"]})
    return out, reports


def _name(table, column):
    for c in table.columns:
        if c["id"] == column:
            return c["name"]
    return column


def verify_links(rows, linked_rows, tables, links):
    """Redo each lookup as a database LEFT JOIN and compare it with what was attached."""
    checks = []

    def record(name, expected, got):
        checks.append(
            {"name": name, "ok": expected == got, "expected": str(expected), "got": str(got)}
        )

    record("linked rows equal main rows", len(rows), len(linked_rows))
    if len(rows) != len(linked_rows):
        return checks  # nothing can be compared row by row
    for link in links:
        right = tables[link["right_table"]]
        con = duckdb.connect(":memory:")
        try:
            con.execute("CREATE TABLE l(i INTEGER, k VARCHAR)")
            con.executemany(
                "INSERT INTO l VALUES (?,?)",
                [(i, key_of(r.get(link["left_key"]))) for i, r in enumerate(rows)],
            )
            cols = link["columns"]
            con.execute(
                "CREATE TABLE r(k VARCHAR, "
                + ", ".join(f"c{j} VARCHAR" for j in range(len(cols)))
                + ")"
            )
            con.executemany(
                "INSERT INTO r VALUES (?" + ",?" * len(cols) + ")",
                [
                    (key_of(r.get(link["right_key"])), *[r.get(c) for c in cols])
                    for r in right.rows
                    if key_of(r.get(link["right_key"])) is not None
                ],
            )
            joined = con.execute(
                "SELECT l.i, r.k IS NOT NULL, "
                + ", ".join(f"r.c{j}" for j in range(len(cols)))
                + " FROM l LEFT JOIN r ON l.k = r.k ORDER BY l.i"
            ).fetchall()
        finally:
            con.close()
        record(f"{link['right_table']}: one result per main row", len(rows), len(joined))
        wrong = 0
        for i, hit, *values in joined:
            for column, value in zip(cols, values):
                got = linked_rows[i][linked_id(link["right_table"], column)]
                want = (value if (value or "").strip() else None) if hit else NO_MATCH
                wrong += got != want
        record(f"{link['right_table']}: attached values match", 0, wrong)
    return checks
