"""Deeper analysis: trend and rough forecast, whether the latest change is unusual, and how customers
repeat. Everything is computed exactly (fractions), then re-checked by an independent database route
(see ``verify_deeper``). A forecast is always labelled an estimate, never a fact.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, localcontext
from fractions import Fraction

import duckdb

from . import stats
from .compute import BLANK, exact_sum, period_end, period_start  # noqa: F401
from .format import period_label

MIN_TREND_PERIODS = 4  # complete periods needed before any trend is drawn
MIN_UNUSUAL_PERIODS = 5  # latest change plus at least 3 earlier changes
MIN_CUSTOMERS = 5
STEADY_R2 = Fraction(1, 2)  # below this the totals do not follow a steady line


def _sqrt(value: Fraction) -> Fraction:
    with localcontext() as ctx:
        ctx.prec = 40
        root = (Decimal(value.numerator) / Decimal(value.denominator)).sqrt()
    return Fraction(root).limit_denominator(10**6)


def trend(periods, granularity):
    """Straight-line fit through complete period totals (exact least squares)."""
    complete = [p for p in periods if p["complete"]]
    n = len(complete)
    if n < MIN_TREND_PERIODS:
        return None
    ys = [Fraction(p["total"]) for p in complete]
    xs = [Fraction(i) for i in range(n)]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    slope = sxy / sxx
    intercept = my - slope * mx
    r2 = None if syy == 0 else sxy * sxy / (sxx * syy)
    sse = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    spread = _sqrt(sse / (n - 2))
    forecast = intercept + slope * n
    nxt = complete[-1]["end"] + timedelta(days=1)
    nxt = period_start(nxt, granularity)
    steady = r2 is not None and r2 >= STEADY_R2 and slope != 0
    # proper 95% prediction range: t value, residual spread and distance from the middle of the data
    lever = math.sqrt(1 + 1 / n + float((Fraction(n) - mx) ** 2 / sxx))
    half = Fraction(stats.t_quantile(0.95, n - 2) * float(spread) * lever).limit_denominator(10**6)
    low, high = forecast - half, forecast + half
    return {
        "periods_used": n,
        "first": complete[0]["label"],
        "last": complete[-1]["label"],
        "slope": slope,
        "intercept": intercept,
        "r2": r2,
        "steady": steady,
        "next_label": period_label(nxt, granularity),
        "forecast": forecast,
        "spread": spread,
        "low": low if low >= 0 else None,
        "high": high,
        "kind": "ESTIMATE",
        "series": [(p["label"], Fraction(p["total"])) for p in complete],
    }


def unusual_change(periods):
    """Is the latest period-to-period change bigger than every earlier one? (exact comparison)"""
    complete = [p for p in periods if p["complete"]]
    if len(complete) < MIN_UNUSUAL_PERIODS:
        return None
    totals = [Fraction(p["total"]) for p in complete]
    deltas = [b - a for a, b in zip(totals, totals[1:])]
    latest, earlier = deltas[-1], deltas[:-1]
    biggest = max(abs(d) for d in earlier)
    return {
        "label": complete[-1]["label"],
        "latest": latest,
        "earlier_count": len(earlier),
        "biggest_earlier": biggest,
        "larger_than_any": abs(latest) > biggest,
        "series": [(p["label"], t) for p, t in zip(complete, totals)],
    }


def customers(parsed, keys, periods, granularity):
    """Repeat buying, next-period retention of first-order cohorts, and concentration."""
    by_customer = defaultdict(list)
    without = 0
    for (when, amount, _q, _v), key in zip(parsed, keys):
        if key is None:
            without += 1
        elif when is not None:
            by_customer[key].append((when, amount))
    if len(by_customer) < MIN_CUSTOMERS:
        return {"enough": False, "customers": len(by_customer), "without_key": without}
    complete = {p["start"]: p for p in periods if p["complete"]}
    repeat = sum(1 for v in by_customer.values() if len(v) >= 2)
    totals = sorted((exact_sum([a for _, a in v]) for v in by_customer.values()), reverse=True)
    grand = exact_sum(totals)
    cohorts = defaultdict(lambda: [0, 0])  # first period -> [customers, ordered again next period]
    for rows in by_customer.values():
        starts = {period_start(w, granularity) for w, _ in rows}
        first = min(starts)
        nxt = (
            period_start(complete[first]["end"] + timedelta(days=1), granularity)
            if first in complete
            else None
        )
        if nxt is None or nxt not in complete:
            continue
        cohorts[first][0] += 1
        cohorts[first][1] += 1 if nxt in starts else 0
    cohort_rows = [
        {
            "label": complete[s]["label"],
            "start": s,
            "size": size,
            "kept": kept,
            "kept_pct": Fraction(kept, size) * 100,
        }
        for s, (size, kept) in sorted(cohorts.items())
    ]
    size = sum(c["size"] for c in cohort_rows)
    kept = sum(c["kept"] for c in cohort_rows)
    return {
        "enough": True,
        "customers": len(by_customer),
        "without_key": without,
        "repeat": repeat,
        "repeat_pct": Fraction(repeat, len(by_customer)) * 100,
        "cohorts": cohort_rows,
        "cohort_customers": size,
        "cohort_kept": kept,
        "cohort_kept_pct": None if not size else Fraction(kept, size) * 100,
        "top1_total": totals[0],
        "top1_pct": None if grand == 0 else Fraction(totals[0]) / Fraction(grand) * 100,
        "top5_total": exact_sum(totals[:5]),
        "top5_pct": None if grand == 0 else Fraction(exact_sum(totals[:5])) / Fraction(grand) * 100,
        "grand": grand,
    }


def analyse(result, keys, granularity):
    out = {"trend": None, "unusual": None, "customers": None}
    if not result["periods"]:
        return out
    out["trend"] = trend(result["periods"], granularity)
    out["unusual"] = unusual_change(result["periods"])
    if keys is not None:
        out["customers"] = customers(result["_parsed"], keys, result["periods"], granularity)
    return out


# ----- independent re-check ----------------------------------------------------------------------


def _close(a, b):
    a, b = float(a), float(b)
    return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))


def verify_deeper(result, keys, granularity):
    """Recompute with SQL. Returns a list of checks; any failed check blocks the briefing."""
    deeper = result.get("deeper") or {}
    checks = []

    def record(name, ok, expected, got):
        checks.append({"name": name, "ok": bool(ok), "expected": str(expected), "got": str(got)})

    con = duckdb.connect(":memory:")
    try:
        t, u = deeper.get("trend"), deeper.get("unusual")
        if t or u:
            complete = [p for p in result["periods"] if p["complete"]]
            con.execute("CREATE TABLE p(i INTEGER, y DECIMAL(38,9))")
            con.executemany(
                "INSERT INTO p VALUES (?,?)", [(i, p["total"]) for i, p in enumerate(complete)]
            )
        if t:
            slope, icpt, r2 = con.execute(
                "SELECT regr_slope(y::DOUBLE, i), regr_intercept(y::DOUBLE, i), regr_r2(y::DOUBLE, i) FROM p"
            ).fetchone()
            record("trend slope", _close(slope, t["slope"]), float(t["slope"]), slope)
            record("trend intercept", _close(icpt, t["intercept"]), float(t["intercept"]), icpt)
            if t["r2"] is not None:
                record("trend fit", _close(r2, t["r2"]), float(t["r2"]), r2)
            nn, mean_i, sxx_, syy_, sxy_ = con.execute(
                "SELECT count(*), avg(i), regr_sxx(y::DOUBLE, i), regr_syy(y::DOUBLE, i), regr_sxy(y::DOUBLE, i) FROM p"
            ).fetchone()
            s2 = max(0.0, (syy_ - sxy_ * sxy_ / sxx_) / (nn - 2))
            half = stats.t_quantile(0.95, nn - 2) * math.sqrt(s2) * math.sqrt(1 + 1 / nn + (nn - mean_i) ** 2 / sxx_)
            record("forecast range", _close(half, float(t["high"] - t["forecast"])), half, float(t["high"] - t["forecast"]))
        if u:
            n = len(complete)
            latest, biggest = con.execute(
                "WITH d AS (SELECT i, y - lag(y) OVER (ORDER BY i) AS dy FROM p) "
                "SELECT (SELECT dy FROM d WHERE i = ?), (SELECT max(abs(dy)) FROM d WHERE i < ? AND dy IS NOT NULL)",
                [n - 1, n - 1],
            ).fetchone()
            record("latest change", Fraction(latest) == u["latest"], u["latest"], latest)
            record(
                "biggest earlier change",
                Fraction(biggest) == u["biggest_earlier"],
                u["biggest_earlier"],
                biggest,
            )
        c = deeper.get("customers")
        if c and c["enough"]:
            con.execute("CREATE TABLE t(d DATE, m DECIMAL(38,9), k VARCHAR)")
            con.executemany(
                "INSERT INTO t VALUES (?,?,?)",
                [
                    (w, a, k)
                    for (w, a, _q, _v), k in zip(result["_parsed"], keys)
                    if k is not None and w is not None
                ],
            )
            gran = granularity
            n_c, rep = con.execute(
                "SELECT count(*), count(*) FILTER (WHERE n >= 2) FROM (SELECT k, count(*) n FROM t GROUP BY k)"
            ).fetchone()
            record("customers", n_c == c["customers"], c["customers"], n_c)
            record("repeat customers", rep == c["repeat"], c["repeat"], rep)
            top1, top5 = con.execute(
                "SELECT max(s), sum(s) FILTER (WHERE r <= 5) FROM "
                "(SELECT s, row_number() OVER (ORDER BY s DESC) r FROM (SELECT k, sum(m) s FROM t GROUP BY k))"
            ).fetchone()
            record(
                "top customer total",
                Fraction(top1) == Fraction(c["top1_total"]),
                c["top1_total"],
                top1,
            )
            record(
                "top five customer total",
                Fraction(top5) == Fraction(c["top5_total"]),
                c["top5_total"],
                top5,
            )
            step = "INTERVAL 1 MONTH" if gran == "month" else "INTERVAL 7 DAY"
            rows = con.execute(
                f"""
                WITH a AS (SELECT DISTINCT k, date_trunc('{gran}', d)::DATE AS s FROM t),
                     f AS (SELECT k, min(s) AS first FROM a GROUP BY k)
                SELECT f.first, count(*), count(*) FILTER (WHERE EXISTS (
                    SELECT 1 FROM a WHERE a.k = f.k AND a.s = (f.first + {step})::DATE))
                FROM f GROUP BY f.first ORDER BY f.first
                """
            ).fetchall()
            sql = {first: (size, kept) for first, size, kept in rows}
            for cohort in c["cohorts"]:
                record(
                    f"cohort {cohort['label']}",
                    sql.get(cohort["start"]) == (cohort["size"], cohort["kept"]),
                    (cohort["size"], cohort["kept"]),
                    sql.get(cohort["start"]),
                )
    finally:
        con.close()
    return checks
