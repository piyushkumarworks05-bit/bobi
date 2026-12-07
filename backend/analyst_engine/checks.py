"""Module 4: deterministic, read-only questions. No business metric is inferred.

Source labels are advisory role hints, never confirmed semantics. All data changes
remain explicit proposals in the unchanged Module 3 engine.
"""

from __future__ import annotations

import hashlib
import json
import functools
import math
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from difflib import SequenceMatcher
from functools import wraps
from pathlib import Path

from .errors import EngineError
from .numbers import exact_sum, multiply, number, render, precision

CHECK_NAMES = (
    "outliers",
    "unit_scale",
    "range_plausibility",
    "mixed_formats",
    "duplicates",
    "category_variants",
    "internal_patterns",
    "missing_values",
    "arithmetic_consistency",
    "reconciliation",
)
DETECTOR_BUILD = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
ROLES = {
    "numeric",
    "money",
    "quantity",
    "percent",
    "ratio",
    "price",
    "identifier",
    "phone",
    "email",
    "date",
    "category",
    "ignore",
}
CURRENCIES = re.compile(r"₹|\$|€|£|\b(?:INR|USD|EUR|GBP|AED|JPY|CAD|AUD)\b", re.I)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def divide(a, b):
    if not b:
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        return a / b


def median(values):
    values = sorted(values)
    n = len(values)
    return (
        values[n // 2] if n % 2 else divide(exact_sum(values[n // 2 - 1 : n // 2 + 1]), Decimal(2))
    )


def quantile(values, numerator, denominator=4):
    values = sorted(values)
    if len(values) == 1:
        return values[0]
    position = Decimal(len(values) - 1) * Decimal(numerator) / Decimal(denominator)
    lo = int(position)
    fraction = position - lo
    return exact_sum(
        [values[lo], multiply(values[min(lo + 1, len(values) - 1)] - values[lo], fraction)]
    )


def _log10(value):
    """Base-10 log of a positive Decimal for clustering heuristics only (never reported)."""
    f = float(value)
    if 1e-300 < f < 1e300:
        return math.log10(f)
    return float(value.log10())


@functools.lru_cache(maxsize=8192)
def _label(name):
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name or "")
    return re.sub(r"[^a-z0-9]+", "_", expanded.casefold()).strip("_")


@dataclass
class CheckConfig:
    reference_date: str = field(default_factory=lambda: date.today().isoformat())
    question_cap: int = 15
    roles: dict[str, str] = field(default_factory=dict)
    date_formats: dict[str, list[str]] = field(default_factory=dict)
    future_days: int = 30
    past_days: int = 3650
    near_keys: list[str] = field(default_factory=list)
    near_time_column: str | None = None
    near_window_seconds: int = 1800
    known_figures: list[dict] = field(default_factory=list)
    outlier_multiple: str = "2.5"
    category_similarity: float = 0.84
    max_category_values: int = 200

    def validate(self, table):
        try:
            date.fromisoformat(self.reference_date)
        except (ValueError, TypeError) as exc:
            raise EngineError("reference_date must be an ISO calendar date.") from exc
        cids = {c["id"] for c in table.columns}
        for value, lower, upper in (
            (self.question_cap, 1, 1000),
            (self.future_days, 0, 365000),
            (self.past_days, 0, 365000),
            (self.near_window_seconds, 0, 604800),
            (self.max_category_values, 2, 2000),
        ):
            if type(value) is not int or not lower <= value <= upper:
                raise EngineError("Check limits must be integers in their supported range.")
        if (
            not isinstance(self.roles, dict)
            or not set(self.roles) <= cids
            or any(not isinstance(v, str) or v not in ROLES for v in self.roles.values())
        ):
            raise EngineError("roles must map existing column IDs to supported roles.")
        if not isinstance(self.date_formats, dict) or not set(self.date_formats) <= cids:
            raise EngineError("date_formats must map existing column IDs to format lists.")
        for formats in self.date_formats.values():
            if (
                not isinstance(formats, list)
                or not formats
                or any(f not in ("%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d") for f in formats)
            ):
                raise EngineError("Supported explicit dates: %d/%m/%Y, %m/%d/%Y, %Y-%m-%d.")
        if (
            not isinstance(self.near_keys, list)
            or not all(isinstance(k, str) for k in self.near_keys)
            or len(set(self.near_keys)) != len(self.near_keys)
            or not set(self.near_keys) <= cids
        ):
            raise EngineError("near_keys must list unique existing columns.")
        if self.near_time_column is not None and (
            not isinstance(self.near_time_column, str) or self.near_time_column not in cids
        ):
            raise EngineError("Unknown near_time_column.")
        if (
            number(self.outlier_multiple) <= 1
            or type(self.category_similarity) not in (int, float)
            or not 0.5 <= self.category_similarity <= 1
        ):
            raise EngineError("Invalid statistical thresholds.")
        if not isinstance(self.known_figures, list) or len(self.known_figures) > 20:
            raise EngineError("Supply at most 20 known figures.")
        ids = {r["_row_id"] for r in table.rows}
        for figure in self.known_figures:
            if (
                not isinstance(figure, dict)
                or set(figure) - {"column", "expected", "interpretation", "row_ids"}
                or figure.get("column") not in cids
            ):
                raise EngineError(
                    "A known figure needs column, expected, interpretation and optional row_ids."
                )
            number(figure.get("expected"))
            if (
                not isinstance(figure.get("interpretation"), str)
                or not figure["interpretation"].strip()
            ):
                raise EngineError(
                    "State the business interpretation and scope for each known figure."
                )
            if "row_ids" in figure and (
                not isinstance(figure["row_ids"], list)
                or not all(isinstance(r, str) for r in figure["row_ids"])
                or not set(figure["row_ids"]) <= ids
            ):
                raise EngineError("Known-figure scope must use existing row IDs.")


