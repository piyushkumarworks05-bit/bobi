"""Independent re-check of every number in a briefing.

The calculation code sums with exact decimals in Python. This module loads the same typed rows into
an in-memory DuckDB table and recomputes totals, period totals, segment totals and the
price/volume split with SQL. A number is VERIFIED only when both routes agree exactly.
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import duckdb

SCALE = 9


def _fits(value):
    return value is None or -SCALE <= Decimal(value).as_tuple().exponent


def verify(result, dimension_names):
    parsed = result["_parsed"]
    checks = []

    def record(name, expected, got):
        ok = expected == got
        checks.append({"name": name, "ok": ok, "expected": str(expected), "got": str(got)})

    if not parsed:
        return {"status": "VERIFIED", "checks": [], "reason": "No rows to check."}
    if not all(_fits(a) and _fits(q) for _, a, q, _ in parsed):
        return {
            "status": "PRELIMINARY",
            "checks": [],
            "reason": f"Some values have more than {SCALE} decimal places, so the independent "
            "check could not hold them exactly.",
        }
    con = duckdb.connect(":memory:")
    try:
        con.execute(
            "CREATE TABLE t(d DATE, m DECIMAL(38,9), q DECIMAL(38,9), s0 VARCHAR, s1 VARCHAR, s2 VARCHAR)"
        )
        rows = []
        for when, amount, qty, values in parsed:
            padded = list(values) + [None] * (3 - len(values))
            rows.append((when, amount, qty, *padded[:3]))
        con.executemany("INSERT INTO t VALUES (?,?,?,?,?,?)", rows)
        total, count = con.execute("SELECT sum(m), count(*) FROM t").fetchone()
        record("total", result["total"], total)
        record("rows used", result["rows_used"], count)
        gran = result["granularity"]
        if gran:
            sql = {
                row[0]: row[1:]
                for row in con.execute(
                    f"SELECT date_trunc('{gran}', d)::DATE, sum(m), count(*) FROM t GROUP BY 1"
                ).fetchall()
            }
            for p in result["periods"]:
                got = sql.get(p["start"], (None, None))
                record(f"period {p['label']}", (p["total"], p["rows"]), got)
            change = result["change"]
            if change:
                record(
                    "change in total",
                    change["delta"],
                    sql[change["current"]["start"]][0] - sql[change["previous"]["start"]][0],
                )
        for i, seg in enumerate(result["segments"]):
            got = dict(con.execute(f"SELECT s{i}, sum(m) FROM t GROUP BY 1").fetchall())
            for v in seg["values"]:
                record(f"{dimension_names[i]} = {v['value']}", v["total"], got.get(v["value"]))
        change = result["change"]
        if change:
            for i, seg in enumerate(change["by_segment"]):
                for v in seg["values"]:
                    for key, period in (
                        ("before", change["previous"]),
                        ("after", change["current"]),
                    ):
                        row = con.execute(
                            f"SELECT coalesce(sum(m), 0) FROM t WHERE s{i} = ? "
                            f"AND date_trunc('{gran}', d)::DATE = ?",
                            [v["value"], period["start"]],
                        ).fetchone()
                        record(f"{dimension_names[i]} = {v['value']} ({key})", v[key], row[0])
        pv = result["price_volume"]
        if pv:
            figures = {}
            for key, period in (("before", change["previous"]), ("after", change["current"])):
                figures[key] = con.execute(
                    f"SELECT sum(m), sum(q) FROM t WHERE q IS NOT NULL "
                    f"AND date_trunc('{gran}', d)::DATE = ?",
                    [period["start"]],
                ).fetchone()
            (r0, q0), (r1, q1) = figures["before"], figures["after"]
            p0, p1 = Fraction(r0) / Fraction(q0), Fraction(r1) / Fraction(q1)
            record("volume effect", pv["volume_effect"], (Fraction(q1) - Fraction(q0)) * p0)
            record("price effect", pv["price_effect"], (p1 - p0) * Fraction(q1))
    finally:
        con.close()
    ok = all(c["ok"] for c in checks)
    return {
        "status": "VERIFIED" if ok else "BLOCKED",
        "checks": checks,
        "reason": "" if ok else "Two independent calculations disagreed; nothing is shown as fact.",
    }
