"""Conversation layer: plain questions in, verified answers out.

A question is turned into one of a small set of reviewed intents by fixed rules (no model decides a
number). Each answer is either a fresh exact calculation that is re-checked through the database, or
a verbatim quote of a finding that was already verified in the briefing. The text of every answer
is built from verified figures; a sentence with a number that is not one of them is withheld.
When something is unclear the layer asks, and it always says which period or column it assumed.
"""

from __future__ import annotations

import re
from collections import defaultdict
from fractions import Fraction

import duckdb

from ..numbers import exact_sum
from . import words

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}  # fmt: skip
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]  # fmt: skip
_MON = "|".join(sorted((k for k in MONTHS if k != "may"), key=len, reverse=True))
MONTH_RE = re.compile(
    rf"\b(?:({_MON})|(?:(?:in|of|for|during|from|to|vs\.?|versus|and|since|than|with)\s+(may))|(may)(?=\s+20\d\d))\b\.?(?:,?\s*'?(20\d\d))?"
)
YEAR_AGO = re.compile(
    r"\b(last year|year over year|year-over-year|yoy|same month last year|a year ago)\b"
)
LATEST = re.compile(
    r"\b(last month|latest|most recent|this month|current month|recently|lately|last period)\b"
)
DOWN = re.compile(
    r"\b(drop|dropped|fall|fell|falling|decline|declined|dip|dipped|down|decrease|decreased|lower|worse|slump)\b"
)
UP = re.compile(
    r"\b(rise|rose|increase|increased|grew|growth|grow|jump|jumped|spike|spiked|up|higher|better|surge)\b"
)
CHANGE = re.compile(
    r"\b(why|reason|reasons|cause|caused|drivers?|driving|what happened|what changed|change|changed|vs\.?|versus|compared?|compare)\b"
)
RANK = re.compile(
    r"\b(top|best|worst|highest|lowest|biggest|largest|smallest|most|least|rank|ranking|leading|weakest|strongest)\b"
)
LOW = re.compile(r"\b(worst|lowest|smallest|least|weakest|bottom)\b")
TREND = re.compile(
    r"\b(trend|trending|forecast|predict|projection|outlook|next (?:month|quarter|week|year)|going forward)\b"
)
UNUSUAL = re.compile(r"\b(unusual|anomal\w*|abnormal|normal|out of the ordinary|expected)\b")
CUSTOMERS = re.compile(
    r"\b(customers?|repeat|retention|retain|churn|loyal\w*|returning|concentration|depend\w*|buyers?)\b"
)
GROUPS = re.compile(r"\b(groups?|champions?|at risk|rfm|cohorts?)\b")
SEASON = re.compile(
    r"\b(season\w*|month of the year|weekday\w*|day of the week|busiest|slowest|weekend\w*)\b"
)
SUMMARY = re.compile(
    r"\b(summary|summari[sz]e|overview|how (?:am i|are we|is it|is the business) doing|tell me about|headline|state of|what.s happening|big picture)\b"
)
RELATION = re.compile(
    r"\b(correlat\w*|relationship\w*|related|goes with|go with|depends on|influence\w*|regression|a/?b test|experiment|funnel)\b"
)


def _norm(text):
    return re.sub(r"\s+", " ", (text or "").lower().replace("’", "'")).strip()


def mentions_periods(text, periods, granularity):
    """Periods named in the question, in order. Returns (matches, problems, assumptions)."""
    text = _norm(text)
    found, problems, assumptions = [], [], []
    if granularity != "month":
        return found, problems, assumptions
    for m in MONTH_RE.finditer(text):
        name = (m.group(1) or m.group(2) or m.group(3)).lower()
        year = int(m.group(4)) if m.group(4) else None
        month = MONTHS[name]
        cands = [
            p
            for p in periods
            if p["start"].month == month and (year is None or p["start"].year == year)
        ]
        if not cands:
            problems.append(
                f"There is no {MONTH_NAMES[month - 1]}{' ' + str(year) if year else ''} in your data."
            )
            continue
        chosen = cands[-1]
        if year is None and len(cands) > 1:
            assumptions.append(
                f"I took {chosen['label']}, the latest {MONTH_NAMES[month - 1]} in your data."
            )
        if chosen not in found:
            found.append(chosen)
    return found, problems, assumptions


