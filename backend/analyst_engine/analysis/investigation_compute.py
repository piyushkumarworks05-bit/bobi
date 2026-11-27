"""Deterministic attribution, evidence and resampling on an approved read-only snapshot."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction as F
from itertools import permutations
from math import ceil, log2
from random import Random
from statistics import median

from scipy.special import stdtr
import re

from ..errors import EngineError
from .broad_compute import accepts, bucket_end, bucket_start, local_date
from .sql import numeric

ZERO = F(0)
DAY = timedelta(days=1)
SEGMENT_METHOD = "Segment contribution: current metric minus baseline metric (B − A)"
PVM_METHOD = (
    "Product price / volume / mix: current units for price, baseline weights for volume and mix"
)
LMDI_METHOD = "Additive log-mean Divisia (LMDI): orders × AOV"
WELCH_METHOD = "Welch two-sample t-statistic on daily metric totals (B − A)"


@dataclass(frozen=True)
class Entry:
    rid: str
    day: date | None
    segment: tuple
    measures: dict
    raw: dict
    product: str | None = None


def exact(value):
    """Serialize exact rationals, using decimal notation when it terminates."""
    if value is None:
        return None
    x = F(value)
    d = x.denominator
    twos = fives = 0
    while d % 2 == 0:
        d //= 2
        twos += 1
    while d % 5 == 0:
        d //= 5
        fives += 1
    if d != 1:
        return str(x)
    places = max(twos, fives)
    digits = str(abs(x.numerator) * (10**places // x.denominator)).zfill(places + 1)
    out = digits if not places else digits[:-places] + "." + digits[-places:]
    return ("-" if x < 0 else "") + out


def share(value, total):
    return None if not total else exact(value / total * 100)


def entries(table, spec, metrics, dimensions, *, product_column=None, diagnostic=False):
    date_column = spec.date_column.split(".")[1]
    columns = [c.split(".")[1] for c in dimensions]
    values = []
    for row in table.rows:
        amounts = {}
        for key, metric in metrics.items():
            if not accepts(row, metric.filters):
                continue
            if metric.aggregate == "count":
                amounts[key] = F(1)
            elif row[metric.column] is None or row[metric.column] == "":
                amounts[key] = None
            else:
                try:
                    amounts[key] = F(numeric(row[metric.column]))
                except EngineError:
                    if not diagnostic:
                        raise
                    amounts[key] = None
                    continue
                if metric.conversion:
                    amounts[key] *= F(numeric(metric.conversion.rate))
        values.append(
            Entry(
                row["_row_id"],
                local_date(row[date_column], spec),
                tuple(row[col] for col in columns),
                amounts,
                row,
                row[product_column.split(".")[1]] if product_column else None,
            )
        )
    return values


def split_periods(rows, periods):
    bounds = [(date.fromisoformat(p.start), date.fromisoformat(p.end)) for p in periods]
    return tuple([r for r in rows if r.day and start <= r.day < end] for start, end in bounds)


def total(rows, key="target"):
    return sum((r.measures.get(key) or ZERO for r in rows), ZERO)


def observed(rows):
    return [r for r in rows if r.measures.get("target") is not None]


def delta(pair):
    return total(pair[1]) - total(pair[0])


def ids(rows):
    return sorted({r.rid for r in rows})


def shapley(before, after):
    """Average all orders for the multilinear product. Exact even at zero or negative values."""
    output = [ZERO for _ in before]
    orders = 0
    for order in permutations(range(len(before))):
        current = list(before)
        previous = multiply(current)
        for i in order:
            current[i] = after[i]
            value = multiply(current)
            output[i] += value - previous
            previous = value
        orders += 1
    return [v / orders for v in output]


def multiply(factors):
    value = F(1)
    for factor in factors:
        value *= factor
    return value


def decimal_fraction(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def orders_aov(pair, measure):
    revenue = [total(part) for part in pair]
    orders = [total(part, measure) for part in pair]
    aov = [r / n if n > 0 else None for r, n in zip(revenue, orders)]
    evidence = {
        "orders_metric": measure,
        "revenue": list(map(exact, revenue)),
        "orders": list(map(exact, orders)),
        "aov": list(map(exact, aov)),
        "aov_definition": "Revenue divided by orders (ratio of sums).",
        "log_mean": None,
        "decimal_significant_digits": 34,
    }
    if min(revenue + orders) <= 0 or any(
        r.measures.get(measure) is None for side in pair for r in side
    ):
        evidence["unavailable"] = (
            "LMDI needs positive period revenue and complete, positive order totals."
        )
        return {}, evidence
    before, after = revenue
    with localcontext() as context:
        # Extra precision protects near-equal levels and cancellation between large effects.
        context.prec = 80 + max(
            len(str(x.numerator)) + len(str(x.denominator)) for x in revenue + orders
        )
        log_mean = (
            decimal_fraction(before)
            if before == after
            else decimal_fraction(after - before) / decimal_fraction(after / before).ln()
        )
        order_effect = log_mean * decimal_fraction(orders[1] / orders[0]).ln()
        aov_effect = log_mean * decimal_fraction(aov[1] / aov[0]).ln()
        context.prec = evidence["decimal_significant_digits"]
        # Keep a separate exact rounding residual in the decomposition record.
        evidence["log_mean"] = exact(F(+log_mean))
        return {"orders": F(+order_effect), "aov": F(+aov_effect)}, evidence


def product_attribution(pair, measure):
    sides = []
    for rows in pair:
        groups = defaultdict(list)
        for row in rows:
            groups[row.product].append(row)
        sides.append(groups)
    a, b = sides
    matched = a.keys() & b.keys()
    eligible = not any(
        product is None or not str(product).strip() for product in a.keys() | b.keys()
    ) and all(
        all(r.measures.get(measure) is not None and r.measures[measure] >= 0 for r in rows)
        and total(rows, measure) > 0
        and observed(rows)
        for key in matched
        for rows in (a[key], b[key])
    )
    volume = [sum((total(side[key], measure) for key in matched), ZERO) for side in sides]
    drivers = defaultdict(F)
    products = []
    for key in sorted(a.keys() | b.keys(), key=str):
        left, right = a.get(key, []), b.get(key, [])
        before, after = total(left), total(right)
        qa, qb = total(left, measure), total(right, measure)
        components = {}
        presence = "matched" if left and right else "new" if right else "lost"
        if presence != "matched":
            components[presence] = after - before
        elif eligible:
            pa, pb = before / qa, after / qb
            components = {
                "price": qb * (pb - pa),
                "volume": (volume[1] - volume[0]) * before / volume[0],
                "mix": pa * (qb - volume[1] * qa / volume[0]),
            }
        for driver, value in components.items():
            drivers[driver] += value
        products.append(
            {
                "product": key,
                "kind": presence,
                "before": exact(before) if left else None,
                "after": exact(after) if right else None,
                "units_a": exact(qa) if left else None,
                "units_b": exact(qb) if right else None,
                "unit_value_a": exact(before / qa) if qa else None,
                "unit_value_b": exact(after / qb) if qb else None,
                "change": exact(after - before),
                "components": {name: exact(value) for name, value in components.items()},
                "row_ids": ids(left + right),
            }
        )
    return drivers, products, eligible, volume


def decompose(pair, plan):
    groups = []
    for rows in pair:
        grouped = defaultdict(list)
        for row in rows:
            grouped[row.segment].append(row)
        groups.append(grouped)
    a, b = groups
    change = delta(pair)
    segments = []
    for index, key in enumerate(sorted(a.keys() | b.keys(), key=str)):
        left, right = a.get(key, []), b.get(key, [])
        before, after = total(left), total(right)
        movement = after - before
        kind = "matched" if left and right else "new" if right else "lost"
        n_a, n_b = len(observed(left)), len(observed(right))
        segments.append(
            {
                "id": f"segment-{index}",
                "key": list(key),
                "kind": kind,
                "method": SEGMENT_METHOD,
                "before": exact(before) if left else None,
                "after": exact(after) if right else None,
                "change": exact(movement),
                "share_pct": share(movement, change),
                "own_effect": exact(movement),
                "mix_effect": None,
                "components": {kind if kind != "matched" else "own": exact(movement)},
                "rows_a": n_a,
                "rows_b": n_b,
                "low_confidence": min(n for group, n in ((left, n_a), (right, n_b)) if group)
                < plan.minimum_rows,
                "row_ids": ids(left + right),
            }
        )
    tree, products, volume, product_rows = [], None, [], []
    lmdi = None
    eligible = False
    if plan.quantity_metric:
        method = PVM_METHOD
        factor_values, product_rows, eligible, volume = product_attribution(
            pair, plan.quantity_metric
        )
    elif plan.order_measure:
        method = LMDI_METHOD
        factor_values, lmdi = orders_aov(pair, plan.order_measure)
    elif plan.factors:
        method = "Alternative: exact symmetric Shapley product decomposition"
        factor_values = {}
        factor_pairs = []
        for factor in plan.factors:
            vals = []
            for rows in pair:
                denom = total(rows, factor.denominator) if factor.denominator else F(1)
                vals.append(total(rows, factor.numerator) / denom if denom else None)
            factor_pairs.append(vals)
            tree.append(
                {
                    "label": factor.label,
                    "numerator": factor.numerator,
                    "denominator": factor.denominator,
                    "before": exact(vals[0]),
                    "after": exact(vals[1]),
                }
            )
        if all(value is not None for both in factor_pairs for value in both):
            before, after = zip(*factor_pairs)
            products = [multiply(before), multiply(after)]
            factor_values.update({f"factor-{i}": v for i, v in enumerate(shapley(before, after))})
    else:
        method = SEGMENT_METHOD
        factor_values = {"segment_total": change}
    explained = sum(factor_values.values(), ZERO)
    residual = change - explained
    product_matches = products == [total(p) for p in pair] if plan.custom_factor_method else None
    labels = {
        "price": "Price (metric value per unit)",
        "volume": "Total units",
        "mix": "Unit mix",
        "orders": "Orders",
        "aov": "Average order value",
        "new": "New products",
        "lost": "Lost products",
        "segment_total": "Observed movement",
    }
    labels.update({f"factor-{i}": f.label for i, f in enumerate(plan.factors)})
    return {
        "method": method,
        "segment_method": SEGMENT_METHOD,
        "mix_definition": "Unit share among products present in both periods."
        if eligible
        else None,
        "product_column": plan.product_column if plan.quantity_metric else None,
        "product_attribution": product_rows,
        "matched_volume": [exact(x) for x in volume],
        "requires_tree": not (plan.factors or plan.quantity_metric or plan.orders_metric),
        "quantity_unavailable": bool(plan.quantity_metric and not eligible),
        "tree": tree,
        "lmdi": lmdi,
        "product_endpoints": [exact(v) for v in products] if products else None,
        "product_matches_observed_levels": product_matches,
        "minimum_rows": plan.minimum_rows,
        "observed_counts": [len(observed(p)) for p in pair],
        "drivers": [
            {
                "id": k,
                "label": labels[k],
                "method": method,
                "contribution": exact(v),
                "share_pct": share(v, change),
            }
            for k, v in factor_values.items()
        ],
        "residual": exact(residual),
        "residual_kind": (
            "decimal_rounding" if lmdi and factor_values else "unattributed" if residual else "none"
        ),
        "segments": segments,
        "driver_sum_exact": explained + residual == change,
        "segment_sum_exact": sum((F(s["change"]) for s in segments), ZERO) == change,
        "row_ids": [ids(r) for r in pair],
    }


def location(decomposition, plan, change):
    segments = decomposition["segments"]
    ordered = sorted(segments, key=lambda s: (s["low_confidence"], -abs(F(s["change"])), s["id"]))
    gross = sum((abs(F(s["change"])) for s in segments), ZERO)
    by_magnitude = sorted((abs(F(s["change"])) for s in segments), reverse=True)
    others = ordered[plan.top_segments :]
    parent = []
    if plan.hierarchy:
        groups = defaultdict(list)
        for segment in segments:
            groups[segment["key"][0]].append(segment)
        parent = [
            {
                "key": key,
                "change": exact(sum((F(s["change"]) for s in children), ZERO)),
                "children": [s["id"] for s in children],
            }
            for key, children in groups.items()
        ]
    return {
        "method": SEGMENT_METHOD,
        "top": ordered[: plan.top_segments],
        "all_others": {
            "count": len(others),
            "change": exact(sum((F(s["change"]) for s in others), ZERO)),
            "segment_ids": [s["id"] for s in others],
        },
        "concentration": {str(n): share(sum(by_magnitude[:n], ZERO), gross) for n in (1, 3, 5)},
        "basis": "Top shares use gross absolute movement. Segment values and shares of net change remain signed.",
        "net_change": exact(change),
        "hierarchy": parent,
        "scanned": len(segments),
    }


def buckets(rows, start, end, spec, plan, offset=0, day_width=1):
    cal = spec.model_copy(
        update={
            "bucket": plan.bucket,
            "week_start": plan.week_start,
            "fiscal_year_start": plan.fiscal_year_start,
        }
    )
    anchor = start + offset * DAY

    def key(day):
        if day_width > 1:
            return anchor + ((day - anchor).days // day_width * day_width) * DAY
        return date.fromisoformat(bucket_start(day - offset * DAY, cal)) + offset * DAY

    grouped = defaultdict(list)
    for row in rows:
        if row.day and start <= row.day < end and "target" in row.measures:
            grouped[key(row.day)].append(row)
    result, current = [], key(start)
    while current < end:
        next_day = (
            current + day_width * DAY
            if day_width > 1
            else bucket_end(current - offset * DAY, cal) + offset * DAY
        )
        part = grouped.get(current, [])
        actual = observed(part)
        value = (
            total(actual) if actual or plan.empty_buckets == "confirmed_zero" and not part else None
        )
        result.append(
            {
                "start": current.isoformat(),
                "end": next_day.isoformat(),
                "value": exact(value),
                "rows": len(part),
                "null_rows": len(part) - len(actual),
                "partial": current < start or next_day > end,
                "row_ids": ids(part),
            }
        )
        current = next_day
        if len(result) > 5000:
            raise EngineError("Choose a larger reviewed bucket for this investigation.")
    return result


def daily_totals(rows, periods, spec, plan):
    daily = plan.model_copy(update={"bucket": "day", "empty_buckets": "confirmed_zero"})
    return [
        buckets(rows, date.fromisoformat(p.start), date.fromisoformat(p.end), spec, daily)
        for p in periods
    ]


def welch(samples, *, expected_shift=ZERO):
    means = [sum(values, ZERO) / len(values) if values else None for values in samples]
    sizes = list(map(len, samples))
    variances = [
        sum(((v - mean) ** 2 for v in values), ZERO) / (len(values) - 1)
        if len(values) > 1
        else None
        for values, mean in zip(samples, means)
    ]
    result = {
        "method": WELCH_METHOD,
        "sample_sizes": sizes,
        "means": list(map(exact, means)),
        "sample_variances": list(map(exact, variances)),
        "statistic": None,
        "degrees_of_freedom": None,
        "p_value_two_sided": None,
        "alpha": "0.05",
        "expected_shift_per_day": exact(expected_shift),
        "mean_difference": None,
        "verdict": "insufficient",
    }
    if min(sizes) < 2:
        result["reason"] = "At least two daily totals are needed in each period."
        return result
    difference = means[1] - means[0] - expected_shift
    result["mean_difference"] = exact(difference)
    contributions = [variance / size for variance, size in zip(variances, sizes)]
    standard_error_sq = sum(contributions, ZERO)
    if not standard_error_sq:
        result["reason"] = "Both daily series have zero sample variance, so Welch t is undefined."
        result["verdict"] = "outside_normal_variation" if difference else "within_normal_variation"
        return result
    degrees = standard_error_sq**2 / sum(
        (v**2 / (n - 1) for v, n in zip(contributions, sizes)), ZERO
    )
    with localcontext() as context:
        context.prec = 34
        statistic = decimal_fraction(difference) / decimal_fraction(standard_error_sq).sqrt()
    probability = 2 * float(stdtr(float(degrees), -abs(float(statistic))))
    result.update(
        statistic=str(statistic),
        degrees_of_freedom=exact(degrees),
        p_value_two_sided=str(probability),
        verdict="outside_normal_variation" if probability < 0.05 else "within_normal_variation",
    )
    return result


def normal_variation(rows, pair, spec, plan):
    daily = daily_totals(rows, spec.periods, spec, plan)
    samples = [[F(r["value"]) for r in side if r["value"] is not None] for side in daily]
    raw_test = welch(samples)
    observed_change = delta(pair)
    seasonal = {}
    adjusted = None
    if plan.prior_cycles:
        prior_days = daily_totals(rows, plan.prior_cycles, spec, plan)
        aligned = [len(side) for side in prior_days] == [len(side) for side in daily]
        coverage = all(r["rows"] and r["value"] is not None for side in prior_days for r in side)
        historical_change = None
        if aligned and coverage:
            totals = [sum((F(r["value"]) for r in side), ZERO) for side in prior_days]
            historical_change = totals[1] - totals[0]
            expected_shift = totals[1] / len(prior_days[1]) - totals[0] / len(prior_days[0])
            adjusted = welch(samples, expected_shift=expected_shift)
        seasonal = {
            "periods": [p.model_dump() for p in plan.prior_cycles],
            "change": exact(historical_change),
            "equal_lengths": aligned,
            "complete_bucket_coverage": coverage,
            "row_ids": [sorted(rid for r in side for rid in r["row_ids"]) for side in prior_days],
            "note": "The prior cycle is a reviewer-selected seasonal reference. Its mean shift is treated as a fixed comparison, not an independent causal test.",
        }
    empty_days = [[r["start"] for r in side if r["rows"] == 0] for side in daily]
    unknown_days = [[r["start"] for r in side if r["value"] is None] for side in daily]
    return {
        **raw_test,
        "verdict": (adjusted or raw_test)["verdict"],
        "verdict_basis": "reviewed prior-cycle adjustment"
        if adjusted
        else "unadjusted daily comparison",
        "unadjusted_verdict": raw_test["verdict"],
        "change": exact(observed_change),
        "zero_filled_days": {"baseline": empty_days[0], "current": empty_days[1]},
        "unknown_value_days": {"baseline": unknown_days[0], "current": unknown_days[1]},
        "daily_totals": {"baseline": daily[0], "current": daily[1]},
        "missing_buckets": sorted(set(sum(empty_days + unknown_days, []))),
        "historical": seasonal,
        "seasonally_adjusted_welch": adjusted,
        "seasonally_adjusted_change": exact(observed_change - F(seasonal["change"]))
        if adjusted
        else None,
        "baseline_row_ids": ids(pair[0]),
    }


def timing(rows, pair, spec, plan):
    start = min(date.fromisoformat(p.start) for p in spec.periods)
    end = max(date.fromisoformat(p.end) for p in spec.periods)
    timeline = buckets(rows, start, end, spec, plan)
    outcome = timing_candidate(timeline)
    vals = [F(r["value"]) for r in timeline if r["value"] is not None and not r["partial"]]
    one_offs = []
    if len(vals) >= 5:
        center = median(vals)
        band = 3 * median(abs(v - center) for v in vals)
        for i, row in enumerate(timeline):
            if i == 0 or i + 1 == len(timeline) or row["partial"] or row["value"] is None:
                continue
            neighbors = [timeline[j]["value"] for j in (i - 1, i + 1)]
            effect = F(row["value"]) - center
            if abs(effect) > band and all(
                n is not None and abs(F(n) - center) <= band for n in neighbors
            ):
                removed = set(row["row_ids"])
                trimmed = tuple([r for r in group if r.rid not in removed] for group in pair)
                one_offs.append(
                    {
                        "kind": "isolated_bucket",
                        "key": row["start"],
                        "value": row["value"],
                        "change_without": exact(delta(trimmed)),
                        "row_ids": row["row_ids"],
                    }
                )
    largest = max(
        observed(pair[0] + pair[1]), key=lambda r: (abs(r.measures["target"]), r.rid), default=None
    )
    if largest:
        trimmed = tuple([r for r in group if r.rid != largest.rid] for group in pair)
        one_offs.append(
            {
                "kind": "largest_transaction",
                "key": largest.rid,
                "value": exact(largest.measures["target"]),
                "change_without": exact(delta(trimmed)),
                "row_ids": [largest.rid],
            }
        )
    return {
        "buckets": timeline,
        "point": outcome,
        "one_offs": one_offs,
        "change_with_all": exact(delta(pair)),
        "timezone": spec.timezone,
    }


def timing_candidate(timeline):
    values = [
        F(r["value"]) if r["value"] is not None and not r["partial"] else None for r in timeline
    ]
    candidates = []
    for i in range(3, len(values) - 2):
        left, right = values[i - 3 : i], values[i : i + 3]
        if None in left or None in right:
            continue
        baseline = sum(left, ZERO) / len(left)
        current = sum(right, ZERO) / len(right)
        shift = current - baseline
        variation = max(max(left) - min(left), max(right) - min(right))
        if shift and abs(shift) > variation:
            candidates.append((abs(shift), -i, shift, variation))
    if not candidates:
        return {
            "status": "unplaced",
            "reason": "The series is too short, incomplete or variable to locate a sustained shift.",
        }
    _, neg_index, shift, variation = max(candidates)
    i = -neg_index
    return {
        "status": "candidate",
        "start": timeline[i]["start"],
        "size_per_bucket": exact(shift),
        "local_range": exact(variation),
        "method": "Largest shift between adjacent three-bucket means exceeding local within-block ranges.",
        "row_ids": sorted({rid for b in timeline[i - 3 : i + 3] for rid in b["row_ids"]}),
    }


def format_kind(value):
    if not value:
        return "blank"
    if re.match(r"^\d{4}-\d{2}-\d{2}$", value):
        return "ISO date"
    if "/" in value:
        return "slash date"
    match = re.search(r"(Z|[+-]\d{2}:?\d{2})$", value) if "T" in value or " " in value else None
    return match[0] if match else "local timestamp or other"


def source_checks(rows, pair, table, spec, plan):
    columns = [c["id"] for c in table.columns]
    formats = spec.date_column.split(".")[1]
    unit_columns = {c.split(".")[1] for c in spec.unit_columns} | {
        c["id"]
        for c in table.columns
        if c.get("name")
        and {"currency", "uom", "denomination"}
        & set(re.findall(r"[a-z0-9]+", c["name"].casefold()))
    }
    summaries = []
    duplicate_ids = []
    for part in pair:
        seen = set()
        duplicates = []
        for row in part:
            key = tuple(row.raw.get(c) for c in columns)
            if key in seen:
                duplicates.append(row.rid)
            seen.add(key)
        duplicate_ids.append(duplicates)
        summaries.append(
            {
                "rows": len(part),
                "duplicates": len(duplicates),
                "duplicate_rate_pct": share(F(len(duplicates)), F(len(part))),
                "null_rate_pct": share(F(len(part) - len(observed(part))), F(len(part))),
                "formats": dict(Counter(format_kind(r.raw[formats]) for r in part)),
                "units": {
                    c: sorted({r.raw.get(c) or "(missing)" for r in part})
                    for c in sorted(unit_columns)
                },
                "row_ids": ids(part),
            }
        )
    a, b = summaries
    same = a["rows"] and b["rows"]
    mixed = any(
        len(set(a["units"][c]) | set(b["units"][c])) > 1
        or "(missing)" in a["units"][c] + b["units"][c]
        for c in unit_columns
    )
    changed_rows = bool(same and max(a["rows"], b["rows"]) >= 2 * min(a["rows"], b["rows"]))
    changed_nulls = bool(same and abs(F(a["null_rate_pct"]) - F(b["null_rate_pct"])) >= 10)
    dup_spike = bool(same and abs(F(a["duplicate_rate_pct"]) - F(b["duplicate_rate_pct"])) >= 10)
    changed_format = set(a["formats"]) != set(b["formats"])
    spells = defaultdict(set)
    for part in pair:
        for row in part:
            for i, val in enumerate(row.segment):
                if val is not None:
                    spells[i, " ".join(val.casefold().split())].add(val)
    spelling = [sorted(v) for _, v in sorted(spells.items()) if len(v) > 1]
    missing = sorted(
        {
            r["start"]
            for side in daily_totals(rows, spec.periods, spec, plan)
            for r in side
            if r["rows"] == 0 or r["value"] is None
        }
    )
    drop_ids = set(duplicate_ids[0] + duplicate_ids[1])
    dedup = tuple([r for r in p if r.rid not in drop_ids] for p in pair)
    return {
        "periods": summaries,
        "duplicate_spike": dup_spike,
        "duplicate_row_ids": duplicate_ids,
        "change_without_exact_duplicates": None if mixed else exact(delta(dedup)),
        "row_count_shift": changed_rows,
        "null_rate_shift": changed_nulls,
        "mixed_units": mixed,
        "date_format_or_offset_shift": changed_format,
        "spelling_variants": spelling,
        "missing_buckets": missing,
        "undated_row_ids": ids([r for r in rows if r.day is None and "target" in r.measures]),
        "undated_amount": None if mixed else exact(total([r for r in rows if r.day is None])),
        "thresholds": {"row_count_multiple": 2, "null_or_duplicate_rate_points": 10},
    }


def target_catalog(decomposition, clock, annotations):
    available = {}
    for driver in decomposition["drivers"]:
        if driver["id"] != "segment_total":
            available[driver["id"]] = {
                "test": "factor_attribution",
                "value": driver["contribution"],
                "row_ids": sorted(set(sum(decomposition["row_ids"], []))),
                "low": min(decomposition["observed_counts"]) < decomposition["minimum_rows"]
                or decomposition["product_matches_observed_levels"] is False,
            }
    for s in decomposition["segments"]:
        available[s["id"]] = {
            "test": "segment_contribution",
            "value": s["change"],
            "low": s["low_confidence"],
            "row_ids": s["row_ids"],
            "segment": s,
        }
    for i, event in enumerate(clock["one_offs"]):
        available[f"event-{i}"] = {
            "test": "single_event",
            "value": exact(F(clock["change_with_all"]) - F(event["change_without"])),
            "low": min(decomposition["observed_counts"]) < decomposition["minimum_rows"],
            "row_ids": event["row_ids"],
        }
    if clock["point"]["status"] == "candidate":
        for note in annotations:
            available[f"timing-{note['id']}"] = {
                "test": "time_alignment",
                "value": clock["point"]["size_per_bucket"],
                "low": True,
                "row_ids": clock["point"]["row_ids"],
                "annotation": note["id"],
            }
    return available


def decoys(pair, repeats=3):
    """Seeded random memberships, independent of reviewer dimensions."""
    findings = []
    for seed in range(repeats):
        generator = Random(seed)
        values = [ZERO] * 4
        counts = [0] * 4
        for side, part in enumerate(pair):
            for row in sorted(observed(part), key=lambda r: r.rid):
                group = generator.randrange(len(values))
                values[group] += row.measures["target"] * (1 if side else -1)
                counts[group] += 1
        findings.append(
            {
                "seed": seed,
                "groups": len(values),
                "group_rows": counts,
                "largest_absolute_change": exact(max(map(abs, values))),
            }
        )
    return findings


def wide_scan(pair, segments, minimum):
    size = len(segments)
    # This is a stricter evidence floor, not a p-value or significance test.
    multiplier = max(1, ceil(log2(max(2, size))))
    baseline = decoys(pair)
    floor = median([F(x["largest_absolute_change"]) for x in baseline])
    row_floor = minimum * multiplier if size >= 10 else minimum
    direction = delta(pair)
    eligible = []
    for segment in segments:
        sizes = [n for n in (segment["rows_a"], segment["rows_b"]) if n]
        change = F(segment["change"])
        if min(sizes) >= row_floor and abs(change) > floor and change * direction > 0:
            eligible.append(abs(change))
    strong_coverage = bool(direction and sum(eligible, ZERO) >= abs(direction) / 2)
    return {
        "scanned": size,
        "wide_scan": size >= 10,
        "decoys": baseline,
        "minimum_rows_per_side": row_floor,
        "decoy_floor": exact(floor),
        "supported_directional_coverage_pct": (
            share(sum(eligible, ZERO), abs(direction)) if size >= 10 else None
        ),
        "drivers_supported_by_wide_scan": size < 10 or strong_coverage,
        "threshold": (
            "Wide scans require log2-scaled counts and movement above the median largest random-bucket "
            "movement. Aggregate factors are fragile if these groups support less than half the net change."
        ),
    }


def lookup_targets(pair, plan, clock):
    # Use the stable segment values for cross-variant identities even if new/lost groups move.
    dec = decompose(pair, plan)
    facts = {d["id"]: F(d["contribution"]) for d in dec["drivers"]}
    facts.update({tuple(s["key"]): F(s["change"]) for s in dec["segments"]})
    for i, event in enumerate(clock["one_offs"]):
        removed = set(event["row_ids"])
        facts[f"event-{i}"] = delta(pair) - delta(
            tuple([r for r in part if r.rid not in removed] for part in pair)
        )
    return facts


def sensitivity(rows, pair, spec, plan, decomposition, clock, quality_variants):
    largest = next((e for e in clock["one_offs"] if e["kind"] == "largest_transaction"), None)
    variants = {}
    reference = date.fromisoformat(spec.reference_date)
    for n in (-1, 1):
        moved = [
            p.model_copy(
                update={
                    "start": (date.fromisoformat(p.start) + n * DAY).isoformat(),
                    "end": (date.fromisoformat(p.end) + n * DAY).isoformat(),
                }
            )
            for p in spec.periods
        ]
        complete = all(date.fromisoformat(p.end) <= reference for p in moved)
        covered = all(
            any(row.day == date.fromisoformat(p.start) for row in rows)
            and any(row.day == date.fromisoformat(p.end) - DAY for row in rows)
            for p in moved
        )
        variants[f"period_edges_{n:+}"] = (
            split_periods(rows, moved) if complete and covered else None
        )
    if largest:
        variants["drop_largest"] = tuple([r for r in p if r.rid != largest["key"]] for p in pair)
    variants.update(quality_variants)
    alternate = buckets(
        rows,
        min(date.fromisoformat(p.start) for p in spec.periods),
        max(date.fromisoformat(p.end) for p in spec.periods),
        spec,
        plan,
        1,
        day_width=2 if plan.bucket == "day" else 1,
    )
    alternate_timing = timing_candidate(alternate)
    original = clock["point"]
    timing_holds = original["status"] == alternate_timing["status"] == "candidate" and (
        F(original["size_per_bucket"]) * F(alternate_timing["size_per_bucket"]) > 0
    )
    base = lookup_targets(pair, plan, clock)
    segment_keys = {tuple(s["key"]): s["id"] for s in decomposition["segments"]}

    def family(k):
        return (
            "segment" if isinstance(k, tuple) else "event" if k.startswith("event-") else "driver"
        )

    def ranks(values):
        groups = defaultdict(list)
        for key in base:
            groups[family(key)].append((abs(values.get(key, ZERO)), key))
        output = {}
        for group in groups.values():
            last, rank = None, 0
            for index, (amount, key) in enumerate(sorted(group, key=lambda x: x[0], reverse=True)):
                if amount != last:
                    last, rank = amount, index
                output[key] = rank
        return output

    original_ranks = ranks(base)

    def stays(key, values, updated):
        return bool(base[key] * values.get(key, ZERO) > 0 and updated[key] <= original_ranks[key])

    sensitivity_results = {k: {} for k in base}
    for name, variant in variants.items():
        measured = lookup_targets(variant, plan, clock) if variant is not None else None
        updated = ranks(measured) if measured is not None else None
        for k in base:
            sensitivity_results[k][name] = (
                stays(k, measured, updated) if measured is not None else None
            )
    generator = Random(718)
    frequency = Counter()
    for _ in range(plan.bootstrap_repeats):
        sample = tuple(generator.choices(part, k=len(part)) if part else [] for part in pair)
        sampled = lookup_targets(sample, plan, clock)
        updated = ranks(sampled)
        frequency.update([k for k in base if stays(k, sampled, updated)])
    reported = {}
    for k in base:
        selected = segment_keys.get(k, k)
        valid = list(sensitivity_results[k].values())
        ratio = F(frequency[k], plan.bootstrap_repeats)
        known = [v for v in valid if v is not None]
        label = (
            "fragile"
            if ratio < F(1, 2) or known and not any(known)
            else (
                "holds"
                if ratio >= F(4, 5) and all(known) and len(known) == len(valid)
                else "partly holds"
            )
        )
        reported[selected] = {
            "label": label,
            "checks": sensitivity_results[k],
            "bootstrap_rank_retained": exact(ratio),
            "replicates": plan.bootstrap_repeats,
        }
    return {
        "targets": reported,
        "alternate_bucket_offset_days": 1,
        "alternate_bucket": "two-day" if plan.bucket == "day" else plan.bucket,
        "alternate_timing": alternate_timing,
        "timing_direction_holds": timing_holds,
        "bucket_note": "Shifted time buckets affect timing, while grouped totals over the same dates are unchanged.",
        "period_variants": list(variants),
        "method": "Seeded row bootstrap within each period. Counts retain the original signed direction and rank within the same target family.",
    }


def test_hypotheses(proposals, catalog, pair, clock, annotations, scan, robustness):
    results = []
    baseline_change = delta(pair)
    notes = {a["id"]: a for a in annotations}
    for proposal in proposals:
        target = proposal.target
        item = catalog[target]
        measured = F(item["value"])
        direction_ok = measured > 0 if proposal.expected_direction == "increase" else measured < 0
        aligned = direction_ok and measured * baseline_change > 0
        credible = not item["low"]
        group = item.get("segment")
        if group is not None and scan["wide_scan"]:
            sizes = [n for n in (group["rows_a"], group["rows_b"]) if n]
            credible = min(sizes) >= scan["minimum_rows_per_side"] and abs(measured) > F(
                scan["decoy_floor"]
            )
        if item["test"] == "factor_attribution" and not scan["drivers_supported_by_wide_scan"]:
            credible = False
        if item["test"] == "time_alignment":
            comparison_amount = ZERO
        else:
            comparison_amount = min(abs(measured), abs(baseline_change)) if aligned else ZERO
        note = notes.get(proposal.annotation)
        point = clock["point"].get("start")
        annotation_matches = bool(
            note
            and point
            and note["start"] <= point <= note["end"]
            and (note["scope"].strip().lower() == "all" or group and note["scope"] in group["key"])
        )
        robustness_result = robustness["targets"].get(target)
        if not robustness_result:
            robustness_result = {
                "label": "partly holds" if robustness["timing_direction_holds"] else "fragile",
                "checks": {"shifted_buckets": robustness["timing_direction_holds"]},
                "bootstrap_rank_retained": None,
            }
        fragile = not credible or robustness_result["label"] == "fragile"
        if not direction_ok or item["test"] == "time_alignment" and not annotation_matches:
            support = "contradicted"
        elif not aligned or fragile:
            support = "weak"
        elif (
            comparison_amount >= abs(baseline_change) / 2 and robustness_result["label"] == "holds"
        ):
            support = "strong"
        else:
            support = "partial"
        retained = robustness_result["bootstrap_rank_retained"]
        results.append(
            {
                "id": target,
                "test": item["test"],
                "label": "HYPOTHESIS",
                "expected_direction": proposal.expected_direction,
                "period": proposal.period,
                "support": support,
                "low_confidence": not credible,
                "observed_change_or_shift": exact(measured),
                "share_pct": share(comparison_amount, abs(baseline_change)),
                "credit_amount": exact(comparison_amount),
                "row_ids": item["row_ids"],
                "robustness": {
                    **robustness_result,
                    "label": "fragile" if fragile else robustness_result["label"],
                },
                "evidence_for": {
                    "observed_change_or_shift": exact(measured),
                    "direction_matches": direction_ok,
                    "supports_net_change": aligned,
                    "reported_event_aligned": annotation_matches,
                },
                "evidence_against": {
                    "opposing_change": exact(measured if not aligned else ZERO),
                    "held_rank_fraction": retained,
                    "contrary_or_unavailable_checks": [
                        k for k, held in robustness_result["checks"].items() if held is not True
                    ],
                    "limits": "Alternative mechanisms remain possible in observational data.",
                },
                "annotation": note["id"] if annotation_matches else None,
            }
        )
    levels = {"strong": 0, "partial": 1, "weak": 2, "contradicted": 3}
    results.sort(
        key=lambda r: (
            r["low_confidence"],
            levels[r["support"]],
            -F(r["credit_amount"]),
            r["annotation"] is None,
            r["id"],
        )
    )
    selected = set()
    remaining = abs(baseline_change)
    used = ZERO
    rowsets = {r["id"]: set(r["row_ids"]) for r in results}
    for row in results:
        current = rowsets[row["id"]]
        overlap = [r["id"] for r in results if r is not row and current & rowsets[r["id"]]]
        row["overlaps"] = overlap
        amount = ZERO
        if current and row["support"] in ("strong", "partial") and not current & selected:
            amount = min(remaining, F(row["credit_amount"]))
            if amount:
                selected |= current
        remaining -= amount
        used += amount
        row["unique_credit_pct"] = share(amount, abs(baseline_change))
    return {
        "ranked": results,
        "combined_explained_pct": share(used, abs(baseline_change)),
        "unexplained_pct": share(remaining, abs(baseline_change)),
        "overlap_check": bool(
            0 <= used <= abs(baseline_change) and used + remaining == abs(baseline_change)
        ),
        "overlap_method": "Conservative row-overlap exclusion in rank order. Overlapping hypotheses can each fit the change but receive no additional unique credit.",
    }
