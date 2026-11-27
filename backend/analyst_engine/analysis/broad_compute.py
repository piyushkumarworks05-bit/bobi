"""Canonical read-only queries and an independent raw-row Decimal/statistics path.

Only trusted application code derives presentation values. No cell text is executed.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction
from math import isclose, isfinite
import statistics
import re
from zoneinfo import ZoneInfo
from ..ingestion import RawTable
from ..errors import EngineError
from .contracts import Metric
from .sql import ident, ref, predicate, numeric
from .verify import check


def completeness(spec):
    if not spec.periods:
        return []
    reference = date.fromisoformat(spec.reference_date)
    # A period ending after the start of the reference day is incomplete, conservatively.
    return [date.fromisoformat(p.end) <= reference for p in spec.periods]


def effective_end(period, spec):
    return min(period.end, spec.reference_date)


def local_date(value, spec):
    if value is None or not value.strip():
        return None
    value = value.strip()
    try:
        if "T" in value or " " in value.strip():
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if instant.tzinfo is None:
                # Ambiguous/nonexistent DST wall times require source clarification.
                zone = ZoneInfo(spec.timezone)
                a, b = instant.replace(tzinfo=zone, fold=0), instant.replace(tzinfo=zone, fold=1)
                if a.utcoffset() != b.utcoffset():
                    return None
                instant = a
            return instant.astimezone(ZoneInfo(spec.timezone)).date()
        if len(value) == 10 and value[4] == "-" and value[7] == "-":
            return date.fromisoformat(value)
        formats = {"DD/MM/YYYY": "%d/%m/%Y", "MM/DD/YYYY": "%m/%d/%Y"}
        if spec.date_format in formats:
            return datetime.strptime(value, formats[spec.date_format]).date()
    except (ValueError, OverflowError):
        pass
    return None


def bucket_start(d, spec):
    if not d or not spec.bucket:
        return None
    if spec.bucket == "day":
        return d.isoformat()
    if spec.bucket == "week":
        return (d - timedelta(days=(d.weekday() - spec.week_start) % 7)).isoformat()
    if spec.bucket == "month":
        return d.replace(day=1).isoformat()
    start = spec.fiscal_year_start
    year = d.year - (d.month < start)
    offset = (d.month - start) % 12
    months = (year * 12 + start - 1) + (offset // 3 * 3 if spec.bucket == "quarter" else 0)
    return date(months // 12, months % 12 + 1, 1).isoformat()


def bucket_end(d, spec):
    if spec.bucket == "day":
        return d + timedelta(days=1)
    if spec.bucket == "week":
        return d + timedelta(days=7)
    months = d.year * 12 + d.month - 1 + {"month": 1, "quarter": 3, "year": 12}[spec.bucket]
    return date(months // 12, months % 12 + 1, 1)


def prepare(spec, tables, definitions):
    metrics = [Metric.model_validate(definitions[i]["spec"]) for i in spec.metric_ids]
    aliases = {m.table for m in metrics}
    if len(aliases) != 1:
        raise EngineError(
            "Broader analysis currently requires metrics from one approved table. Reviewed Module 5 joins remain available separately."
        )
    alias = metrics[0].table
    if alias not in tables:
        raise EngineError("Metric table is unavailable.")
    for c in spec.group_by + spec.unit_columns + ([spec.date_column] if spec.date_column else []):
        ref(c, tables)
        if c.split(".")[0] != alias:
            raise EngineError("All broader-analysis columns must belong to the metric table.")
    if spec.operation != "distribution" and any(
        m.aggregate not in ("sum", "count") for m in metrics
    ):
        raise EngineError(
            "Use additive sum/count metrics for comparisons, ratios, ranking and bucket accounting."
        )
    if spec.operation in ("distribution", "relationship") and any(not m.column for m in metrics):
        raise EngineError("Select numeric measure columns for distributions or relationships.")
    if spec.operation == "relationship" or spec.ratio_method == "average_of_ratios":
        if any(m.filters != metrics[0].filters for m in metrics) or any(
            not m.column for m in metrics
        ):
            raise EngineError(
                "Paired-row calculations require the same confirmed filters and numeric columns."
            )
    if spec.derived in ("difference", "share"):
        units = [m.conversion.target_currency if m.conversion else m.currency for m in metrics]
        if len(set(units)) > 1:
            raise EngineError(
                "Differences and shares require compatible confirmed units/currencies."
            )
    if numeric(spec.small_base) < 0:
        raise EngineError("Small-base threshold must be nonnegative.")
    if any(m.conversion and m.aggregate != "sum" for m in metrics):
        raise EngineError(
            "Currency conversion in broader analysis requires an additive sum metric."
        )
    source = tables[alias]
    rows = []
    for raw in source.rows:
        d = local_date(raw.get(spec.date_column.split(".")[1]), spec) if spec.date_column else None
        rows.append(
            {**raw, "m6date": d.isoformat() if d else None, "m6bucket": bucket_start(d, spec)}
        )
    cols = source.columns + [{"id": c, "name": c} for c in ("m6date", "m6bucket")]
    copied = {alias: RawTable(source.name, cols, rows)}
    queries = []
    scopes = [(p.label, p) for p in spec.periods] or [("all", None)]
    if len(set(p.label for p in spec.periods)) != len(spec.periods) or any(
        p.label in ("all", "undated") for p in spec.periods
    ):
        raise EngineError("Period labels must be distinct and cannot be all or undated.")
    if spec.periods:
        scopes += [("all", None)]
    if spec.date_column:
        scopes += [("undated", None)]
    for mi, m in enumerate(metrics):
        for label, period in scopes:
            groups = list(spec.group_by)
            if spec.operation == "series" and label != "undated":
                groups += [alias + ".m6bucket"]
            for grouped in [True, False] if groups else [False]:
                gs = groups if grouped else []
                params = []
                filters = [predicate(f, copied, params) for f in m.filters]
                dcol = ref(alias + ".m6date", copied)
                if period:
                    filters += [dcol + " >= ?", dcol + " < ?"]
                    params += [period.start, effective_end(period, spec)]
                elif spec.operation == "series" and label == "all":
                    filters += [f"({dcol} < ? OR {dcol} IS NULL)"]
                    params.append(spec.reference_date)
                if label == "undated":
                    filters += [dcol + " IS NULL"]
                if spec.operation == "series" and grouped:
                    filters += [dcol + " IS NOT NULL"]
                x = (
                    "1"
                    if not m.column
                    else f"CAST({ref(alias + '.' + m.column, copied)} AS DECIMAL(38,10))"
                )
                if m.conversion:
                    x = f"({x} * CAST(? AS DECIMAL(38,10)))"
                    # SELECT placeholders precede WHERE placeholders.
                    rate = str(numeric(m.conversion.rate))
                else:
                    rate = None
                # CTE-free single SELECT, with repeated bound rates for every occurrence.
                aggregate = (
                    "COUNT(*)"
                    if m.aggregate == "count"
                    else f"{dict(sum='SUM', mean='AVG', min='MIN', max='MAX')[m.aggregate]}({x})"
                )
                expressions = [
                    aggregate + " AS value",
                    "COUNT(*) AS n",
                    (
                        "COUNT(*)"
                        if not m.column
                        else f"COUNT({ref(alias + '.' + m.column, copied)})"
                    )
                    + " AS non_null",
                ]
                if spec.operation == "distribution":
                    expressions += [
                        f"{func}({x}) AS {key}"
                        for key, func in [
                            ("min", "MIN"),
                            ("max", "MAX"),
                            ("mean", "AVG"),
                            ("median", "MEDIAN"),
                        ]
                    ]
                    expressions += [
                        f"QUANTILE_CONT({x}, {p}) AS {key}"
                        for key, p in [
                            ("p25", "0.25"),
                            ("p75", "0.75"),
                            ("p90", "0.90"),
                            ("p95", "0.95"),
                        ]
                    ]
                if spec.operation == "relationship" or spec.ratio_method == "average_of_ratios":
                    other = metrics[1]
                    y = f"CAST({ref(alias + '.' + other.column, copied)} AS DECIMAL(38,10))"
                    # Conversion in paired relationships would require carefully repeated rate parameters.
                    if any(m.conversion for m in metrics):
                        raise EngineError(
                            "Paired-row relationships/average ratios require measures already in approved units."
                        )
                    if spec.operation == "relationship":
                        expressions += [
                            f"CASE WHEN COUNT(CASE WHEN {x} IS NOT NULL AND {y} IS NOT NULL THEN 1 END)>1 AND STDDEV_POP(CASE WHEN {y} IS NOT NULL THEN {x} END)>0 AND STDDEV_POP(CASE WHEN {x} IS NOT NULL THEN {y} END)>0 THEN CORR({x}, {y}) ELSE NULL END AS correlation",
                            f"COUNT(CASE WHEN {x} IS NOT NULL AND {y} IS NOT NULL THEN 1 END) AS paired_n",
                        ]
                    else:
                        expressions += [
                            f"AVG({x} / NULLIF({y},0)) AS row_ratio",
                            f"COUNT(CASE WHEN {x} IS NULL OR {y} IS NULL OR {y}=0 THEN 1 END) AS undefined_rows",
                        ]
                selections = [f"{ref(g, copied)} AS g{i}" for i, g in enumerate(gs)] + expressions
                sql = "SELECT " + ", ".join(selections) + " FROM " + ident(alias)
                if filters:
                    sql += " WHERE " + " AND ".join("(" + f + ")" for f in filters)
                if gs:
                    sql += (
                        " GROUP BY "
                        + ", ".join(ref(g, copied) for g in gs)
                        + " ORDER BY "
                        + ", ".join(f"g{i} NULLS FIRST" for i in range(len(gs)))
                    )
                if rate:
                    params = [rate] * sum(e.count("?") for e in expressions) + params
                queries.append(
                    {
                        "key": f"{mi}:{label}:{'groups' if grouped else 'total'}",
                        "metric": mi,
                        "scope": label,
                        "period": period.model_dump() if period else None,
                        "groups": gs,
                        "sql": sql,
                        "parameters": params,
                    }
                )
    return metrics, copied, queries


def accepts(row, filters):
    for f in filters:
        v = row[f.column.split(".")[1]]
        if f.op == "is_null":
            ok = v is None
        elif f.op == "not_null":
            ok = v is not None
        elif v is None:
            ok = False
        else:
            w = f.value
            if f.kind == "number":
                v, w = numeric(v), numeric(w)
            elif f.kind == "date":
                v, w = date.fromisoformat(v), date.fromisoformat(w)
            if f.op == "ieq":
                if not v.isascii() or not w.isascii():
                    raise EngineError(
                        "Case-insensitive non-ASCII filters need reviewed normalization."
                    )
                ok = v.lower() == w.lower()
            else:
                ok = {
                    "eq": lambda: v == w,
                    "ne": lambda: v != w,
                    "gt": lambda: v > w,
                    "ge": lambda: v >= w,
                    "lt": lambda: v < w,
                    "le": lambda: v <= w,
                }[f.op]()
        if not ok:
            return False
    return True


def quantile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    pos = Decimal(len(values) - 1) * fraction
    lo = int(pos)
    hi = min(lo + 1, len(values) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def clean_number(v):
    if v is None:
        return None
    if isinstance(v, float) and not isfinite(v):
        return None
    return str(v)


def independent_queries(spec, metrics, copied, queries):
    """No DuckDB, SQL parsing or SQL execution; evidence contains exact source r-IDs."""
    rows = next(iter(copied.values())).rows
    output, accounting = {}, {}
    with localcontext() as ctx:
        ctx.prec = 70
        for q in queries:
            m = metrics[q["metric"]]
            groups = defaultdict(list)
            rejected = defaultdict(list)
            if not q["groups"]:
                groups[()] = []
            for row in rows:
                why = None
                if not accepts(row, m.filters):
                    why = "confirmed_metric_filters"
                elif q["scope"] == "undated" and row["m6date"] is not None:
                    why = "dated"
                elif q["period"] and not (
                    row["m6date"]
                    and q["period"]["start"]
                    <= row["m6date"]
                    < min(q["period"]["end"], spec.reference_date)
                ):
                    why = "undated_or_outside_period"
                elif (
                    spec.operation == "series"
                    and q["scope"] == "all"
                    and row["m6date"]
                    and row["m6date"] >= spec.reference_date
                ):
                    why = "at_or_after_reference_date"
                elif spec.operation == "series" and q["groups"] and row["m6date"] is None:
                    why = "undated_separate_amount"
                if why:
                    rejected[why].append(row["_row_id"])
                    continue
                key = tuple(row[g.split(".")[1]] for g in q["groups"])
                groups[key].append(row)
            result = []
            lineage = []
            for key, group in sorted(
                groups.items(), key=lambda item: tuple((v is not None, v or "") for v in item[0])
            ):
                values = [
                    numeric(r[m.column]) for r in group if m.column and r[m.column] is not None
                ]
                if m.conversion:
                    values = [v * numeric(m.conversion.rate) for v in values]
                val = (
                    Decimal(len(group))
                    if m.aggregate == "count"
                    else (
                        None
                        if not values
                        else {
                            "sum": lambda: sum(values, Decimal(0)),
                            "mean": lambda: sum(values, Decimal(0)) / len(values),
                            "min": lambda: min(values),
                            "max": lambda: max(values),
                        }[m.aggregate]()
                    )
                )
                item = {
                    **{f"g{i}": v for i, v in enumerate(key)},
                    "value": clean_number(val),
                    "n": str(len(group)),
                    "non_null": str(len(group) if not m.column else len(values)),
                }
                if spec.operation == "distribution":
                    item.update(
                        {
                            k: clean_number(v)
                            for k, v in {
                                "min": min(values) if values else None,
                                "max": max(values) if values else None,
                                "mean": statistics.mean(values) if values else None,
                                "median": statistics.median(values) if values else None,
                                **{
                                    k: quantile(values, Decimal(p))
                                    for k, p in [
                                        ("p25", ".25"),
                                        ("p75", ".75"),
                                        ("p90", ".90"),
                                        ("p95", ".95"),
                                    ]
                                },
                            }.items()
                        }
                    )
                if spec.operation == "relationship" or spec.ratio_method == "average_of_ratios":
                    pairs = [
                        (numeric(r[m.column]), numeric(r[metrics[1].column]))
                        for r in group
                        if r[m.column] is not None and r[metrics[1].column] is not None
                    ]
                    if spec.operation == "relationship":
                        try:
                            corr = statistics.correlation(
                                [float(x) for x, y in pairs], [float(y) for x, y in pairs]
                            )
                        except statistics.StatisticsError:
                            corr = None
                        item.update(correlation=clean_number(corr), paired_n=str(len(pairs)))
                    else:
                        ratios = [x / y for x, y in pairs if y != 0]
                        item.update(
                            row_ratio=clean_number(statistics.mean(ratios) if ratios else None),
                            undefined_rows=str(len(group) - len(ratios)),
                        )
                result.append(item)
                lineage.append({"group": list(key), "row_ids": [r["_row_id"] for r in group]})
            output[q["key"]] = result
            accounting[q["key"]] = {
                "rows_in": len(rows),
                "rows_filtered": sum(map(len, rejected.values())),
                "rows_out": sum(len(g) for g in groups.values()),
                "result_rows": len(result),
                "filtered_reasons": dict(rejected),
                "lineage": lineage,
            }
    return output, accounting


def equivalent(actual, expected, mean_keys=()):
    if actual.keys() != expected.keys():
        return False
    approximate = {"mean", "median", "p25", "p75", "p90", "p95", "correlation", "row_ratio"}
    for key, wanted in expected.items():
        got = actual[key]
        if len(got) != len(wanted):
            return False
        for a, b in zip(got, wanted):
            if a.keys() != b.keys():
                return False
            for field, v in b.items():
                w = a[field]
                if field.startswith("g") or v is None or w is None:
                    if v != w:
                        return False
                elif field in approximate or (field == "value" and key in mean_keys):
                    if not isclose(float(v), float(w), rel_tol=1e-10, abs_tol=1e-10):
                        return False
                elif Decimal(str(v)) != Decimal(str(w)):
                    return False
    return True


def divide(a, b, independent=False):
    if a is None or b is None or Decimal(str(b)) == 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 50
        if independent:
            return str(Decimal(str(a)) / Decimal(str(b)))
        fraction = Fraction(str(a)) / Fraction(str(b))
        return str(Decimal(fraction.numerator) / Decimal(fraction.denominator))


def presentation(spec, metrics, executed, independent=False):
    with localcontext() as ctx:
        ctx.prec = 50
        return _presentation(spec, metrics, executed, independent)


def _presentation(spec, metrics, executed, independent=False):
    """Presentation arithmetic uses Fraction on SQL values, Decimal on independent values."""

    def total(mi=0, scope="all"):
        return executed[f"{mi}:{scope}:total"][0]

    def grouped(mi=0, scope="all"):
        return executed.get(f"{mi}:{scope}:groups", executed[f"{mi}:{scope}:total"])

    scope = spec.periods[0].label if spec.periods else "all"
    result = []
    if spec.operation == "comparison":
        a, b = (total(0, p.label) for p in spec.periods)
        change = (
            None
            if a["value"] is None or b["value"] is None
            else str(Decimal(b["value"]) - Decimal(a["value"]))
        )
        pct = divide(change, a["value"], independent)
        result = [
            {
                "period_a": spec.periods[0].label,
                "period_b": spec.periods[1].label,
                "value_a": a["value"],
                "value_b": b["value"],
                "absolute_change": change,
                "percentage_change": str(Decimal(pct) * 100) if pct is not None else None,
                "rows_a": a["n"],
                "rows_b": b["n"],
                "base": a["value"],
                "small_base": a["value"] is not None
                and abs(Decimal(a["value"])) <= numeric(spec.small_base),
            }
        ]
    elif spec.operation == "derived":
        left = grouped(0, scope)
        right = grouped(1, scope)
        lookup = {tuple(r.get(f"g{i}") for i in range(len(spec.group_by))): r for r in right}
        for a in left:
            key = tuple(a.get(f"g{i}") for i in range(len(spec.group_by)))
            b = lookup.get(key, {"value": None, "n": "0"})
            numerator, denominator = a["value"], b["value"]
            if spec.derived == "share":
                denominator = total(1, scope)["value"]
            if spec.derived == "difference":
                value = (
                    None
                    if numerator is None or denominator is None
                    else str(Decimal(numerator) - Decimal(denominator))
                )
            elif spec.ratio_method == "average_of_ratios":
                value = a["row_ratio"]
            else:
                value = divide(numerator, denominator, independent)
            if spec.derived == "share" and value is not None:
                value = str(Decimal(value) * 100)
            result.append(
                {
                    **{f"g{i}": v for i, v in enumerate(key)},
                    "numerator": numerator,
                    "denominator": denominator,
                    "value": value,
                    "defined": value is not None,
                    "method": spec.ratio_method if spec.derived == "ratio" else spec.derived,
                    "n": a["n"],
                }
            )
    elif spec.operation == "ranking":
        rows = grouped(0, scope)
        ordered = sorted(
            rows,
            key=lambda r: tuple(
                (r.get(f"g{i}") is not None, r.get(f"g{i}") or "")
                for i in range(len(spec.group_by))
            ),
        )
        defined = [r for r in ordered if r["value"] is not None]
        defined.sort(key=lambda r: Decimal(r["value"]), reverse=spec.direction == "top")
        selected = defined[: spec.n]
        if spec.ties == "include" and selected:
            selected = [
                r
                for r in defined
                if (
                    Decimal(r["value"]) >= Decimal(selected[-1]["value"])
                    if spec.direction == "top"
                    else Decimal(r["value"]) <= Decimal(selected[-1]["value"])
                )
            ]
        rest = [r for r in rows if r not in selected]
        result = [{**r, "is_other": False} for r in selected]
        other_values = [Decimal(r["value"]) for r in rest if r["value"] is not None]
        result.append(
            {
                **{f"g{i}": None for i in range(len(spec.group_by))},
                "value": None if rest and not other_values else str(sum(other_values, Decimal(0))),
                "n": str(sum(int(r["n"]) for r in rest)),
                "non_null": str(sum(int(r["non_null"]) for r in rest)),
                "is_other": True,
            }
        )
    elif spec.operation == "multiple":
        for mi in range(len(metrics)):
            for row in grouped(mi, scope):
                result.append({**row, "metric": metrics[mi].name, "metric_index": mi})
    elif spec.operation == "series":
        previous = {}
        for row in grouped(0, scope):
            key = tuple(row.get(f"g{i}") for i in range(len(spec.group_by)))
            bucket = row[f"g{len(spec.group_by)}"]
            value = row["value"]
            prior = previous.get(key)
            end = bucket_end(date.fromisoformat(bucket), spec).isoformat()
            complete = end <= spec.reference_date
            clipped = bool(spec.periods) and (
                spec.periods[0].start > bucket or spec.periods[0].end < end
            )
            item = {
                **row,
                "bucket": bucket,
                "bucket_end_exclusive": end,
                "timezone": spec.timezone,
                "period_status": "complete" if complete and not clipped else "incomplete",
                "range_clips_bucket": clipped,
            }
            if spec.period_over_period:
                # Sparse observed buckets are not assumed to be consecutive periods.
                item["previous_observed_bucket"] = prior[0] if prior else None
                item["previous_bucket_is_adjacent"] = (
                    bool(prior)
                    and bucket_end(date.fromisoformat(prior[0]), spec).isoformat() == bucket
                )
                item["small_base"] = (
                    bool(prior)
                    and prior[1] is not None
                    and abs(Decimal(prior[1])) <= numeric(spec.small_base)
                )
                item["absolute_change"] = (
                    str(Decimal(value) - Decimal(prior[1]))
                    if prior and value is not None and prior[1] is not None
                    else None
                )
                pct = divide(item["absolute_change"], prior[1] if prior else None, independent)
                item["percentage_change"] = str(Decimal(pct) * 100) if pct is not None else None
            previous[key] = (bucket, value)
            result.append(item)
    else:
        result = [dict(r) for r in grouped(0, scope)]
        if spec.operation == "distribution":
            for r in result:
                r["mean_median_diverge"] = (
                    r["mean"] is not None
                    and r["median"] is not None
                    and abs(Decimal(r["mean"]) - Decimal(r["median"]))
                    > max(abs(Decimal(r["median"])), Decimal("0.0000000001")) / 2
                )
    return result


def verification(spec, metrics, copied, queries, actual, expected, accounting, result, minimum):
    checks = [
        check(
            "recomputation",
            equivalent(
                actual,
                expected,
                {q["key"] for q in queries if metrics[q["metric"]].aggregate == "mean"},
            ),
            {
                "path": "DuckDB aggregates versus independent Python Decimal/statistics; approximate statistics tolerance 1e-10, additive totals exact."
            },
        )
    ]
    other_result = presentation(spec, metrics, expected, True)

    def comparable(a, b):
        if type(a) is not type(b):
            return False
        if isinstance(a, list):
            return len(a) == len(b) and all(comparable(x, y) for x, y in zip(a, b))
        if isinstance(a, dict):
            return a.keys() == b.keys() and all(comparable(a[k], b[k]) for k in a)
        if a == b:
            return True
        try:
            return isclose(float(a), float(b), rel_tol=1e-10, abs_tol=1e-10)
        except (TypeError, ValueError):
            return False

    checks.append(
        check(
            "comparison_ratio_recomputation",
            comparable(result, other_result),
            {"independent_result": other_result},
            applicable=spec.operation in ("comparison", "derived", "series"),
        )
    )
    checks.append(
        check(
            "row_accounting",
            all(a["rows_in"] == a["rows_filtered"] + a["rows_out"] for a in accounting.values()),
            accounting,
        )
    )
    periods = []
    for p, complete in zip(spec.periods, completeness(spec)):
        end = effective_end(p, spec)
        periods.append(
            {
                **p.model_dump(),
                "days": (date.fromisoformat(p.end) - date.fromisoformat(p.start)).days,
                "used_end": end if end > p.start else None,
                "observed_days": max(
                    0, (date.fromisoformat(end) - date.fromisoformat(p.start)).days
                ),
                "status": "complete" if complete else "incomplete",
            }
        )
    checks.append(
        check(
            "period_alignment",
            True,
            {
                "periods": periods,
                "equal_length": len({p["observed_days"] for p in periods}) <= 1,
                "reference_date": spec.reference_date,
                "timezone": spec.timezone,
                "boundary_rule": "start inclusive; end exclusive",
                "note": "The reference is the start of a local day. Later rows are excluded from dated comparisons and series. Totals are not normalized.",
                "future_dated_row_ids": [
                    r["_row_id"]
                    for r in next(iter(copied.values())).rows
                    if spec.reference_date and r["m6date"] and r["m6date"] >= spec.reference_date
                ],
                "bucket_statuses": [
                    {"bucket": r["bucket"], "status": r["period_status"]}
                    for r in result
                    if "bucket" in r
                ],
            },
            applicable=bool(spec.periods) or spec.operation == "series",
        )
    )
    coverage = []
    for q in queries:
        if not q["groups"]:
            continue
        total_key = f"{q['metric']}:{q['scope']}:total"
        group_sum = sum(
            (Decimal(r["value"]) for r in actual[q["key"]] if r["value"] is not None), Decimal(0)
        )
        total = actual[total_key][0]["value"]
        missing = Decimal(0)
        if spec.operation == "series":
            # Within an explicit dated range, undated rows lie outside the range and are separately disclosed.
            if not q["period"]:
                missing = Decimal(actual[f"{q['metric']}:undated:total"][0]["value"] or "0")
        coverage.append(
            {
                "query": q["key"],
                "groups_sum": str(group_sum),
                "undated": str(missing),
                "total": total,
                "matches": total is None
                and not actual[q["key"]]
                or Decimal(total or "0") == group_sum + missing,
            }
        )
    additive = all(m.aggregate in ("sum", "count") for m in metrics)
    checks.append(
        check(
            "bucket_accounting",
            all(r["matches"] for r in coverage),
            {
                "comparisons": coverage,
                "undated": {k: v for k, v in actual.items() if ":undated:" in k},
            },
            applicable=spec.operation == "series",
        )
    )
    checks.append(
        check(
            "reconciliation",
            all(r["matches"] for r in coverage),
            {
                "comparisons": coverage,
                "approved_column_totals": {k: v for k, v in actual.items() if ":all:total" in k},
                "scope": "Metric filters and approved conversion are applied; known figures are tested only at their defined whole-metric scope.",
            },
            applicable=additive,
        )
    )
    ranking = []
    if spec.operation == "ranking":
        scope = spec.periods[0].label if spec.periods else "all"
        total = actual[f"0:{scope}:total"][0]["value"]
        displayed = sum((Decimal(r["value"]) for r in result if r["value"] is not None), Decimal(0))
        ranking = [
            {
                "displayed_sum": str(displayed),
                "whole": total,
                "other_present": sum(r["is_other"] for r in result) == 1,
                "matches": displayed == Decimal(total or "0"),
            }
        ]
    checks.append(
        check(
            "group_coverage",
            all(r["matches"] and r["other_present"] for r in ranking),
            {"ranking": ranking, "tie_policy": spec.ties},
            applicable=spec.operation == "ranking",
        )
    )
    undefined = [
        r
        for r in result
        if r.get("defined") is False
        or ("percentage_change" in r and r["percentage_change"] is None)
    ]
    checks.append(
        check(
            "denominator_safety",
            all(r.get("value") is None for r in result if r.get("defined") is False),
            {"not_defined": undefined, "render_null_as": "not defined"},
            applicable=spec.operation in ("comparison", "derived", "series"),
        )
    )
    checks.append(
        check(
            "small_base",
            True,
            {"threshold": spec.small_base, "flagged": [r for r in result if r.get("small_base")]},
            applicable=spec.operation in ("comparison", "series"),
        )
    )
    rows = next(iter(copied.values())).rows
    units = {}
    unit_columns = set(spec.unit_columns)
    if spec.operation in ("comparison", "series"):
        alias, table = next(iter(copied.items()))
        for col in table.columns:
            tokens = re.findall(r"[a-z0-9]+", (col.get("name") or "").casefold())
            if "currency" in tokens or "uom" in tokens or "denomination" in tokens:
                unit_columns.add(f"{alias}.{col['id']}")
    for column in sorted(unit_columns):
        cid = column.split(".")[1]
        relevant = [
            r
            for r in rows
            if any(accepts(r, m.filters) for m in metrics)
            and (
                not spec.periods
                or any(
                    r["m6date"] and p.start <= r["m6date"] < effective_end(p, spec)
                    for p in spec.periods
                )
            )
            and (spec.operation != "series" or not r["m6date"] or r["m6date"] < spec.reference_date)
        ]
        observed = sorted({r[cid] for r in relevant if r[cid] is not None and r[cid].strip()})
        unknown = [r["_row_id"] for r in relevant if r[cid] is None or not r[cid].strip()]
        units[column] = {
            "values": observed,
            "unknown_row_ids": unknown,
            "row_ids": {v: [r["_row_id"] for r in relevant if r[cid] == v] for v in observed},
        }
    checks.append(
        check(
            "units_currencies",
            all(len(v["values"]) <= 1 and not v["unknown_row_ids"] for v in units.values()),
            {
                "columns": units,
                "reviewer_statement": spec.units_statement,
                "question": "Confirm compatible units or approve a source correction/conversion before comparison.",
            },
        )
    )
    samples = []
    for q in queries:
        if q["scope"] in ("all", "undated") and spec.periods:
            continue
        for r in actual[q["key"]]:
            n = int(r.get("paired_n", r["non_null"]))
            samples.append(
                {
                    "query": q["key"],
                    "group": {k: v for k, v in r.items() if k.startswith("g")},
                    "n": n,
                    "confidence": "low-confidence" if n < minimum else "descriptive",
                    "minimum": minimum,
                }
            )
    checks.append(
        check(
            "sample_size",
            True,
            {
                "samples": samples,
                "note": "Descriptive results only; sample size does not establish significance.",
            },
        )
    )
    known = []
    for i, m in enumerate(metrics):
        if m.known_figure is not None:
            got = actual[f"{i}:all:total"][0]["value"]
            known.append(
                {
                    "metric": m.name,
                    "expected": m.known_figure,
                    "computed": got,
                    "matches": got is not None and Decimal(got) == numeric(m.known_figure),
                }
            )
    checks.append(
        check(
            "known_figure",
            all(r["matches"] for r in known),
            {"comparisons": known},
            applicable=bool(known),
        )
    )
    simpson = {
        "flagged": False,
        "groups": [],
        "note": "Descriptive direction reversal, not a causal explanation.",
    }
    if spec.operation == "comparison" and spec.group_by:
        a, b = (actual[f"0:{p.label}:groups"] for p in spec.periods)

        def key(r):
            return tuple(r.get(f"g{i}") for i in range(len(spec.group_by)))

        lookup = {key(r): r for r in b}
        overall = result[0]["absolute_change"]
        for r in a:
            s = lookup.get(key(r))
            if (
                s
                and min(int(r["non_null"]), int(s["non_null"])) >= minimum
                and r["value"] is not None
                and s["value"] is not None
            ):
                change = Decimal(s["value"]) - Decimal(r["value"])
                simpson["groups"].append(
                    {
                        "group": list(key(r)),
                        "value_a": r["value"],
                        "value_b": s["value"],
                        "rows_a": r["n"],
                        "rows_b": s["n"],
                        "change": str(change),
                        "opposite": overall is not None and change * Decimal(overall) < 0,
                    }
                )
        simpson["flagged"] = (
            bool(simpson["groups"])
            and sum(g["opposite"] for g in simpson["groups"]) > len(simpson["groups"]) / 2
        )
        simpson["overall_change"] = overall
    checks.append(
        check(
            "simpson_guard",
            True,
            simpson,
            applicable=spec.operation == "comparison" and bool(spec.group_by),
        )
    )
    sanity = [] if result else [{"reason": "No groups matched the confirmed definition."}]
    for i, m in enumerate(metrics):
        for q in queries:
            if q["metric"] != i:
                continue
            for r in actual[q["key"]]:
                if r["value"] is not None and (
                    (m.nonnegative and Decimal(r["value"]) < 0)
                    or (m.percentage and not 0 <= Decimal(r["value"]) <= 100)
                ):
                    sanity.append(
                        {
                            "query": q["key"],
                            "value": r["value"],
                            "reason": "Outside confirmed metric bounds",
                        }
                    )
    if spec.derived == "share":
        for r in result:
            if r["value"] is not None and not 0 <= Decimal(r["value"]) <= 100:
                sanity.append(
                    {
                        "value": r["value"],
                        "reason": "A share is outside zero to a whole percentage.",
                    }
                )
    checks.append(
        check(
            "sanity",
            not sanity,
            {
                "issues": sanity,
                "empty_result": not result,
                "empty_scopes": [
                    k for k, v in actual.items() if not v or all(int(r["n"]) == 0 for r in v)
                ],
                "undefined_correlation": spec.operation == "relationship"
                and any(r.get("correlation") is None for r in result),
            },
        )
    )
    checks.append(
        check(
            "join_safety",
            True,
            {
                "reason": "No join in this Module 6 plan; existing reviewed join workflow is unchanged."
            },
            applicable=False,
        )
    )
    return checks