def understand(message, state):
    """Fixed rules: return {"intent": ..., "ranking": bool, "dimension_words": text}."""
    t = _norm(message)
    if not t:
        return {"intent": "empty"}
    lowered = t
    if RELATION.search(lowered):
        return {"intent": "relationship"}
    if SEASON.search(lowered):
        return {"intent": "seasonal"}
    if (
        GROUPS.search(lowered)
        and CUSTOMERS.search(lowered)
        or re.search(r"\b(at risk|champions?|rfm|cohorts?)\b", lowered)
    ):
        return {"intent": "customer_groups"}
    if UNUSUAL.search(lowered):
        return {"intent": "unusual"}
    if TREND.search(lowered):
        return {"intent": "trend"}
    if CUSTOMERS.search(lowered) and not CHANGE.search(lowered):
        return {"intent": "customers"}
    if RANK.search(lowered) and not CHANGE.search(lowered.replace("most recent", "")):
        return {"intent": "ranking", "low": bool(LOW.search(lowered))}
    if CHANGE.search(lowered) or DOWN.search(lowered) or UP.search(lowered):
        return {
            "intent": "change",
            "asked_down": bool(DOWN.search(lowered)),
            "asked_up": bool(UP.search(lowered)),
        }
    if SUMMARY.search(lowered):
        return {"intent": "summary"}
    return {
        "intent": "follow_up" if state.get("intent") and _short_followup(lowered) else "unknown"
    }


def _short_followup(t):
    return len(t.split()) <= 8 and bool(
        re.search(r"\b(by|and|what about|how about|same|now|for|in)\b", t)
    )


def pick_dimensions(text, dimension_names):
    t = _norm(text)
    hit = [i for i, n in enumerate(dimension_names) if n.lower() in t or n.lower().rstrip("s") in t]
    return hit


# ---------- exact calculations ----------


def in_range(parsed, period):
    return [r for r in parsed if period["start"] <= r[0] <= period["end"]]


def group_totals(parsed, index):
    got, counts = defaultdict(list), defaultdict(int)
    for _, amount, _, values in parsed:
        got[values[index]].append(amount)
        counts[values[index]] += 1
    return {k: (exact_sum(v), counts[k]) for k, v in got.items()}


def rank_dimension(parsed, index, low=False, limit=3):
    totals = group_totals(parsed, index)
    grand = exact_sum([t for t, _ in totals.values()])
    order = sorted(totals.items(), key=lambda kv: ((kv[1][0] if low else -kv[1][0]), kv[0]))
    rows = [
        {
            "value": v,
            "total": t,
            "rows": n,
            "share": None if grand == 0 else Fraction(t) / Fraction(grand) * 100,
        }
        for v, (t, n) in order[:limit]
    ]
    return {
        "rows": rows,
        "grand": grand,
        "distinct": len(totals),
        "all": {v: t for v, (t, _) in totals.items()},
    }


def mover_table(parsed, index, prev, cur):
    before = group_totals(in_range(parsed, prev), index)
    after = group_totals(in_range(parsed, cur), index)
    rows = []
    for v in sorted(set(before) | set(after)):
        b = before.get(v, (0, 0))[0]
        a = after.get(v, (0, 0))[0]
        rows.append(
            {
                "value": v,
                "before": b,
                "after": a,
                "delta": Fraction(a) - Fraction(b),
                "new": v not in before,
                "gone": v not in after,
            }
        )
    rows.sort(key=lambda r: (-abs(r["delta"]), r["value"]))
    return rows


def price_volume(parsed, prev, cur):
    def side(p):
        got = [(a, q) for _, a, q, _ in in_range(parsed, p) if q is not None]
        return exact_sum([a for a, _ in got]), exact_sum([q for _, q in got])

    (r0, q0), (r1, q1) = side(prev), side(cur)
    if q0 <= 0 or q1 <= 0:
        return None
    p0, p1 = Fraction(r0) / Fraction(q0), Fraction(r1) / Fraction(q1)
    return {
        "q0": q0,
        "q1": q1,
        "p0": p0,
        "p1": p1,
        "volume": (Fraction(q1) - Fraction(q0)) * p0,
        "price": (p1 - p0) * Fraction(q1),
        "change": Fraction(r1) - Fraction(r0),
    }


def explain_change(parsed, dimension_names, prev, cur, only=None):
    idx = list(range(len(dimension_names))) if not only else only
    return {
        "prev": prev,
        "cur": cur,
        "delta": Fraction(cur["total"]) - Fraction(prev["total"]),
        "movers": {i: mover_table(parsed, i, prev, cur) for i in idx},
        "pv": price_volume(parsed, prev, cur)
        if any(q is not None for _, _, q, _ in parsed)
        else None,
    }