class Context:
    def __init__(self, table, config=None):
        self.table = table
        self.config = config or CheckConfig()
        self.config.validate(table)
        self.names = {c["id"]: c["name"] for c in table.columns}
        self.by_id = {r["_row_id"]: r for r in table.rows}
        self.numeric = {}
        self.unsupported_numeric = defaultdict(list)
        for cid in self.names:
            pairs = []
            for row in table.rows:
                try:
                    pairs.append((row["_row_id"], number(row[cid])))
                except EngineError:
                    if row[cid] not in (None, ""):
                        self.unsupported_numeric[cid].append(row["_row_id"])
            self.numeric[cid] = pairs
        self.total = {c: exact_sum(v for _, v in pairs) for c, pairs in self.numeric.items()}
        self.numeric_columns = [c for c in self.names if self.is_measure(c)]
        self.precision = max(
            80, precision([v for pairs in self.numeric.values() for _, v in pairs]) + 50
        )
        self.diagnostics = []

    def role(self, cid):
        if cid in self.config.roles:
            return self.config.roles[cid]
        cache = self.__dict__.setdefault("_role_cache", {})
        if cid not in cache:
            cache[cid] = self._derive_role(cid)
        return cache[cid]

    def _derive_role(self, cid):
        words = set(_label(self.names[cid]).split("_"))
        if _label(self.names[cid]) in {"customer", "account", "user"}:
            return "identifier"
        for role, tokens in (
            ("phone", {"phone", "mobile", "telephone"}),
            ("email", {"email"}),
            ("identifier", {"id", "identifier", "zip", "postcode"}),
            ("date", {"date", "timestamp", "datetime", "dob"}),
            ("percent", {"pct", "percent", "percentage", "discount"}),
            ("quantity", {"qty", "quantity", "units"}),
            ("price", {"price", "cost"}),
            ("money", {"amount", "value", "total", "revenue", "balance"}),
        ):
            if words & tokens:
                return role
        return "unconfirmed"

    def is_measure(self, cid):
        if self.role(cid) in {"identifier", "phone", "date", "ignore", "email", "category"}:
            return False
        present = sum(r[cid] not in (None, "") for r in self.table.rows)
        return bool(present and len(self.numeric[cid]) / present >= 0.8)

    def values(self, cid):
        return [(r["_row_id"], r[cid]) for r in self.table.rows if r[cid] not in (None, "")]

    def effect(self, ids, *, remove=False, scale=None, column=None, unknown=False):
        ids = set(ids)
        deltas = {}
        for cid in self.numeric_columns:
            amount = exact_sum(v for rid, v in self.numeric[cid] if rid in ids)
            delta = (
                -amount
                if remove
                else (
                    multiply(amount, number(scale)) - amount
                    if scale is not None and cid == column
                    else Decimal(0)
                )
            )
            deltas[cid] = None if unknown else render(delta)
        return {
            "row_count_delta": None if unknown else -len(ids) if remove else 0,
            "column_total_deltas": deltas,
            "basis": "Exact arithmetic on current strict numeric cells; no business filters or currency conversion.",
            "estimate_status": "requires_source_values"
            if unknown
            else "conditional_counterfactual",
        }

    def option(
        self,
        oid,
        label,
        ids,
        *,
        steps=None,
        unknown=False,
        remove=False,
        scale=None,
        column=None,
        requires=None,
    ):
        effect = self.effect(ids, unknown=unknown, remove=remove, scale=scale, column=column)
        if not unknown:
            for step in steps or []:
                if step["op"] != "replace_values":
                    continue
                cid = step["column"]
                selected = set(step.get("row_ids", self.by_id))
                before = []
                after = []
                for rid in selected:
                    raw = self.by_id[rid][cid]
                    new = step["args"]["mapping"].get(raw, raw)
                    try:
                        before.append(number(raw))
                    except EngineError:
                        pass
                    try:
                        after.append(number(new))
                    except EngineError:
                        pass
                effect["column_total_deltas"][cid] = render(exact_sum(after) - exact_sum(before))
        return {
            "id": oid,
            "label": label,
            "effect": effect,
            "candidate_steps": steps or [],
            "requires": requires or [],
        }

    def abs_total(self, cid):
        cache = self.__dict__.setdefault("_abs_total_cache", {})
        if cid not in cache:
            cache[cid] = exact_sum(abs(v) for _, v in self.numeric[cid])
        return cache[cid]

    def finding(self, check, pattern, columns, ids, evidence, question, options, severity="medium"):
        ids = sorted(set(ids))
        id_set = set(ids)
        pending = self.option("ask_senior", "Ask my senior; keep this open", ids)
        options = [*options, pending]
        if not 2 <= len(options) <= 4:
            raise EngineError("Findings must have 2–4 options.")
        signature = {"check": check, "pattern": pattern, "columns": columns}
        impact = Decimal(0)
        for option in options:
            for cid, delta in option["effect"]["column_total_deltas"].items():
                if delta is None:
                    continue
                denom = max(
                    abs(self.total[cid]),
                    self.abs_total(cid) * Decimal("0.01"),
                    Decimal("0.000001"),
                )
                impact = max(impact, divide(abs(Decimal(delta)), denom))
        # Unknown corrections are ranked by exposed mass, not an invented correction.
        for cid in columns:
            if cid in self.numeric_columns:
                exposed = exact_sum(abs(v) for rid, v in self.numeric[cid] if rid in id_set)
                denom = max(self.abs_total(cid), Decimal("0.000001"))
                impact = max(impact, divide(exposed, denom))
        return {
            "id": digest([signature, ids, evidence])[:24],
            "check": check,
            "pattern": pattern,
            "severity": severity,
            "affected_columns": columns,
            "row_ids": ids,
            "evidence": evidence,
            "question": question,
            "answer_options": options,
            "suggested_default": "ask_senior",
            "estimated_impact": render(impact),
            "classification": "fact",
            "interpretation": "Observed pattern; possible explanations are hypotheses, not proven errors.",
            "state": "open",
        }

    def step(self, op, cid=None, ids=None, args=None):
        result = {"op": op, "args": args or {}}
        if cid is not None:
            result["column"] = cid
        if ids is not None:
            result["row_ids"] = sorted(set(ids))
        return result

    def note(self, check, columns, **details):
        self.diagnostics.append(
            {
                "check": check,
                "status": "completed" if columns else "not_applicable",
                "columns_evaluated": columns,
                **details,
            }
        )


def exact_check(function):
    @wraps(function)
    def wrapped(ctx, *args, **kwargs):
        with localcontext() as numeric_context:
            numeric_context.prec = ctx.precision
            return function(ctx, *args, **kwargs)

    return wrapped


