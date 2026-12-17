"""Exact calculations for the briefing. Pure functions: rows in, plain data out."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction

from ..errors import EngineError
from ..numbers import exact_sum, number
from .format import period_end, period_label, period_start

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ].*)?$")
DATE_FORMATS = {"iso": None, "dmy": "%d/%m/%Y", "mdy": "%m/%d/%Y"}
BLANK = "(blank)"
MAX_SEGMENT_VALUES = 12
COMPLETE_COVERAGE = 0.9


def parse_date(value, style):
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        if style == "iso":
            if not ISO_DATE.match(value):
                return None
            return date.fromisoformat(value[:10])
        return datetime.strptime(
            value[:10] if style != "iso" else value, DATE_FORMATS[style]
        ).date()
    except (ValueError, KeyError):
        return None


def parse_number(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    try:
        return number(value)
    except EngineError:
        return None


def parse_rows(rows, mapping):
    """Turn stored cells into typed rows, counting exactly what is left out and why."""
    parsed, left = [], {"missing_date": 0, "bad_amount": 0, "amount_left_out": [], "_keys": []}
    customer = mapping.get("customer")
    quantity, dims = mapping.get("quantity"), mapping.get("dimensions", [])
    for row in rows:
        amount = parse_number(row.get(mapping["measure"]))
        if amount is None:
            left["bad_amount"] += 1
            continue
        when = None
        if mapping.get("date"):
            when = parse_date(row.get(mapping["date"]), mapping.get("date_format", "iso"))
            if when is None:
                left["missing_date"] += 1
                left["amount_left_out"].append(amount)
                continue
        qty = parse_number(row.get(quantity)) if quantity else None
        values = tuple((row.get(d) or "").strip() or BLANK for d in dims)
        parsed.append((when, amount, qty, values))
        if customer:
            key = row.get(customer)
            left["_keys"].append(None if key is None or not str(key).strip() else str(key).strip())
    left["amount_left_out"] = exact_sum(left["amount_left_out"])
    return parsed, left


def choose_granularity(first, last, wanted):
    if wanted in ("month", "week"):
        return wanted
    return "month" if (last - first).days >= 60 else "week"


def build_periods(parsed, granularity):
    buckets = defaultdict(list)
    for when, amount, qty, _ in parsed:
        buckets[period_start(when, granularity)].append((amount, qty, when))
    first = min(w for w, *_ in parsed)
    last = max(w for w, *_ in parsed)
    periods = []
    for start in sorted(buckets):
        end = period_end(start, granularity)
        length = (end - start).days + 1
        seen_from, seen_to = max(start, first), min(end, last)
        coverage = ((seen_to - seen_from).days + 1) / length
        items = buckets[start]
        periods.append(
            {
                "start": start,
                "end": end,
                "label": period_label(start, granularity),
                "total": exact_sum([a for a, _, _ in items]),
                "rows": len(items),
                "coverage": round(coverage, 3),
                "complete": coverage >= COMPLETE_COVERAGE,
            }
        )
    return periods


def percent_change(previous, current):
    if previous == 0:
        return None
    return Fraction(current - previous) / Fraction(previous) * 100


def segment_table(parsed, dim_index, name):
    totals, counts = defaultdict(list), defaultdict(int)
    for _, amount, _, values in parsed:
        totals[values[dim_index]].append(amount)
        counts[values[dim_index]] += 1
    rows = [(v, exact_sum(a), counts[v]) for v, a in totals.items()]
    rows.sort(key=lambda r: (-r[1], r[0]))
    grand = exact_sum([r[1] for r in rows])
    out = []
    for rank, (value, total, count) in enumerate(rows, 1):
        out.append(
            {
                "value": value,
                "total": total,
                "rows": count,
                "share_pct": None if grand == 0 else Fraction(total) / Fraction(grand) * 100,
                "rank": rank,
            }
        )
    top3 = exact_sum([r["total"] for r in out[:3]])
    return {
        "dimension": name,
        "distinct": len(out),
        "values": out[:MAX_SEGMENT_VALUES],
        "top1_share_pct": out[0]["share_pct"] if out else None,
        "top3_share_pct": None if grand == 0 else Fraction(top3) / Fraction(grand) * 100,
        "total": grand,
    }


def segment_change(parsed, dim_index, name, prev, cur, granularity):
    def pick(period):
        got = defaultdict(list)
        for when, amount, _, values in parsed:
            if period_start(when, granularity) == period["start"]:
                got[values[dim_index]].append(amount)
        return {k: exact_sum(v) for k, v in got.items()}

    before, after = pick(prev), pick(cur)
    rows = []
    for value in sorted(set(before) | set(after)):
        b, a = before.get(value, Decimal(0)), after.get(value, Decimal(0))
        rows.append({"value": value, "before": b, "after": a, "delta": a - b})
    delta_total = cur["total"] - prev["total"]
    for r in rows:
        r["share_of_change_pct"] = (
            None if delta_total == 0 else Fraction(r["delta"]) / Fraction(delta_total) * 100
        )
        r["new"] = r["value"] not in before
        r["gone"] = r["value"] not in after
    rows.sort(key=lambda r: (-abs(r["delta"]), r["value"]))
    return {"dimension": name, "values": rows[:MAX_SEGMENT_VALUES]}


def price_volume(parsed, prev, cur, granularity):
    """Split a change in total into 'more or fewer units' and 'a different average per unit'.

    Only rows that have both an amount and a quantity count, so the two effects add up to the
    change in those rows exactly.
    """
    sums = {}
    for label, period in (("before", prev), ("after", cur)):
        revenue, units = [], []
        for when, amount, qty, _ in parsed:
            if qty is not None and period_start(when, granularity) == period["start"]:
                revenue.append(amount)
                units.append(qty)
        sums[label] = (exact_sum(revenue), exact_sum(units))
    (r0, q0), (r1, q1) = sums["before"], sums["after"]
    if q0 <= 0 or q1 <= 0:
        return None
    p0, p1 = Fraction(r0) / Fraction(q0), Fraction(r1) / Fraction(q1)
    volume = (Fraction(q1) - Fraction(q0)) * p0
    price = (p1 - p0) * Fraction(q1)
    assert volume + price == Fraction(r1) - Fraction(r0)
    return {
        "before": {"amount": r0, "units": q0, "per_unit": p0},
        "after": {"amount": r1, "units": q1, "per_unit": p1},
        "volume_effect": volume,
        "price_effect": price,
        "change": Fraction(r1) - Fraction(r0),
    }


def analyse(rows, mapping, dimension_names, granularity="auto"):
    parsed, left = parse_rows(rows, mapping)
    keys = left.pop("_keys") if mapping.get("customer") else None
    result = {
        "rows_total": len(rows),
        "rows_used": len(parsed),
        "left_out": left,
        "total": exact_sum([a for _, a, _, _ in parsed]) if parsed else Decimal(0),
        "periods": [],
        "granularity": None,
        "segments": [],
        "change": None,
        "price_volume": None,
        "span": None,
        "_parsed": parsed,
        "_keys": keys,
        "deeper": None,
    }
    if not parsed:
        return result
    result["segments"] = [segment_table(parsed, i, n) for i, n in enumerate(dimension_names)]
    if not mapping.get("date"):
        return result
    first = min(w for w, *_ in parsed)
    last = max(w for w, *_ in parsed)
    granularity = choose_granularity(first, last, granularity)
    periods = build_periods(parsed, granularity)
    result.update(
        granularity=granularity,
        periods=periods,
        span={"start": first, "end": last, "days": (last - first).days + 1},
    )
    from . import deeper

    result["deeper"] = deeper.analyse(result, keys, granularity)
    complete = [p for p in periods if p["complete"]]
    if len(complete) >= 2 and complete[-1]["start"] > complete[-2]["start"]:
        prev, cur = complete[-2], complete[-1]
        result["change"] = {
            "previous": prev,
            "current": cur,
            "delta": cur["total"] - prev["total"],
            "pct": percent_change(prev["total"], cur["total"]),
            "by_segment": [
                segment_change(parsed, i, n, prev, cur, granularity)
                for i, n in enumerate(dimension_names)
            ],
        }
        if mapping.get("quantity"):
            result["price_volume"] = price_volume(parsed, prev, cur, granularity)
    return result