# ---------- independent re-check ----------


def _db(parsed, n_dims):
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE t(d DATE, m DECIMAL(38,9), q DECIMAL(38,9)"
        + "".join(f", v{i} VARCHAR" for i in range(n_dims))
        + ")"
    )
    con.executemany(
        "INSERT INTO t VALUES (?,?,?" + ",?" * n_dims + ")",
        [(w, a, q, *vals) for w, a, q, vals in parsed],
    )
    return con


def _check(checks, name, ok, expected, got):
    checks.append({"name": name, "ok": bool(ok), "expected": str(expected), "got": str(got)})


def verify_change(result, parsed, n_dims):
    checks, con = [], _db(parsed, n_dims)
    try:
        tot = {}
        for key in ("prev", "cur"):
            p = result[key]
            got = con.execute(
                "SELECT coalesce(sum(m), 0) FROM t WHERE d BETWEEN ? AND ?", [p["start"], p["end"]]
            ).fetchone()[0]
            tot[key] = got
            _check(
                checks,
                f"Total for {p['label']}",
                Fraction(got) == Fraction(p["total"]),
                p["total"],
                got,
            )
        _check(
            checks,
            "Net change",
            Fraction(tot["cur"]) - Fraction(tot["prev"]) == result["delta"],
            result["delta"],
            Fraction(tot["cur"]) - Fraction(tot["prev"]),
        )
        for i, rows in result["movers"].items():
            sql = {
                v: (Fraction(b or 0), Fraction(a or 0))
                for v, b, a in con.execute(
                    f"SELECT v{i}, sum(CASE WHEN d BETWEEN ? AND ? THEN m END), sum(CASE WHEN d BETWEEN ? AND ? THEN m END) FROM t GROUP BY 1",
                    [
                        result["prev"]["start"],
                        result["prev"]["end"],
                        result["cur"]["start"],
                        result["cur"]["end"],
                    ],
                ).fetchall()
            }
            bad = [
                r["value"]
                for r in rows
                if sql.get(r["value"], (0, 0)) != (Fraction(r["before"]), Fraction(r["after"]))
            ]
            _check(
                checks,
                f"Movement by column {i + 1}",
                not bad,
                "all equal",
                "all equal" if not bad else f"differs: {bad[:3]}",
            )
            _check(
                checks,
                f"Movement by column {i + 1} adds up",
                sum((r["delta"] for r in rows), Fraction(0)) == result["delta"],
                result["delta"],
                sum((r["delta"] for r in rows), Fraction(0)),
            )
        if result["pv"]:
            pv = result["pv"]
            r1, q1 = con.execute(
                "SELECT sum(m), sum(q) FROM t WHERE q IS NOT NULL AND d BETWEEN ? AND ?",
                [result["cur"]["start"], result["cur"]["end"]],
            ).fetchone()
            _check(
                checks,
                "Units in the later period",
                Fraction(q1) == Fraction(pv["q1"]),
                pv["q1"],
                q1,
            )
            _check(
                checks,
                "Price and volume add up",
                pv["volume"] + pv["price"] == pv["change"],
                pv["change"],
                pv["volume"] + pv["price"],
            )
    finally:
        con.close()
    return checks


def verify_rank(result, parsed, n_dims, index, period):
    checks, con = [], _db(parsed, n_dims)
    try:
        lo, hi = (period["start"], period["end"]) if period else (None, None)
        sql = {
            v: Fraction(t)
            for v, t in con.execute(
                f"SELECT v{index}, sum(m) FROM t WHERE (? IS NULL OR d BETWEEN ? AND ?) GROUP BY 1",
                [lo, lo, hi],
            ).fetchall()
        }
        _check(
            checks,
            "Totals per value",
            all(sql.get(v) == Fraction(t) for v, t in result["all"].items())
            and len(sql) == len(result["all"]),
            "all equal",
            "all equal" if sql == {k: Fraction(v) for k, v in result["all"].items()} else "differs",
        )
        _check(
            checks,
            "Grand total",
            sum(sql.values(), Fraction(0)) == Fraction(result["grand"]),
            result["grand"],
            sum(sql.values(), Fraction(0)),
        )
    finally:
        con.close()
    return checks


# ---------- wording (every number comes from facts) ----------


def _dir(x):
    return "up" if x > 0 else "down" if x < 0 else "flat"