@exact_check
def check_outliers(ctx):
    findings = []
    for cid in ctx.numeric_columns:
        pairs = ctx.numeric[cid]
        values = [v for _, v in pairs]
        if len(values) < 5:
            continue
        center = median(values)
        mad = median([abs(v - center) for v in values])
        q1, q3 = quantile(values, 1), quantile(values, 3)
        iqr = q3 - q1
        high, low, negative = [], [], []
        for rid, value in pairs:
            robust = (
                abs(value - center) > multiply(mad, Decimal("5.1891"))
                if mad
                else abs(value - center) > 0
            )
            upper = value > q3 + 3 * iqr if iqr else value > center
            lower = value < q1 - 3 * iqr if iqr else value < center
            ratio = divide(abs(value), abs(center)) if center else None
            if (
                value > center
                and robust
                and (upper or not mad or abs(value - center) > multiply(mad, Decimal("5.1891")))
                and (ratio is None or ratio > number(ctx.config.outlier_multiple))
            ):
                high.append((rid, value, ratio))
            if (
                value > 0
                and center > 0
                and robust
                and (lower or not mad)
                and divide(center, value) >= 10
            ):
                low.append((rid, value, divide(center, value)))
            if (
                value < 0
                and value < center
                and robust
                and (lower or abs(value - center) > multiply(mad, Decimal("5.1891")))
                and (not center or abs(value) > abs(center) * number(ctx.config.outlier_multiple))
            ):
                negative.append((rid, value, divide(abs(value), abs(center)) if center else None))
        extreme = [item for item in high if item[2] is None or item[2] >= 20]
        moderate = [item for item in high if item not in extreme]
        for side, group in (
            ("extreme_high", extreme),
            ("moderate_high", moderate),
            ("low", low),
            ("negative", negative),
        ):
            if not group:
                continue
            ids = [r for r, _, _ in group]
            kind = (
                "extreme_single_value"
                if side == "extreme_high" and len(group) == 1
                else "extreme_high_group"
                if side == "extreme_high"
                else "many_moderately_high_values"
                if side == "moderate_high"
                else "unusually_negative_values"
                if side == "negative"
                else "unusually_small_values"
            )
            evidence = {
                "kind": kind,
                "direction": side,
                "median": render(center),
                "mad": render(mad),
                "q1": render(q1),
                "q3": render(q3),
                "sample_size": len(values),
                "affected_count": len(ids),
                "values": [
                    {
                        "row_id": r,
                        "value": render(v),
                        "multiple_of_median": render(divide(v, center)) if center else None,
                        "distance_multiple": render(m) if m else None,
                    }
                    for r, v, m in group
                ],
            }
            opts = [
                ctx.option("keep", "These are genuine values; retain them", ids),
                ctx.option(
                    "correct_source",
                    "Correct only using source-confirmed values",
                    ids,
                    unknown=True,
                    requires=["steps"],
                ),
            ]
            findings.append(
                ctx.finding(
                    "outliers",
                    {"kind": kind, "direction": side},
                    [cid],
                    ids,
                    evidence,
                    f"{len(ids)} value(s) in {ctx.names[cid]!r} are far from its median {render(center)}. "
                    "Are these genuine large/small events or values needing source verification? The robust range is unusual, not proof of an error.",
                    opts,
                    "high",
                )
            )
    ctx.note(
        "outliers",
        ctx.numeric_columns,
        minimum_sample=5,
        insufficient_sample_columns=[
            {"column": c, "count": len(ctx.numeric[c])}
            for c in ctx.numeric_columns
            if len(ctx.numeric[c]) < 5
        ],
        method="median/MAD and outer IQR fences; zero-MAD multiple fallback",
    )
    return findings


@exact_check
def check_unit_scale(ctx):
    findings = []
    for cid in ctx.numeric_columns:
        pairs = sorted([(rid, v) for rid, v in ctx.numeric[cid] if v > 0], key=lambda p: p[1])
        if len(pairs) < 6:
            continue
        logs = [_log10(v) for _, v in pairs]
        log_center = float(median([Decimal(str(y)) for y in logs]))
        baseline = sum(abs(x - log_center) for x in logs)
        candidates = []
        n = len(pairs)
        cuts = (
            set(range(3, n - 1))
            if n <= 64
            else {max(3, min(n - 2, round(n * i / 64))) for i in range(1, 64)}
        )
        cuts.update(
            i
            for _, i in sorted(((logs[i] - logs[i - 1], i) for i in range(3, n - 1)), reverse=True)[
                :32
            ]
        )
        for cut in sorted(cuts):
            left, right = pairs[:cut], pairs[cut:]
            if left[-1][1] == right[0][1]:
                continue
            a, b = median([v for _, v in left]), median([v for _, v in right])
            ratio = divide(b, a)
            exponent = round(float(ratio.log10()))
            if exponent not in (1, 2, 3) or abs(float(ratio.log10()) - exponent) > 0.13:
                continue
            gap = logs[cut] - logs[cut - 1]
            matched = 0
            for high_log in logs[cut:]:
                target = high_log - exponent
                index = bisect_left(logs, target, 0, cut)
                if any(abs(logs[j] - target) < 0.025 for j in (index - 1, index) if 0 <= j < cut):
                    matched += 1
            if gap < 0.3 and matched / len(right) < 0.6:
                continue
            la, lb = (
                math.log10(float(a))
                if a.adjusted() < 300 and a.adjusted() > -300
                else float(a.log10()),
                float(b.log10()),
            )
            loss = sum(abs(x - la) for x in logs[:cut]) + sum(abs(x - lb) for x in logs[cut:])
            improvement = (baseline - loss) / baseline if baseline else 0
            if improvement < 0.25:
                continue
            candidates.append((improvement, gap, cut, a, b, exponent, matched))
        if not candidates:
            continue
        _, gap, cut, a, b, exponent, matched = max(candidates)
        ids = [rid for rid, _ in pairs[cut:]]
        factor = render(Decimal(10) ** (-exponent))
        evidence = {
            "lower_cluster": {
                "median": render(a),
                "row_count": cut,
                "row_ids": [r for r, _ in pairs[:cut]],
            },
            "higher_cluster": {"median": render(b), "row_count": len(ids), "row_ids": ids},
            "median_ratio": render(divide(b, a)),
            "candidate_scale": render(Decimal(10) ** exponent),
            "boundary_log10_gap": str(gap),
            "paired_value_support": matched,
        }
        opts = [
            ctx.option(
                "separate_populations",
                "Same unit, genuine different-sized events; retain values",
                ids,
            ),
            ctx.option(
                "scale_down",
                "Reviewer confirms the higher cluster uses the smaller denomination",
                ids,
                scale=factor,
                column=cid,
                steps=[ctx.step("scale", cid, ids, {"factor": factor})],
            ),
        ]
        findings.append(
            ctx.finding(
                "unit_scale",
                {"factor": factor},
                [cid],
                ids,
                evidence,
                f"{ctx.names[cid]!r} has two possible groups with medians {render(a)} and {render(b)} "
                f"(about {render(Decimal(10) ** exponent)}× apart). Are their units the same, or does the higher group use a smaller denomination? "
                "Two price bands can also be legitimate; no unit has been assumed.",
                opts,
                "high",
            )
        )
    ctx.note(
        "unit_scale",
        ctx.numeric_columns,
        minimum_sample=6,
        positive_sample_sizes={
            c: sum(v > 0 for _, v in ctx.numeric[c]) for c in ctx.numeric_columns
        },
        method="robust splits of positive log10 values; 10/100/1000 ratio hypotheses",
    )
    return findings


