"""Patterns over time and over customers: seasonality, cohort retention, and customer segments (RFM).

All amounts are added exactly (fractions). Each result is re-checked from the raw rows with SQL.
Customers are counted, never named. Nothing here predicts: seasonality describes what already
happened in complete months, and says how consistent it was.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from fractions import Fraction

import duckdb

from . import words
from .compute import build_periods, exact_sum, period_start

MIN_MONTHS = 24
MIN_CUSTOMERS = 30
MIN_WEEKDAY_DAYS = 56
MAX_COHORTS = 12
MAX_OFFSET = 5
DOW = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def _contiguous_months(parsed):
    periods = [p for p in build_periods(parsed, "month") if p["complete"]]
    best, run = [], []
    for p in periods:
        if (
            run
            and (p["start"].year * 12 + p["start"].month)
            - (run[-1]["start"].year * 12 + run[-1]["start"].month)
            != 1
        ):
            run = []
        run.append(p)
        if len(run) > len(best):
            best = list(run)
    return best


def seasonality(parsed):
    """Month-of-year pattern (ratio to a centred 12-month average) and the same month last year."""
    months = _contiguous_months(parsed)
    out = {"enough": False, "months": len(months)}
    if len(months) < MIN_MONTHS:
        return out
    ys = [Fraction(p["total"]) for p in months]
    ratios = defaultdict(list)
    for i in range(6, len(ys) - 6):
        ma = (ys[i - 6] / 2 + sum(ys[i - 5 : i + 6]) + ys[i + 6] / 2) / 12
        if ma > 0:
            ratios[months[i]["start"].month].append(ys[i] / ma)
    if len(ratios) < 12:
        return out
    raw = {m: sum(r) / len(r) for m, r in ratios.items()}
    mean = sum(raw.values()) / 12
    index = {m: raw[m] / mean for m in raw}
    above = {m: sum(1 for r in ratios[m] if r > 1) for m in ratios}
    seen = {m: len(ratios[m]) for m in ratios}
    ranked = sorted(index, key=lambda m: -index[m])
    out.update(
        enough=True,
        index=index,
        years_seen=seen,
        years_above=above,
        high=ranked[0],
        low=ranked[-1],
        first=months[0]["label"],
        last=months[-1]["label"],
        series=[(p["label"], p["start"], Fraction(p["total"])) for p in months],
    )
    latest = months[-1]
    prior = next(
        (
            p
            for p in months
            if p["start"].month == latest["start"].month
            and p["start"].year == latest["start"].year - 1
        ),
        None,
    )
    if prior and Fraction(prior["total"]) != 0:
        out["yoy"] = {
            "label": latest["label"],
            "prior_label": prior["label"],
            "current": Fraction(latest["total"]),
            "prior": Fraction(prior["total"]),
            "pct": (Fraction(latest["total"]) - Fraction(prior["total"]))
            / Fraction(prior["total"])
            * 100,
        }
    return out


def weekdays(parsed):
    days = defaultdict(list)
    for when, amount, _q, _v in parsed:
        days[when].append(amount)
    if not days:
        return {"enough": False}
    first, last = min(days), max(days)
    span = (last - first).days + 1
    if span < MIN_WEEKDAY_DAYS or len(days) / span < 0.9:
        return {"enough": False, "span": span}
    per_day = {d: Fraction(exact_sum(v)) for d, v in days.items()}
    totals, counts = defaultdict(lambda: Fraction(0)), defaultdict(int)
    for d, t in per_day.items():
        totals[d.weekday()] += t
        counts[d.weekday()] += 1
    avg = {w: totals[w] / counts[w] for w in range(7) if counts[w]}
    if len(avg) < 7:
        return {"enough": False, "span": span}
    overall = sum(per_day.values(), Fraction(0)) / len(per_day)
    if overall <= 0:
        return {"enough": False, "span": span}
    return {
        "enough": True,
        "span": span,
        "days": len(per_day),
        "index": {w: avg[w] / overall for w in avg},
        "average": overall,
        "first": first,
        "last": last,
    }


def cohorts(parsed, keys):
    """For customers whose first order fell in a complete month: how many ordered again 1..5 months later."""
    periods = {p["start"]: p for p in build_periods(parsed, "month")}
    by = defaultdict(set)
    for (when, _a, _q, _v), key in zip(parsed, keys):
        if key is not None and when is not None:
            by[key].add(period_start(when, "month"))
    if len(by) < MIN_CUSTOMERS:
        return {"enough": False, "customers": len(by)}
    first = {k: min(v) for k, v in by.items()}
    groups = defaultdict(list)
    for k, s in first.items():
        if periods[s]["complete"]:
            groups[s].append(k)

    def shift(s, n):
        y, m = divmod(s.year * 12 + s.month - 1 + n, 12)
        return dt.date(y, m + 1, 1)

    rows = []
    for s in sorted(groups)[:MAX_COHORTS]:
        cells = []
        for n in range(1, MAX_OFFSET + 1):
            t = shift(s, n)
            if t not in periods or not periods[t]["complete"]:
                cells.append(None)
                continue
            cells.append(sum(1 for k in groups[s] if t in by[k]))
        rows.append(
            {"label": periods[s]["label"], "start": s, "size": len(groups[s]), "cells": cells}
        )
    rows = [r for r in rows if r["size"] >= 5]
    return {"enough": bool(rows), "customers": len(by), "rows": rows}


def rfm(parsed, keys):
    """Recent / frequent / big-spending groups. Frequency uses fixed rules; recency and spend use rank thirds."""
    cust = defaultdict(lambda: {"n": 0, "last": None, "total": []})
    for (when, amount, _q, _v), key in zip(parsed, keys):
        if key is None or when is None:
            continue
        c = cust[key]
        c["n"] += 1
        c["last"] = when if c["last"] is None or when > c["last"] else c["last"]
        c["total"].append(amount)
    if len(cust) < MIN_CUSTOMERS:
        return {"enough": False, "customers": len(cust)}
    end = max(c["last"] for c in cust.values())
    info = {
        k: {"n": c["n"], "age": (end - c["last"]).days, "total": exact_sum(c["total"])}
        for k, c in cust.items()
    }
    return {
        "enough": True,
        "customers": len(info),
        "as_of": end,
        "segments": _segment(info),
        "_info": info,
    }


def _thirds(order):
    n = len(order)
    return {k: 3 if i < n / 3 else 2 if i < 2 * n / 3 else 1 for i, k in enumerate(order)}


def assign(info):
    """Segment for each customer from (orders, days since last order, total spent)."""
    recent = _thirds(
        sorted(info, key=lambda k: (info[k]["age"], k))
    )  # smallest age first = most recent = 3
    out = {}
    for k, c in info.items():
        r = recent[k]
        f = 1 if c["n"] == 1 else 2 if c["n"] <= 3 else 3
        if f == 3 and r == 3:
            seg = "Champions"
        elif f >= 2 and r == 1:
            seg = "At risk"
        elif f >= 2 and r >= 2:
            seg = "Loyal"
        elif f == 1 and r == 3:
            seg = "New"
        else:
            seg = "One-time, lapsed"
        out[k] = seg
    return out


ORDER = ["Champions", "Loyal", "New", "At risk", "One-time, lapsed"]
MEANING = {
    "Champions": "ordered recently and four or more times",
    "Loyal": "ordered two or more times and not long ago",
    "New": "one order, in the most recent third of customers",
    "At risk": "ordered two or more times but not for a long time",
    "One-time, lapsed": "one order, and not recently",
}


def _segment(info):
    seg = assign(info)
    grand = sum((Fraction(c["total"]) for c in info.values()), Fraction(0))
    rows = []
    for name in ORDER:
        members = [k for k, s in seg.items() if s == name]
        total = sum((Fraction(info[k]["total"]) for k in members), Fraction(0))
        rows.append(
            {
                "segment": name,
                "customers": len(members),
                "total": total,
                "share_customers": Fraction(len(members), len(info)) * 100,
                "share_total": None if grand == 0 else total / grand * 100,
                "meaning": MEANING[name],
            }
        )
    return rows


def analyse(parsed, keys):
    return {
        "seasonal": seasonality(parsed),
        "weekday": weekdays(parsed),
        "cohorts": cohorts(parsed, keys) if keys is not None else None,
        "rfm": rfm(parsed, keys) if keys is not None else None,
    }


# ---------- independent re-check (SQL) ----------


def _close(a, b):
    a, b = float(a), float(b)
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def verify(r, parsed, keys):
    checks = []

    def rec(name, ok, expected, got):
        checks.append({"name": name, "ok": bool(ok), "expected": str(expected), "got": str(got)})

    con = duckdb.connect(":memory:")
    try:
        con.execute("CREATE TABLE t(d DATE, m DECIMAL(38,9), k VARCHAR)")
        con.executemany(
            "INSERT INTO t VALUES (?,?,?)",
            [
                (w, a, None if keys is None else k)
                for (w, a, _q, _v), k in zip(
                    parsed, keys if keys is not None else [None] * len(parsed)
                )
            ],
        )
        s = r["seasonal"]
        if s["enough"]:
            monthly = {
                d: m
                for d, m in con.execute(
                    "SELECT date_trunc('month', d)::DATE, sum(m) FROM t GROUP BY 1"
                ).fetchall()
            }
            ok = all(Fraction(monthly[start]) == tot for _, start, tot in s["series"])
            rec("Monthly totals match SQL", ok, "all equal", "all equal" if ok else "differs")
            con.execute(
                "CREATE TEMP TABLE mo AS SELECT row_number() OVER (ORDER BY d0) i, d0, y FROM (SELECT date_trunc('month', d)::DATE d0, sum(m)::DOUBLE y FROM t GROUP BY 1) WHERE d0 >= ? AND d0 <= ?",
                [s["series"][0][1], s["series"][-1][1]],
            )
            rows = con.execute(
                "SELECT extract(month FROM d0)::INT mth, y / ((coalesce(lag(y,6) OVER w,0)/2 + coalesce(lag(y,5) OVER w,0)+coalesce(lag(y,4) OVER w,0)+coalesce(lag(y,3) OVER w,0)+coalesce(lag(y,2) OVER w,0)+coalesce(lag(y,1) OVER w,0)+y"
                "+coalesce(lead(y,1) OVER w,0)+coalesce(lead(y,2) OVER w,0)+coalesce(lead(y,3) OVER w,0)+coalesce(lead(y,4) OVER w,0)+coalesce(lead(y,5) OVER w,0)+coalesce(lead(y,6) OVER w,0)/2)/12), i, (SELECT count(*) FROM mo) FROM mo WINDOW w AS (ORDER BY d0)"
            ).fetchall()
            ratios = defaultdict(list)
            for mth, ratio, i, n in rows:
                if 7 <= i <= n - 6:
                    ratios[mth].append(ratio)
            raw = {m: sum(v) / len(v) for m, v in ratios.items()}
            mean = sum(raw.values()) / 12
            for m, ix in s["index"].items():
                rec(
                    f"Seasonal index, {MONTHS[m - 1]}",
                    _close(raw[m] / mean, ix),
                    float(ix),
                    raw[m] / mean,
                )
        w = r["weekday"]
        if w["enough"]:
            per = con.execute(
                "SELECT dayofweek(d) dow, sum(m) / count(DISTINCT d) FROM t GROUP BY 1"
            ).fetchall()
            tot = con.execute("SELECT sum(m) / count(DISTINCT d) FROM t").fetchone()[0]
            for dow, avg in per:
                wd = (dow + 6) % 7  # DuckDB: Sunday = 0
                rec(
                    f"Weekday index, {DOW[wd]}",
                    _close(Fraction(avg) / Fraction(tot), w["index"][wd]),
                    float(w["index"][wd]),
                    float(Fraction(avg) / Fraction(tot)),
                )
        c = r["cohorts"]
        if c and c["enough"]:
            for row in c["rows"]:
                sql = con.execute(
                    "WITH a AS (SELECT DISTINCT k, date_trunc('month', d)::DATE s FROM t WHERE k IS NOT NULL), f AS (SELECT k, min(s) first FROM a GROUP BY k) "
                    "SELECT count(*) FROM f WHERE first = ?",
                    [row["start"]],
                ).fetchone()[0]
                rec(f"Cohort size, {row['label']}", sql == row["size"], row["size"], sql)
                for n, cell in enumerate(row["cells"], start=1):
                    if cell is None:
                        continue
                    got = con.execute(
                        "WITH a AS (SELECT DISTINCT k, date_trunc('month', d)::DATE s FROM t WHERE k IS NOT NULL), f AS (SELECT k, min(s) first FROM a GROUP BY k) "
                        "SELECT count(*) FROM f WHERE first = ? AND EXISTS (SELECT 1 FROM a WHERE a.k = f.k AND a.s = (f.first + to_months(?))::DATE)",
                        [row["start"], n],
                    ).fetchone()[0]
                    rec(
                        f"{row['label']}: still ordering {n} month(s) later", got == cell, cell, got
                    )
        f = r["rfm"]
        if f and f["enough"]:
            sql = {
                k: (n, a, tot)
                for k, n, a, tot in con.execute(
                    "SELECT k, count(*), (SELECT max(d) FROM t) - max(d), sum(m) FROM t WHERE k IS NOT NULL GROUP BY k"
                ).fetchall()
            }
            info = {k: {"n": n, "age": a, "total": Fraction(tot)} for k, (n, a, tot) in sql.items()}
            rec("Customers", len(info) == f["customers"], f["customers"], len(info))
            again = {row["segment"]: row for row in _segment(info)}
            for row in f["segments"]:
                a = again[row["segment"]]
                rec(
                    f"Segment {row['segment']}: customers and total",
                    a["customers"] == row["customers"]
                    and Fraction(a["total"]) == Fraction(row["total"]),
                    f"{row['customers']}, {row['total']}",
                    f"{a['customers']}, {a['total']}",
                )
    finally:
        con.close()
    return checks


# ---------- wording ----------


def _pct(x, d=0):
    return f"{float(x):.{d}f}%"


def compose(r, context, mapping):
    w = words.Writer(context, mapping)
    out = []
    s = r["seasonal"]
    if s["enough"]:
        hi, lo = s["high"], s["low"]
        f = {
            "hi": MONTHS[hi - 1],
            "lo": MONTHS[lo - 1],
            "hi_pct": _pct(abs(s["index"][hi] - 1) * 100),
            "lo_pct": _pct(abs(s["index"][lo] - 1) * 100),
            "hi_up": str(s["years_above"][hi]),
            "hi_n": str(s["years_seen"][hi]),
            "lo_down": str(s["years_seen"][lo] - s["years_above"][lo]),
            "lo_n": str(s["years_seen"][lo]),
            "a": s["first"],
            "b": s["last"],
            "label": w.label,
        }
        text = (
            "Across {a} to {b}, {label} is usually highest in {hi} (about {hi_pct} above a typical month; above it in {hi_up} of {hi_n} years) and lowest in {lo} "
            "(about {lo_pct} below; below it in {lo_down} of {lo_n} years). This describes past complete months. It is not a forecast."
        ).format(**f)
        out.append(
            words.finding(
                "seasonal",
                "Is there a yearly pattern?",
                text,
                f,
                ["seasonal"],
                [
                    (
                        "Compare the latest month with the same month last year, not with the month before, when this pattern is strong.",
                        ["seasonal"],
                    )
                ],
            )
        )
        y = s.get("yoy")
        if y:
            fy = {
                "cur": y["label"],
                "prior": y["prior_label"],
                "now": w.amount(y["current"]),
                "was": w.amount(y["prior"]),
                "pct": _pct(abs(y["pct"]), 1),
                "dir": "up" if y["pct"] > 0 else "down" if y["pct"] < 0 else "flat",
            }
            ty = (
                "{cur} was {now} against {was} in {prior}: {dir} {pct} on the same month a year earlier."
                if fy["dir"] != "flat"
                else "{cur} was {now}, the same as {prior} ({was})."
            )
            out.append(
                words.finding(
                    "yoy", "Against the same month last year", ty.format(**fy), fy, ["seasonal"]
                )
            )
    d = r["weekday"]
    if d["enough"]:
        ranked = sorted(d["index"], key=lambda k: -d["index"][k])
        top, low = ranked[0], ranked[-1]
        f = {
            "hi": DOW[top],
            "lo": DOW[low],
            "hi_pct": _pct(abs(d["index"][top] - 1) * 100),
            "lo_pct": _pct(abs(d["index"][low] - 1) * 100),
            "n": w.count(d["days"]),
            "label": w.label,
        }
        text = "Over {n} days, {label} is highest on {hi}s (about {hi_pct} above the daily average) and lowest on {lo}s (about {lo_pct} below).".format(
            **f
        )
        out.append(words.finding("weekday", "Which days are strongest?", text, f, ["weekday"]))
    c = r["cohorts"]
    if c and c["enough"]:
        usable = [(row, row["cells"][0]) for row in c["rows"] if row["cells"][0] is not None]
        if usable:
            size = sum(row["size"] for row, _ in usable)
            kept = sum(k for _, k in usable)
            f = {
                "size": w.count(size),
                "kept": w.count(kept),
                "rate": _pct(Fraction(kept, size) * 100, 1),
                "n": w.count(len(usable)),
            }
            text = (
                "Of {size} customers whose first order in this data fell in {n} complete months, {kept} ({rate}) ordered again the following month. 'First order' means first in this data."
            ).format(**f)
            out.append(words.finding("cohort", "Do new customers come back?", text, f, ["cohorts"]))
    g = r["rfm"]
    if g and g["enough"]:
        rows = {x["segment"]: x for x in g["segments"]}
        top = max(g["segments"], key=lambda x: x["total"])
        f = {
            "n": w.count(g["customers"]),
            "seg": top["segment"],
            "share": _pct(top["share_total"], 1) if top["share_total"] is not None else "0%",
            "cs": _pct(top["share_customers"], 1),
            "risk": w.count(rows["At risk"]["customers"]),
            "risk_total": w.amount(rows["At risk"]["total"]),
            "label": w.label,
        }
        text = (
            "{n} customers fall into five groups. {seg} are {cs} of customers and {share} of {label}. {risk} customers who ordered more than once have not ordered for a long time ({risk_total} of past {label})."
        ).format(**f)
        out.append(
            words.finding(
                "rfm",
                "Which customers matter most?",
                text,
                f,
                ["rfm"],
                [
                    (
                        "Look at what the 'At risk' customers last bought and when, before deciding what to do about them.",
                        ["rfm"],
                    )
                ],
            )
        )
    if not out:
        out.append(
            words.finding(
                "none",
                "Not enough data",
                "There is not enough history or customer detail for these patterns. Seasonality needs 24 complete months; customer groups need 30 customers and a customer column.",
                {},
                ["none"],
            )
        )
    return words._checked(out)  # noqa: SLF001