def compose_change(w, result, dimension_names, asked_down, asked_up):
    prev, cur, delta = result["prev"], result["cur"], result["delta"]
    out = []
    pct = None if Fraction(prev["total"]) == 0 else delta / Fraction(prev["total"]) * 100
    f = {
        "label": w.label,
        "prev": prev["label"],
        "cur": cur["label"],
        "a": w.amount(prev["total"]),
        "b": w.amount(cur["total"]),
        "d": w.amount(abs(delta)),
    }
    if delta == 0:
        text = "{label} was the same in {cur} and {prev} ({a})."
    else:
        f["dir"] = "rose" if delta > 0 else "fell"
        f["p"] = w.pct(pct) if pct is not None else ""
        text = "{label} {dir} from {a} in {prev} to {b} in {cur}, a change of {d}" + (
            " ({p})." if pct is not None else "."
        )
    note = ""
    if delta > 0 and asked_down and not asked_up:
        note = " It went up rather than down."
    elif delta < 0 and asked_up and not asked_down:
        note = " It went down rather than up."
    out.append(words.finding("change", "What changed", text.format(**f) + note, f, ["change"]))
    for i, rows in result["movers"].items():
        top = [r for r in rows if r["delta"] != 0][:3]
        if not top:
            continue
        g = {"dim": dimension_names[i], "net": w.amount(abs(delta))}
        parts = []
        for k, r in enumerate(top, 1):
            g[f"v{k}"], g[f"x{k}"] = r["value"], w.amount(abs(r["delta"]))
            tag = " (new)" if r["new"] else " (none this period)" if r["gone"] else ""
            parts.append("{v%d} %s {x%d}%s" % (k, _dir(r["delta"]), k, tag))
        text = (
            "By {dim}, the biggest movers were " + "; ".join(parts) + ". The net change was {net}."
        )
        opts = [
            (
                f"Look at what was different for {top[0]['value']} in that period, such as prices, stock, campaigns or staffing.",
                ["change"],
            )
        ]
        out.append(
            words.finding(
                f"movers-{i}",
                f"Where it happened, by {dimension_names[i]}",
                text.format(**g),
                g,
                ["change"],
                opts,
            )
        )
    pv = result["pv"]
    if pv and pv["change"] != 0:
        h = {
            "chg": w.amount(abs(pv["change"])),
            "vol": w.amount(abs(pv["volume"])),
            "pri": w.amount(abs(pv["price"])),
            "q0": w.count(pv["q0"]),
            "q1": w.count(pv["q1"]),
            "p0": w.amount(pv["p0"]),
            "p1": w.amount(pv["p1"]),
            "vd": "more" if pv["volume"] > 0 else "fewer",
            "pd": "higher" if pv["price"] > 0 else "lower",
        }
        text = "Of the {chg} change on rows with units, about {vol} came from {vd} units ({q0} to {q1}) and about {pri} from a {pd} average per unit ({p0} to {p1})."
        out.append(
            words.finding("price-volume", "Volume or price?", text.format(**h), h, ["price_volume"])
        )
    out.append(
        words.finding(
            "limits",
            "What this does and does not show",
            "This shows where the change happened in your data. It does not show why customers or the market behaved this way.",
            {},
            ["change"],
        )
    )
    return words._checked(out)  # noqa: SLF001


def compose_rank(w, dim_name, result, period, low):
    rows = result["rows"]
    if not rows:
        return {"findings": [], "withheld": []}
    f = {"dim": dim_name, "label": w.label, "n": w.count(result["distinct"])}
    where = ""
    if period:
        f["period"] = period["label"]
        where = " in {period}"
    parts = []
    for k, r in enumerate(rows, 1):
        f[f"v{k}"], f[f"a{k}"] = r["value"], w.amount(r["total"])
        f[f"s{k}"] = w.pct(r["share"]) if r["share"] is not None else ""
        parts.append(
            "{v%d} ({a%d}, {s%d})" % (k, k, k)
            if r["share"] is not None
            else "{v%d} ({a%d})" % (k, k)
        )
    lead = "lowest" if low else "highest"
    text = (
        ("By {dim}" + where + ", {label} is " + lead + " for ")
        + ", then ".join(parts)
        + ". There are {n} different values."
    )
    return words._checked(
        [
            words.finding(
                "ranking", f"{lead.capitalize()} by {dim_name}", text.format(**f), f, ["ranking"]
            )
        ]
    )  # noqa: SLF001