def parse_dates(value, formats=None):
    if value is None:
        return []
    if formats:
        results = []
        for fmt in formats:
            try:
                results.append(datetime.strptime(value, fmt).replace(tzinfo=timezone.utc))
            except ValueError:
                pass
        return sorted(set(results))
    if not re.search(r"[-/T:]", value):
        return []
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return [d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)]
    except ValueError:
        return parse_dates(value, ["%d/%m/%Y", "%m/%d/%Y"])


@exact_check
def check_range_plausibility(ctx):
    findings = []
    evaluated = []
    ref = date.fromisoformat(ctx.config.reference_date)
    for cid in ctx.names:
        role = ctx.role(cid)
        rules = []
        if role in {"quantity", "price", "percent", "ratio"}:
            evaluated.append(cid)
            if role in {"quantity", "price"}:
                rules.append(("negative", lambda v: v < 0, "negative values"))
            if role == "price":
                rules.append(("zero_price", lambda v: v == 0, "zero prices"))
            if role in {"percent", "ratio"}:
                bound = Decimal(1) if role == "ratio" else Decimal(100)
                rules.append(
                    ("percentage_range", lambda v: v < 0 or v > bound, f"values outside 0–{bound}")
                )
        for pattern, predicate, description in rules:
            ids = [r for r, v in ctx.numeric[cid] if predicate(v)]
            if ids:
                opts = [
                    ctx.option(
                        "valid_exception", "These are legitimate exceptions; retain them", ids
                    ),
                    ctx.option(
                        "correct_source",
                        "Use source-confirmed corrections",
                        ids,
                        unknown=True,
                        requires=["steps"],
                    ),
                ]
                findings.append(
                    ctx.finding(
                        "range_plausibility",
                        {"kind": pattern, "role": role},
                        [cid],
                        ids,
                        {
                            "role": role,
                            "role_source": "reviewer"
                            if cid in ctx.config.roles
                            else "unconfirmed source-label hint",
                            "values": [
                                {"row_id": r, "value": render(v)}
                                for r, v in ctx.numeric[cid]
                                if r in ids
                            ],
                        },
                        f"{len(ids)} row(s) in {ctx.names[cid]!r} have {description}. Its role is {role!r} "
                        "(confirm this interpretation). Are these valid returns, free items or another convention, or should they be checked against the source?",
                        opts,
                    )
                )
        date_pairs = []
        invalid = []
        for rid, value in ctx.values(cid):
            parsed = parse_dates(value, ctx.config.date_formats.get(cid))
            if parsed:
                date_pairs.append((rid, parsed))
            elif re.fullmatch(r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})", value):
                invalid.append(rid)
        if invalid:
            evaluated.append(cid)
            findings.append(
                ctx.finding(
                    "range_plausibility",
                    {"kind": "invalid_date"},
                    [cid],
                    invalid,
                    {"values": [{"row_id": r, "value": ctx.by_id[r][cid]} for r in invalid]},
                    f"{len(invalid)} date-looking value(s) in {ctx.names[cid]!r} cannot be parsed under the supported or reviewer-supplied formats. Is this a different convention or a source error? Nothing has been repaired.",
                    [
                        ctx.option(
                            "different_convention",
                            "Retain the source; document a different convention",
                            invalid,
                        ),
                        ctx.option(
                            "correct_source",
                            "Provide source-confirmed corrections",
                            invalid,
                            unknown=True,
                            requires=["steps"],
                        ),
                    ],
                )
            )
        if not date_pairs:
            continue
        evaluated.append(cid)
        for direction in ("future", "past"):
            threshold = ctx.config.future_days if direction == "future" else ctx.config.past_days
            rows = []
            for rid, possible in date_pairs:
                deltas = [(v.date() - ref).days for v in possible]
                # Every supported interpretation must violate the threshold; otherwise ask format first.
                bad = (
                    all(d > threshold for d in deltas)
                    if direction == "future"
                    else all(d < -threshold for d in deltas)
                )
                if bad:
                    rows.append((rid, deltas))
            if rows:
                ids = [r for r, _ in rows]
                opts = [
                    ctx.option(
                        "valid_planned_or_historical",
                        "These planned/historical dates are genuine",
                        ids,
                    ),
                    ctx.option(
                        "correct_source",
                        "Correct only after checking the source",
                        ids,
                        unknown=True,
                        requires=["steps"],
                    ),
                ]
                findings.append(
                    ctx.finding(
                        "range_plausibility",
                        {"kind": direction, "threshold_days": threshold},
                        [cid],
                        ids,
                        {
                            "reference_date": ref.isoformat(),
                            "threshold_days": threshold,
                            "rows": [{"row_id": r, "possible_day_offsets": d} for r, d in rows],
                        },
                        f"{len(ids)} date(s) in {ctx.names[cid]!r} are more than {threshold} days in the {direction}, "
                        f"relative to {ref.isoformat()}. Are these intended booking, historical or forecast dates, or should the source be checked?",
                        opts,
                    )
                )
    ctx.note(
        "range_plausibility",
        sorted(set(evaluated)),
        reference_date=ref.isoformat(),
        interpretation="Name-derived roles are hypotheses; dates have no assumed business meaning.",
    )
    return findings


def locale_number(value, decimal_mark):
    """A candidate interpretation only. Never called to modify stored cells."""
    value = CURRENCIES.sub("", value).strip().replace("\u00a0", " ")
    thousands = "," if decimal_mark == "." else "."
    if " " in value:
        if not re.fullmatch(r"[+-]?\d{1,3}(?: \d{3})+(?:[.,]\d+)?", value):
            raise EngineError("Invalid grouping")
        value = value.replace(" ", "")
    integer, *fraction = value.split(decimal_mark)
    if len(fraction) > 1:
        raise EngineError("Multiple decimal marks")
    if thousands in integer and not re.fullmatch(
        r"[+-]?\d{1,3}(?:" + re.escape(thousands) + r"\d{3})+", integer
    ):
        raise EngineError("Invalid thousands grouping")
    if fraction and thousands in fraction[0]:
        raise EngineError("Invalid decimal grouping")
    return number(integer.replace(thousands, "") + ("." + fraction[0] if fraction else ""))


@exact_check
def check_mixed_formats(ctx):
    findings = []
    for cid in ctx.names:
        values = ctx.values(cid)
        date_groups = defaultdict(list)
        ambiguous = []
        for rid, v in values:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ].*)?", v) and parse_dates(v):
                date_groups["ISO"].append(rid)
            elif re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", v):
                possible = parse_dates(v)
                date_groups["slash"].append(rid)
                if len(possible) > 1:
                    ambiguous.append(rid)
        if len(date_groups) > 1 or ambiguous:
            ids = sorted({r for group in date_groups.values() for r in group})
            opts = []
            for oid, fmt, label in (
                ("day_first", "%d/%m/%Y", "Slash dates are day/month/year"),
                ("month_first", "%m/%d/%Y", "Slash dates are month/day/year"),
            ):
                opts.append(
                    ctx.option(
                        oid,
                        label,
                        ids,
                        steps=[
                            ctx.step(
                                "parse_date", cid, date_groups.get("slash", []), {"formats": [fmt]}
                            )
                        ],
                    )
                )
            findings.append(
                ctx.finding(
                    "mixed_formats",
                    {"kind": "dates"},
                    [cid],
                    ids,
                    {"format_groups": dict(date_groups), "ambiguous_row_ids": ambiguous},
                    f"{ctx.names[cid]!r} contains mixed or ambiguous date formats. Which convention does the source use? "
                    "A date such as 03/04 can change month depending on the answer; invalid selections will fail the cleaning preview.",
                    opts,
                )
            )
        marks = defaultdict(list)
        for rid, v in values:
            for mark in CURRENCIES.findall(v):
                marks[mark.upper()].append(rid)
            if _label(ctx.names[cid]).endswith("currency") and re.fullmatch(r"[A-Za-z]{3}", v):
                marks[v.upper()].append(rid)
        if len(marks) > 1:
            ids = sorted({r for group in marks.values() for r in group})
            findings.append(
                ctx.finding(
                    "mixed_formats",
                    {"kind": "currencies", "markers": sorted(marks)},
                    [cid],
                    ids,
                    {
                        "markers": {
                            m: {"count": len(set(rs)), "row_ids": sorted(set(rs))}
                            for m, rs in marks.items()
                        }
                    },
                    f"{ctx.names[cid]!r} contains multiple currency markers. Should amounts remain separated, or is a reviewer-supplied currency/rate/date mapping available? "
                    "Adding currencies together may be misleading; the symbols do not establish an exchange rate.",
                    [
                        ctx.option(
                            "keep_separate", "Keep original currencies; do not combine totals", ids
                        ),
                        ctx.option(
                            "provide_conversion",
                            "Supply an explicit source-confirmed conversion mapping",
                            ids,
                            unknown=True,
                            requires=["steps"],
                        ),
                    ],
                    "high",
                )
            )
        if ctx.role(cid) in {"identifier", "phone", "date", "ignore", "email", "category"}:
            continue
        mappings = {".": {}, ",": {}}
        styles = Counter()
        numeric_like = []
        for rid, v in values:
            numeric_part = CURRENCIES.sub("", v)
            if not re.search(r"\d", numeric_part) or not re.fullmatch(
                r"[\s+\-\d.,₹$€£]+", numeric_part
            ):
                continue
            if any(ch in v for ch in ", ") or v != v.strip() or CURRENCIES.search(v):
                numeric_like.append(rid)
            if "," in v or " " in v.strip():
                styles["comma_or_space"] += 1
            elif "." in v:
                styles["dot"] += 1
            else:
                styles["integer"] += 1
            for decimal_mark in mappings:
                try:
                    candidate = render(locale_number(v, decimal_mark))
                    if candidate != v:
                        mappings[decimal_mark][v] = candidate
                except EngineError:
                    pass
        if numeric_like:
            ids = [r for r, _ in values if r in set(numeric_like)]
            opts = []
            for mark, oid in ((".", "dot_decimal"), (",", "comma_decimal")):
                mapping = mappings[mark]
                if mapping:
                    opts.append(
                        ctx.option(
                            oid,
                            f"Use {mark!r} as decimal mark; confirm the exact replacements",
                            ids,
                            steps=[ctx.step("replace_values", cid, ids, {"mapping": mapping})],
                        )
                    )
            if not opts:
                opts = [
                    ctx.option(
                        "supply_mapping",
                        "Provide an explicit number-format mapping",
                        ids,
                        unknown=True,
                        requires=["steps"],
                    )
                ]
            findings.append(
                ctx.finding(
                    "mixed_formats",
                    {"kind": "numeric_text"},
                    [cid],
                    ids,
                    {
                        "observed_styles": dict(styles),
                        "candidate_mappings": mappings,
                        "affected_count": len(ids),
                    },
                    f"{len(ids)} value(s) in {ctx.names[cid]!r} use numeric-looking text, grouping marks or currency symbols. "
                    "Which decimal/thousands convention is intended? For example, a comma may mean a decimal point or a thousands group; no conversion has been applied.",
                    opts,
                )
            )
        kinds = next(c["source_kinds"] for c in ctx.table.columns if c["id"] == cid)
        if not numeric_like and "text" in kinds and "number" in kinds and ctx.numeric[cid]:
            ids = [rid for rid, _ in ctx.values(cid)]
            findings.append(
                ctx.finding(
                    "mixed_formats",
                    {"kind": "source_numeric_text"},
                    [cid],
                    ids,
                    {
                        "source_kinds": kinds,
                        "strict_numeric_cells": len(ctx.numeric[cid]),
                        "physical_storage": "raw text",
                    },
                    f"{ctx.names[cid]!r} mixes numeric and string source types. Should these be treated as numeric measures or identifiers/text? The original types differ; no numeric meaning is assumed.",
                    [
                        ctx.option(
                            "numeric_interpretation",
                            "These represent numeric values; record this interpretation",
                            ids,
                        ),
                        ctx.option(
                            "text_interpretation",
                            "These represent identifiers or text; retain the raw values",
                            ids,
                        ),
                    ],
                )
            )
    ctx.note(
        "mixed_formats",
        list(ctx.names),
        date_interpretation="ambiguous dates remain unparsed",
        numeric_interpretation="strict raw strings; candidate locale mappings only",
    )
    return findings


def _near_config(ctx):
    keys = ctx.config.near_keys
    time_col = ctx.config.near_time_column
    if not time_col:
        time_col = next((c for c in ctx.names if ctx.role(c) == "date"), None)
    if not keys:
        keys = [
            c
            for c in ctx.names
            if re.search(
                r"(?:user|customer|account|booking|order|reference|ref).*id", _label(ctx.names[c])
            )
        ]
        # A differing event ID must not prevent identifying a same-actor retry.
        actor = [c for c in keys if re.search(r"user|customer|account", _label(ctx.names[c]))]
        keys = actor[:1] or keys[:1]
        amounts = [c for c in ctx.numeric_columns if ctx.role(c) in {"money", "price"}]
        keys = keys + amounts[:1]
    return keys, time_col


@exact_check
def check_duplicates(ctx):
    findings = []
    groups = defaultdict(list)
    for row in ctx.table.rows:
        groups[tuple(row[c] for c in ctx.names)].append(row["_row_id"])
    exact = [g for g in groups.values() if len(g) > 1]
    if exact:
        ids = [r for g in exact for r in g]
        removed = [r for g in exact for r in g[1:]]
        findings.append(
            ctx.finding(
                "duplicates",
                {"kind": "exact"},
                list(ctx.names),
                ids,
                {
                    "groups": exact,
                    "excess_rows": len(removed),
                    "candidate_removed_row_ids": removed,
                },
                f"{len(removed)} excess row(s) exactly repeat other records. Are these duplicate imports or legitimate repeated events? "
                "Matching values alone do not prove that a row should be removed.",
                [
                    ctx.option(
                        "legitimate_repeats", "Legitimate repeated records; keep all rows", ids
                    ),
                    ctx.option(
                        "remove_exact",
                        "Confirmed duplicate imports; keep the first occurrence",
                        removed,
                        remove=True,
                        steps=[ctx.step("drop_rows", ids=removed)],
                    ),
                ],
                "high",
            )
        )
    keys, time_col = _near_config(ctx)
    near = []
    unparsed = []
    if keys and time_col:
        buckets = defaultdict(list)
        for row in ctx.table.rows:
            if any(row[c] in (None, "") for c in keys):
                continue
            possible = parse_dates(row[time_col], ctx.config.date_formats.get(time_col))
            if len(possible) != 1:
                unparsed.append(row["_row_id"])
                continue
            buckets[tuple(row[c] for c in keys)].append((possible[0], row))
        for bucket in buckets.values():
            bucket.sort(key=lambda x: (x[0], x[1]["_row_id"]))
            component = []
            previous = None
            for timestamp, row in bucket:
                if (
                    previous is None
                    or (timestamp - previous).total_seconds() <= ctx.config.near_window_seconds
                ):
                    component.append(row)
                else:
                    if len(component) > 1:
                        near.append(component)
                    component = [row]
                if len(component) == 1:
                    previous = timestamp
            if len(component) > 1:
                near.append(component)
        near = [g for g in near if len({tuple(r[c] for c in ctx.names) for r in g}) > 1]
    if near:
        ids = [r["_row_id"] for g in near for r in g]
        findings.append(
            ctx.finding(
                "duplicates",
                {
                    "kind": "near",
                    "keys": keys,
                    "time_column": time_col,
                    "window": ctx.config.near_window_seconds,
                },
                keys + [time_col],
                ids,
                {
                    "groups": [[r["_row_id"] for r in g] for g in near],
                    "key_columns": keys,
                    "time_column": time_col,
                    "window_seconds": ctx.config.near_window_seconds,
                    "key_source": "reviewer"
                    if ctx.config.near_keys
                    else "unconfirmed label-based candidate",
                },
                f"{len(near)} group(s) share candidate keys within {ctx.config.near_window_seconds} seconds but have differing records. "
                "Are these retries, status transitions or separate real events? Confirm the key and time-window interpretation; neither status is treated as revenue or deleted.",
                [
                    ctx.option("distinct_events", "Separate legitimate events; retain all", ids),
                    ctx.option(
                        "retry_or_transition",
                        "Retry/status transition; supply the source-confirmed treatment",
                        ids,
                        unknown=True,
                        requires=["steps"],
                    ),
                ],
                "medium",
            )
        )
    ctx.note(
        "duplicates",
        list(ctx.names),
        near_key_columns=keys,
        near_time_column=time_col,
        near_status="evaluated"
        if keys and time_col
        else "not_applicable: provide keys and a timestamp column",
        unparsed_time_row_ids=unparsed,
        window_interpretation="Each non-overlapping group is bounded by its first timestamp, not chained adjacent gaps.",
    )
    return findings


def _norm_category(value):
    return " ".join(value.casefold().split())


def _category_related(a, b, similarity):
    x, y = _norm_category(a), _norm_category(b)
    if x == y:
        return "case_whitespace"
    if re.findall(r"\d+", x) != re.findall(r"\d+", y):
        return None
    long, short = (x, y) if len(x) >= len(y) else (y, x)
    initials = "".join(w[0] for w in long.split())
    original_short = a.strip() if len(x) <= len(y) else b.strip()
    if short == initials and (len(short) >= 3 or len(short) >= 2 and original_short.isupper()):
        return "abbreviation"
    if min(len(x), len(y)) < 3:
        return None
    if long.startswith(short) and len(short) >= 3 and len(long) - len(short) >= 2:
        return "abbreviation"
    if SequenceMatcher(None, x, y).ratio() >= similarity:
        return "spelling"
    return None


@exact_check
def check_category_variants(ctx):
    findings = []
    truncated = []
    evaluated = []
    for cid in ctx.names:
        if (
            ctx.role(cid) in {"identifier", "phone", "email", "date", "ignore"}
            or cid in ctx.numeric_columns
            or "structured" in next(c["source_kinds"] for c in ctx.table.columns if c["id"] == cid)
        ):
            continue
        counts = Counter(v for _, v in ctx.values(cid))
        if not counts:
            continue
        evaluated.append(cid)
        observed = list(counts)
        if sum(bool(parse_dates(v)) for v in observed) / len(observed) >= 0.8:
            continue
        if sum(bool(re.fullmatch(r"[\s+\-\d.,₹$€£]+", v)) for v in observed) / len(observed) >= 0.8:
            continue
        if len(counts) > ctx.config.max_category_values:
            truncated.append(
                {
                    "column": cid,
                    "distinct_values": len(counts),
                    "limit": ctx.config.max_category_values,
                }
            )
            continue
        values = list(counts)
        parent = {v: v for v in values}
        relations = []

        def root(v):
            while parent[v] != v:
                v = parent[v]
            return v

        for i, a in enumerate(values):
            for b in values[i + 1 :]:
                why = _category_related(a, b, ctx.config.category_similarity)
                if why:
                    parent[root(b)] = root(a)
                    relations.append({"a": a, "b": b, "reason": why})
        grouped = defaultdict(list)
        for v in values:
            grouped[root(v)].append(v)
        groups = [g for g in grouped.values() if len(g) > 1]
        if not groups:
            continue
        selected = {v for group in groups for v in group}
        ids = [r for r, v in ctx.values(cid) if v in selected]
        mapping = {}
        for group in groups:
            canonical = sorted(group, key=lambda v: (-counts[v], len(v.strip()), v))[0].strip()
            mapping.update({v: canonical for v in group if v != canonical})
        findings.append(
            ctx.finding(
                "category_variants",
                {"kind": "similar_labels"},
                [cid],
                ids,
                {
                    "groups": [[{"value": v, "count": counts[v]} for v in g] for g in groups],
                    "pair_evidence": relations,
                    "candidate_mapping": mapping,
                },
                f"{ctx.names[cid]!r} has case, whitespace, spelling or abbreviation variants that may name the same category. "
                "Do these groups represent the same thing? Similar spellings can also name different products or places; approve the exact mapping only if confirmed.",
                [
                    ctx.option(
                        "distinct_categories", "These labels mean different things; keep them", ids
                    ),
                    ctx.option(
                        "confirm_grouping",
                        "Confirm the displayed grouping and mapping",
                        ids,
                        steps=[ctx.step("replace_values", cid, ids, {"mapping": mapping})],
                    ),
                ],
                "low",
            )
        )
    ctx.note(
        "category_variants",
        evaluated,
        unevaluated_high_cardinality=truncated,
        limitation="Pairwise spelling comparisons bounded by max_category_values; semantic aliases need reviewer mapping.",
    )
    return findings


@exact_check
def check_internal_patterns(ctx):
    findings = []
    evaluated = []
    for cid in ctx.names:
        selected = defaultdict(list)
        for rid, v in ctx.values(cid):
            text = v.strip()
            digits = re.sub(r"\D", "", text)
            if ctx.role(cid) == "phone" and 7 <= len(digits) <= 15 and len(set(digits[-7:])) == 1:
                selected["repeated_digit_phone"].append(rid)
            if re.match(r"^(?:test|dummy)", text, re.I):
                selected["test_dummy_prefix"].append(rid)
            if re.search(r"@(?:[^@.]+\.)*(?:example\.(?:com|net|org)|invalid|test)$", text, re.I):
                selected["example_email_domain"].append(rid)
        if ctx.role(cid) == "identifier":
            counts = Counter(v for _, v in ctx.values(cid))
            n = sum(counts.values())
            if len(counts) >= 3:
                center = median([Decimal(v) for v in counts.values()])
                dominant = [
                    v
                    for v, count in counts.items()
                    if count >= 5 and count > center * 5 and count / n >= 0.2
                ]
                if dominant:
                    selected["concentrated_identifier"] = [
                        r for r, v in ctx.values(cid) if v in dominant
                    ]
        evaluated.append(cid)
        if selected:
            ids = sorted({r for rows in selected.values() for r in rows})
            findings.append(
                ctx.finding(
                    "internal_patterns",
                    {"kinds": sorted(selected)},
                    [cid],
                    ids,
                    {
                        "pattern_rows": dict(selected),
                        "affected_count": len(ids),
                        "observed_values": [{"row_id": r, "value": ctx.by_id[r][cid]} for r in ids],
                    },
                    f"{len(ids)} row(s) in {ctx.names[cid]!r} resemble internal/demo data or a concentrated identifier. "
                    "Are these genuine customer records or test/internal records? The pattern is only a clue; nothing will be excluded without confirmation.",
                    [
                        ctx.option("genuine_records", "These are genuine records; keep them", ids),
                        ctx.option(
                            "exclude_confirmed",
                            "Confirmed internal/test records; propose exclusion",
                            ids,
                            remove=True,
                            steps=[ctx.step("drop_rows", ids=ids)],
                        ),
                    ],
                    "high",
                )
            )
    ctx.note(
        "internal_patterns",
        evaluated,
        interpretation="Reserved example domains and generic patterns are hypotheses, never exclusion rules.",
    )
    return findings


@exact_check
def check_missing_values(ctx):
    findings = []
    for cid in ctx.names:
        ids = [r["_row_id"] for r in ctx.table.rows if r[cid] is None or not r[cid].strip()]
        if not ids:
            continue
        counts = Counter(v for _, v in ctx.values(cid) if v.strip())
        common, count = counts.most_common(1)[0] if counts else (None, 0)
        share = count / sum(counts.values()) if counts else 0
        tokens = list(dict.fromkeys(ctx.by_id[r][cid] for r in ids))
        findings.append(
            ctx.finding(
                "missing_values",
                {"kind": "null_or_blank"},
                [cid],
                ids,
                {
                    "missing_count": len(ids),
                    "observed_mode": common,
                    "mode_count": count,
                    "nonblank_count": sum(counts.values()),
                    "mode_share": str(share),
                    "clear_observed_default": share >= 0.8,
                    "mode_is_not_an_imputed_default": True,
                },
                f"{len(ids)} row(s) have a null or blank {ctx.names[cid]!r}. Do these mean zero, unknown, or not applicable? "
                f"The most common nonblank value is {common!r}; frequency does not prove the meaning of a blank.",
                [
                    ctx.option(
                        "zero",
                        "Zero — propose an explicit fill",
                        ids,
                        steps=[
                            ctx.step("fill_missing", cid, ids, {"tokens": tokens, "value": "0"})
                        ],
                    ),
                    ctx.option("unknown", "Unknown — retain as missing", ids),
                    ctx.option(
                        "not_applicable",
                        "Not applicable — retain missing with this interpretation",
                        ids,
                    ),
                ],
            )
        )
    ctx.note(
        "missing_values",
        list(ctx.names),
        interpretation="Null, empty and whitespace-only are observed; no mode imputation.",
    )
    return findings


def _candidate_total(ctx, cid, scope, steps):
    from .cleaning import preview_steps

    try:
        explicit = [{**s, "reason": "Counterfactual only; not approved or applied"} for s in steps]
        table, _ = preview_steps(ctx.table, explicit)
        values = []
        for row in table.rows:
            if row["_row_id"] not in scope:
                continue
            try:
                values.append(number(row[cid]))
            except EngineError:
                pass
        return exact_sum(values)
    except EngineError:
        return None


@exact_check
def check_reconciliation(ctx, other_findings=()):
    findings = []
    comparisons = []
    for supplied in ctx.config.known_figures:
        cid = supplied["column"]
        scope = set(supplied.get("row_ids", ctx.by_id))
        current = exact_sum(v for r, v in ctx.numeric[cid] if r in scope)
        expected = number(supplied["expected"])
        gap = current - expected
        comparisons.append(
            {
                "column": cid,
                "current_total": render(current),
                "reviewer_figure": render(expected),
                "gap": render(gap),
            }
        )
        if gap == 0:
            continue
        candidates = []
        seen = set()
        for finding in other_findings:
            if finding["check"] not in {"internal_patterns", "unit_scale", "duplicates"}:
                continue
            if finding["check"] == "duplicates" and finding["pattern"]["kind"] != "exact":
                continue
            for option in finding["answer_options"]:
                steps = option["candidate_steps"]
                if not steps or digest(steps) in seen:
                    continue
                seen.add(digest(steps))
                total = _candidate_total(ctx, cid, scope, steps)
                if total is None:
                    continue
                remaining = total - expected
                explained = abs(gap) - abs(remaining)
                candidates.append(
                    {
                        "finding_id": finding["id"],
                        "option_id": option["id"],
                        "check": finding["check"],
                        "candidate_total": render(total),
                        "remaining_gap": render(remaining),
                        "absolute_gap_reduction": render(explained),
                        "percent_of_gap_explained": render(
                            multiply(divide(explained, abs(gap)), Decimal(100))
                        ),
                        "candidate_steps": steps,
                        "status": "hypothesis_only_not_proven",
                    }
                )
        candidates.sort(key=lambda c: (-number(c["absolute_gap_reduction"]), c["finding_id"]))
        ids = sorted(scope)
        opts = [
            ctx.option(
                "revise_definition",
                "Check the supplied figure, scope or metric definition first",
                ids,
            ),
            ctx.option(
                "choose_candidate",
                "Review selected candidate steps in an approval preview",
                ids,
                unknown=True,
                requires=["candidate_index"],
            ),
        ]
        findings.append(
            ctx.finding(
                "reconciliation",
                {"kind": "supplied_figure", "interpretation": supplied["interpretation"]},
                [cid],
                ids,
                {
                    "current_total": render(current),
                    "reviewer_figure": render(expected),
                    "gap": render(gap),
                    "scope_row_count": len(scope),
                    "numeric_cells": sum(r in scope for r, _ in ctx.numeric[cid]),
                    "interpretation": supplied["interpretation"],
                    "candidates": candidates,
                    "causation": "None proven; ranked arithmetic counterfactuals only.",
                },
                f"Under your interpretation ({supplied['interpretation']}), the current raw numeric total is {render(current)} "
                f"but you supplied {render(expected)}. Which scope/definition or source-confirmed candidate should be reviewed? "
                "Closing the gap arithmetically does not prove a cause or justify a correction.",
                opts,
                "high",
            )
        )
    ctx.note(
        "reconciliation",
        [f["column"] for f in ctx.config.known_figures],
        comparisons=comparisons,
        reason=None
        if ctx.config.known_figures
        else "No reviewer-supplied figure; no business number invented.",
    )
    return findings


@exact_check
def check_arithmetic_consistency(ctx):
    """Candidate formula only: labels nominate roles; majority agreement supplies evidence."""
    from itertools import product

    tokens = {
        "quantity": {"quantity", "qty", "units"},
        "price": {"price", "unitprice", "unit_price", "rate"},
        "discount": {"discount", "discount_pct", "discount_rate", "rebate"},
        "total": {"total", "amount", "value", "revenue", "subtotal"},
    }
    candidates = {
        role: [
            c
            for c, name in ctx.names.items()
            if set(_label(name).split("_")) & words or _label(name) in words
        ][:3]
        for role, words in tokens.items()
    }
    evidence = []
    if all(candidates.values()):
        for columns in product(*candidates.values()):
            if len(set(columns)) != 4:
                continue
            for divisor in (Decimal(1), Decimal(100)):
                valid, matches, mismatches, excluded = 0, 0, [], []
                for row in ctx.table.rows:
                    try:
                        qty, price, discount, total = [number(row[c]) for c in columns]
                    except EngineError:
                        excluded.append(row["_row_id"])
                        continue
                    if not 0 <= discount / divisor <= 1:
                        excluded.append(row["_row_id"])
                        continue
                    expected = qty * price * (1 - discount / divisor)
                    valid += 1
                    if total == expected:
                        matches += 1
                    else:
                        mismatches.append(
                            {
                                "row_id": row["_row_id"],
                                "quantity": render(qty),
                                "unit_price": render(price),
                                "discount": render(discount),
                                "actual_total": render(total),
                                "formula_total": render(expected),
                                "difference": render(total - expected),
                            }
                        )
                if valid >= 3 and matches * 5 >= valid * 4:
                    evidence.append(
                        {
                            "columns": dict(zip(candidates, columns)),
                            "discount_divisor": render(divisor),
                            "tested_rows": valid,
                            "matching_rows": matches,
                            "mismatches": mismatches,
                            "excluded_row_ids": excluded,
                        }
                    )
    ctx.note(
        "arithmetic_consistency",
        sorted({c for e in evidence for c in e["columns"].values()}),
        candidate_count=len(evidence),
        candidate_limit_per_role=3,
        reason="Requires four label candidates and at least 80% exact agreement over three rows.",
    )
    if not evidence:
        return []
    # All plausible mappings are shown; no inferred mapping becomes a business definition.
    ids = sorted({r["row_id"] for e in evidence for r in e["mismatches"]})
    if not ids:
        return []
    columns = sorted({c for e in evidence for c in e["columns"].values()})
    return [
        ctx.finding(
            "arithmetic_consistency",
            {"formula": "qty*price*(1-discount)"},
            columns,
            ids,
            {"candidates": evidence, "tolerance": "0", "formula_confirmed": False},
            "These rows disagree with a quantity × price × (1 − discount) formula that holds on "
            "most comparable rows. Is that the intended formula, or do taxes, fees, rounding or "
            "another definition explain the difference? Confirm the formula and source values before changing data.",
            [
                ctx.option("keep", "Keep values; this formula is not the business definition", ids),
                ctx.option(
                    "source_correction",
                    "Review source values before proposing a correction",
                    ids,
                    unknown=True,
                    requires=["steps"],
                ),
            ],
            "high",
        )
    ]


DETECTORS = (
    check_outliers,
    check_unit_scale,
    check_range_plausibility,
    check_mixed_formats,
    check_duplicates,
    check_category_variants,
    check_internal_patterns,
    check_missing_values,
    check_arithmetic_consistency,
)


def run_checks(table, config=None):
    ctx = Context(table, config)
    findings = []
    for function in DETECTORS:
        findings.extend(function(ctx))
    findings.extend(check_reconciliation(ctx, findings))
    findings.sort(
        key=lambda f: (
            -Decimal(f["estimated_impact"]),
            {"high": 0, "medium": 1, "low": 2}[f["severity"]],
            f["id"],
        )
    )
    return {
        "stage": "preliminary",
        "findings": findings[: ctx.config.question_cap],
        "held_back_count": max(0, len(findings) - ctx.config.question_cap),
        "total_findings": len(findings),
        "all_findings": findings,
        "check_runs": ctx.diagnostics,
        "config": asdict(ctx.config),
        "pending": bool(findings),
        "ranking_basis": "Largest conditional relative total effect or exposed numeric mass; no comparison of unconfirmed currency units.",
        "data_changes": 0,
        "detector_build": DETECTOR_BUILD,
        "numeric_coverage": {
            c: {
                "strict_numeric_cells": len(ctx.numeric[c]),
                "non_numeric_nonblank_row_ids": ctx.unsupported_numeric[c],
            }
            for c in ctx.names
        },
        "structured_columns_not_expanded": [
            c["id"] for c in table.columns if "structured" in c["source_kinds"]
        ],
    }
