"""Briefing workflow on top of an analysis project: suggest, confirm, run, read."""

from __future__ import annotations

from datetime import date, datetime, timezone
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..errors import EngineError
from ..profiling import profile
from ..analysis.quick import MONEY, QUANTITY, _ambiguous_dates, _column_kind, _title, _words
from . import compute, deeper, format as fmt, links as linking, verify as verification, words

SCHEMA = "briefing/1"
DATE_NAME_WORDS = {
    "date",
    "day",
    "time",
    "timestamp",
    "created",
    "order",
    "ordered",
    "booked",
    "at",
    "on",
}
CUSTOMER_WORDS = {"customer", "client", "buyer", "member", "account", "user"}
DIMENSION_WORDS = {
    "region",
    "state",
    "city",
    "zone",
    "country",
    "category",
    "product",
    "channel",
    "segment",
    "type",
    "plan",
    "source",
    "branch",
    "store",
    "method",
    "mode",
    "gender",
    "tier",
    "status",
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class BusinessContext(_Model):
    business_name: str = Field(default="", max_length=80)
    business_type: Literal["ecommerce_retail", "services", "subscription", "finance", "other"] = (
        "other"
    )
    goal: Literal["grow_revenue", "cut_costs", "keep_customers", "understand_performance"] = (
        "understand_performance"
    )
    currency: str = Field(default="", max_length=8)
    number_style: Literal["international", "indian"] | None = None
    period: Literal["auto", "month", "week"] = "auto"
    notes: str = Field(default="", max_length=500)

    @field_validator("currency")
    @classmethod
    def no_digits(cls, value):
        if any(ch.isdigit() for ch in value):
            raise ValueError("Currency is a symbol or code such as ₹ or INR, without digits.")
        return value


class Link(_Model):
    right_table: str
    left_key: str
    right_key: str
    via: str | None = None
    columns: list[str] = Field(min_length=1, max_length=linking.MAX_LINK_COLUMNS)
    accept_orphans: bool = False


class Mapping(_Model):
    table: str
    measure: str
    measure_label: str = Field(default="", max_length=40)
    measure_kind: Literal["money", "number"] = "money"
    date: str | None = None
    date_format: Literal["iso", "dmy", "mdy"] | None = None
    dimensions: list[str] = Field(default_factory=list, max_length=3)
    quantity: str | None = None
    customer: str | None = None
    links: list[Link] = Field(default_factory=list, max_length=linking.MAX_LINKS)


def _parse(model, value):
    try:
        return model.model_validate(value).model_dump()
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "input"
        raise EngineError(f"Invalid {where}: {first['msg']}") from exc


# ----- suggestions ---------------------------------------------------------------------------


READABLE = 0.95  # a column this readable is offered; the unreadable rest is counted, never guessed
MIN_CELLS = 5


def _numeric_cells(table, column_id):
    values = [r[column_id] for r in table.rows if r[column_id] not in (None, "")]
    sample = values[:5000]
    return sum(1 for v in sample if compute.parse_number(v) is not None), len(sample)


def _mostly_numeric(table, column_id):
    ok, total = _numeric_cells(table, column_id)
    return total >= MIN_CELLS and ok / total >= READABLE


def _date_choice(table, column_id):
    values = [r[column_id] for r in table.rows if r[column_id] not in (None, "")]
    sample = values[:5000]
    counts = {
        style: sum(1 for v in sample if compute.parse_date(v, style))
        for style in ("iso", "dmy", "mdy")
    }
    need = len(sample)
    full = [s for s, c in counts.items() if need >= MIN_CELLS and c / need >= READABLE]
    if "iso" in full:
        default = "iso"
    elif len(full) == 1:
        default = full[0]
    else:
        default = None  # ambiguous or unreadable: the person must choose
    return default, counts, need


def _score(words_, preferred):
    return sum(1 for w in words_ if w in preferred)


def suggest_setup(engine, project):
    with engine.lock:
        _, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        datasets = engine._get(project, "project")["tables"]
        existing = _saved(engine, project, "briefing_setup")
        out = []
        for alias, table in tables.items():
            prof = profile(table)
            rows = prof["row_count"]
            measures, dates, dims, quantities, customer_cols = [], [], [], [], []
            for col in prof["columns"]:
                kind, _why = _column_kind(col, rows)
                w = _words(col["name"])
                item = {"id": col["id"], "name": col["name"], "label": _title(col["name"])}
                if _score(w, CUSTOMER_WORDS) and col["distinct_non_null"] >= 2:
                    customer_cols.append({**item, "distinct": col["distinct_non_null"]})
                if kind == "measure":
                    named = _score(w, MONEY | QUANTITY)
                    measures.append({**item, "score": _score(w, MONEY) * 2 + (1 if named else 0)})
                    if _score(w, QUANTITY):
                        quantities.append(item)
                elif kind == "date":
                    default, counts, need = _date_choice(table, col["id"])
                    dates.append(
                        {
                            **item,
                            "score": _score(w, DATE_NAME_WORDS),
                            "format_default": default,
                            "format_matches": counts,
                            "values_checked": need,
                            "ambiguous": _ambiguous_dates(prof, col["id"]),
                        }
                    )
                elif kind in ("other", "text", "identifier") and col["candidate_type"] not in (
                    "integer",
                    "decimal",
                ):
                    # A column with a few unreadable cells is classed as mixed or text. Offer it
                    # when nearly all of it is readable; the rest is counted and left out.
                    if _mostly_numeric(table, col["id"]) and not set(w) & {
                        "id",
                        "phone",
                        "zip",
                        "pin",
                        "pincode",
                    }:
                        ok, total = _numeric_cells(table, col["id"])
                        measures.append(
                            {**item, "score": _score(w, MONEY) * 2, "unreadable": total - ok}
                        )
                    else:
                        default, counts, need = _date_choice(table, col["id"])
                        if default and need >= MIN_CELLS:
                            dates.append(
                                {
                                    **item,
                                    "score": _score(w, DATE_NAME_WORDS),
                                    "format_default": default,
                                    "format_matches": counts,
                                    "values_checked": need,
                                    "ambiguous": False,
                                    "unreadable": need - counts[default],
                                }
                            )
                        elif (
                            kind == "text"
                            and 1 < col["distinct_non_null"] <= 30
                            and col["distinct_non_null"] <= max(2, rows // 2)
                        ):
                            dims.append(
                                {
                                    **item,
                                    "score": _score(w, DIMENSION_WORDS),
                                    "distinct": col["distinct_non_null"],
                                }
                            )
                elif kind == "dimension":
                    dims.append(
                        {
                            **item,
                            "score": _score(w, DIMENSION_WORDS),
                            "distinct": col["distinct_non_null"],
                        }
                    )
            measures.sort(key=lambda m: (-m["score"], m["name"]))
            dates.sort(key=lambda d: (-d["score"], d["name"]))
            dims.sort(key=lambda d: (-d["score"], d["distinct"], d["name"]))
            best_measure = measures[0] if measures and measures[0]["score"] >= 2 else None
            best_date = dates[0] if dates else None
            out.append(
                {
                    "table": alias,
                    "rows": rows,
                    "version": versions[datasets[alias]],
                    "measures": measures,
                    "dates": dates,
                    "dimensions": dims,
                    "quantities": quantities,
                    "customers": customer_cols,
                    "suggested": {
                        "measure": best_measure["id"] if best_measure else None,
                        "measure_label": best_measure["label"].lower() if best_measure else "",
                        "date": best_date["id"] if best_date else None,
                        "date_format": best_date["format_default"] if best_date else None,
                        "dimensions": [d["id"] for d in dims if d["score"] > 0][:3]
                        or [d["id"] for d in dims][:2],
                        "quantity": quantities[0]["id"] if quantities else None,
                        "customer": customer_cols[0]["id"] if customer_cols else None,
                    },
                }
            )
        out.sort(key=lambda t: -t["rows"])
        suggestions = _link_suggestions(tables, out)
        return {
            "project_id": project,
            "note": "Suggestions only. Nothing is used until you confirm them. Amounts are used "
            "exactly as written in the table: no currency conversion, no filters.",
            "approvals_needed": approvals,
            "tables": out,
            "link_suggestions": suggestions,
            "saved": existing,
        }


def _link_suggestions(tables, suggested):
    """Other tables that can be looked up from each table, with what the lookup would do."""
    from ..analysis.quick import _join_items

    if len(tables) < 2:
        return []
    profiles = {alias: profile(t) for alias, t in tables.items()}
    out = []
    for item in _join_items(tables, profiles):
        spec = item["spec"] if "spec" in item else item.get("definition", {})
        left, right = spec["left"], spec["right"]
        try:
            report = linking.check_link(
                tables[left].rows, tables[right].rows, spec["left_key"], spec["right_key"]
            )
        except EngineError:
            continue
        rows = profiles[right]["row_count"]
        dims = []
        for col in profiles[right]["columns"]:
            if col["id"] == spec["right_key"]:
                continue
            kind, _why = _column_kind(col, rows)
            if kind == "dimension" or (kind == "text" and 1 < col["distinct_non_null"] <= 30):
                dims.append(
                    {
                        "id": linking.linked_id(right, col["id"]),
                        "column": col["id"],
                        "name": col["name"],
                        "distinct": col["distinct_non_null"],
                    }
                )
        if dims:
            out.append(
                {
                    "table": left,
                    "right_table": right,
                    "left_key": spec["left_key"],
                    "right_key": spec["right_key"],
                    "report": report,
                    "dimensions": dims,
                    "note": "A lookup: each row of the main table finds at most one row of the "
                    "other table. Rows are never added or repeated.",
                }
            )
    return out


# ----- confirm -------------------------------------------------------------------------------


def _saved(engine, project, kind):
    items = engine._list(project, kind)
    return items[-1] if items else None


def confirm_setup(engine, project, actor, confirmed, context, mapping, approve_versions=False):
    if confirmed is not True:
        raise EngineError(
            "Review the business details and column choices, then confirm them explicitly."
        )
    context = _parse(BusinessContext, context)
    mapping = _parse(Mapping, mapping)
    if not context["number_style"]:
        context["number_style"] = fmt.default_style(context["currency"])
    with engine.lock:
        _, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        if mapping["table"] not in tables:
            raise EngineError("That table is not in this project.")
        table = tables[mapping["table"]]
        cols = {c["id"]: c for c in table.columns}
        prof = {c["id"]: c for c in profile(table)["columns"]}

        def need(column, kinds, what):
            if column not in cols:
                raise EngineError(f"The {what} column was not found in this table.")
            if prof[column]["candidate_type"] in kinds:
                return
            if "integer" in kinds and _mostly_numeric(table, column):
                return
            if "date_or_datetime" in kinds and _date_choice(table, column)[0] is not None:
                return
            raise EngineError(
                f"The {what} column '{cols[column]['name']}' does not hold {' or '.join(kinds)} values."
            )

        need(mapping["measure"], ("integer", "decimal"), "amount")
        if mapping["quantity"]:
            need(mapping["quantity"], ("integer", "decimal"), "quantity")
        if mapping["date"]:
            need(mapping["date"], ("date_or_datetime",), "date")
            if mapping["date_format"] is None:
                raise EngineError(
                    "Choose how the dates are written (year-month-day, day/month/year or "
                    "month/day/year). It was not guessed."
                )
            default, counts, need_n = _date_choice(table, mapping["date"])
            if need_n and counts[mapping["date_format"]] / need_n < READABLE:
                raise EngineError(
                    f"Only {counts[mapping['date_format']]} of {need_n} dates match the chosen "
                    "format. Choose another format or clean the dates first."
                )
        linked_names, link_reports = {}, []
        earlier = {}
        for link in mapping["links"]:
            if link["right_table"] not in tables or link["right_table"] == mapping["table"]:
                raise EngineError("A linked table must be another table of this project.")
            if link["right_table"] in earlier:
                raise EngineError("Each other table can be linked once.")
            via = link.get("via")
            if via is None:
                left_cols = cols
            elif via in earlier:
                left_cols = {c["id"]: c for c in tables[via].columns}
            else:
                raise EngineError("A link can only go through a table linked earlier in the list.")
            right = tables[link["right_table"]]
            rcols = {c["id"]: c["name"] for c in right.columns}
            if link["left_key"] not in left_cols or link["right_key"] not in rcols:
                raise EngineError("A link key column was not found.")
            if any(c not in rcols or c == link["right_key"] for c in link["columns"]):
                raise EngineError("A linked column was not found in the other table.")
            rprof = {c["id"]: c for c in profile(right)["columns"]}
            for c in link["columns"]:
                if rprof[c]["distinct_non_null"] > 200:
                    raise EngineError(f"'{rcols[c]}' has too many different values to group by.")
                linked_names[linking.linked_id(link["right_table"], c)] = _title(
                    f"{link['right_table']} {rcols[c]}"
                )
            earlier[link["right_table"]] = True
        _, link_reports = linking.apply_links(table.rows, tables, mapping["links"])
        known = {**{c: cols[c]["name"] for c in cols}, **linked_names}
        if mapping["customer"]:
            if mapping["customer"] not in cols:
                raise EngineError("The customer column was not found in this table.")
            if not mapping["date"]:
                raise EngineError("Customer analysis needs a date column.")
        chosen = [
            mapping["measure"],
            mapping["date"],
            mapping["quantity"],
            mapping["customer"],
            *mapping["dimensions"],
        ]
        chosen = [c for c in chosen if c]
        if len(set(chosen)) != len(chosen):
            raise EngineError("Each column can be used for one role only.")
        for dim in mapping["dimensions"]:
            if dim not in known:
                raise EngineError("A grouping column was not found in this table.")
            if dim in linked_names:
                continue
            if prof[dim]["distinct_non_null"] > 200:
                raise EngineError(
                    f"'{cols[dim]['name']}' has too many different values to group by."
                )
        if not mapping["measure_label"]:
            mapping["measure_label"] = _title(cols[mapping["measure"]]["name"]).lower()
        if approvals:
            if not approve_versions:
                raise EngineError(
                    "The latest version of a table has not been approved for analysis. Tick the "
                    "approval box after reviewing its profile."
                )
            for entry in approvals:
                engine.approve_analysis_version(
                    project, entry["table"], entry["version"], actor, True
                )
            _, tables, versions, *_ = engine._snapshot(project, True)
        dataset = engine._get(project, "project")["tables"][mapping["table"]]
        record = engine._put(
            "briefing_setup",
            project,
            {
                "context": context,
                "mapping": mapping,
                "version": versions[dataset],
                "columns": {c: known[c] for c in chosen},
                "link_versions": {
                    link["right_table"]: versions[
                        engine._get(project, "project")["tables"][link["right_table"]]
                    ]
                    for link in mapping["links"]
                },
                "links_checked": link_reports,
                "actor": actor,
                "confirmed_at": _now(),
            },
            record_id=f"bsetup-{project}",
        )
        engine._log(
            project,
            "briefing_setup_confirmed",
            actor,
            {"table": mapping["table"], "version": versions[dataset]},
        )
        return record


# ----- run -----------------------------------------------------------------------------------


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dec(value, places=2):
    if value is None:
        return None
    return format(fmt.to_decimal(value, places), "f")


def run_briefing(engine, project, actor):
    with engine.lock:
        setup = _saved(engine, project, "briefing_setup")
        if not setup:
            raise EngineError("Confirm the business details and column choices first.")
        context, mapping = setup["context"], setup["mapping"]
        p, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        if approvals:
            raise EngineError("A table version needs approval before the briefing can run.")
        dataset = p["tables"][mapping["table"]]
        if versions[dataset] != setup["version"]:
            raise EngineError(
                "The table changed after you confirmed the setup. Review the column choices again."
            )
        table = tables[mapping["table"]]
        source = engine._dataset(dataset)
        flags = profile(table)["flags"]
        rows = table.rows
        link_reports, link_checks = [], []
        if mapping["links"]:
            for alias, saved in setup.get("link_versions", {}).items():
                if versions[p["tables"][alias]] != saved:
                    raise EngineError(
                        f"The linked table '{alias}' changed after you confirmed the setup. "
                        "Review the links again."
                    )
            linked_rows, link_reports = linking.apply_links(rows, tables, mapping["links"])
            link_checks = linking.verify_links(rows, linked_rows, tables, mapping["links"])
            rows = linked_rows
        column_names = setup["columns"]
        dimension_names = [_title(column_names[c]) for c in mapping["dimensions"]]
    # heavy part runs outside the engine lock
    result = compute.analyse(rows, mapping, dimension_names, context["period"])
    check = verification.verify(result, dimension_names)
    if result.get("deeper") and check["status"] == "VERIFIED":
        deep_checks = deeper.verify_deeper(result, result["_keys"], result["granularity"])
        check["checks"] = [*check["checks"], *deep_checks]
        if any(not c["ok"] for c in deep_checks):
            check = {
                **check,
                "status": "BLOCKED",
                "reason": "The deeper analysis did not match an independent re-check.",
            }
    if link_checks:
        check["checks"] = [*link_checks, *check["checks"]]
        if any(not c["ok"] for c in link_checks):
            check = {
                **check,
                "status": "BLOCKED",
                "reason": "The table lookup did not match an independent re-check.",
            }
    briefing = _public(
        result,
        check,
        context,
        mapping,
        dimension_names,
        setup,
        source,
        versions[dataset],
        len(flags),
        actor,
    )
    briefing["source"]["links"] = link_reports
    if link_reports:
        briefing["honesty"].append(
            "Columns from linked tables were looked up by key; main-table rows were never added, "
            "dropped or repeated. Rows with no match are shown as '(no match)'."
        )
    with engine.lock:
        engine._put("briefing", project, briefing, record_id=f"briefing-{project}")
        engine._log(
            project,
            "briefing_run",
            actor,
            {"status": briefing["verification"]["status"], "rows_used": result["rows_used"]},
        )
    return briefing


def latest_briefing(engine, project, required=True):
    with engine.lock:
        engine._get(project, "project")
        found = _saved(engine, project, "briefing")
        if not found:
            if required:
                raise EngineError("No briefing has been run for this project yet.")
            return {"exists": False}
        return found


def _kpis(w, result, change):
    out = [
        {
            "id": "total",
            "label": f"Total {w.label}",
            "value": _dec(result["total"]),
            "display": w.amount(result["total"]),
            "definition": "Sum of the chosen amount column over every record with a readable amount"
            + (" and date." if result["span"] else "."),
        },
        {
            "id": "rows",
            "label": "Records used",
            "value": str(result["rows_used"]),
            "display": w.count(result["rows_used"]),
            "definition": f"Records counted, out of {w.count(result['rows_total'])} in the table.",
        },
    ]
    if result["rows_used"]:
        out.append(
            {
                "id": "avg_per_row",
                "label": f"Average {w.label} per record",
                "value": _dec(Fraction(result["total"]) / result["rows_used"]),
                "display": w.amount(Fraction(result["total"]) / result["rows_used"]),
                "definition": "Total divided by records used.",
            }
        )
    complete = [p for p in result["periods"] if p["complete"]]
    if change:
        out += [
            {
                "id": "latest",
                "label": f"Latest complete {result['granularity']}: {change['current']['label']}",
                "value": _dec(change["current"]["total"]),
                "display": w.amount(change["current"]["total"]),
                "definition": f"Total for {change['current']['label']}, compared with {change['previous']['label']}.",
            },
            {
                "id": "change",
                "label": "Change from the period before",
                "value": _dec(change["delta"]),
                "display": ("+" if change["delta"] >= 0 else "-") + w.amount(abs(change["delta"])),
                "definition": "Latest complete period minus the one before it."
                + (
                    f" That is {'up' if change['delta'] >= 0 else 'down'} {w.pct(change['pct'])}."
                    if change["pct"] is not None
                    else " The earlier period was zero, so no percentage is given."
                ),
            },
        ]
    if len(complete) >= 3:
        best = max(complete, key=lambda p: p["total"])
        worst = min(complete, key=lambda p: p["total"])
        out += [
            {
                "id": "best",
                "label": f"Strongest {result['granularity']}: {best['label']}",
                "value": _dec(best["total"]),
                "display": w.amount(best["total"]),
                "definition": "Highest total among complete periods.",
            },
            {
                "id": "worst",
                "label": f"Weakest {result['granularity']}: {worst['label']}",
                "value": _dec(worst["total"]),
                "display": w.amount(worst["total"]),
                "definition": "Lowest total among complete periods.",
            },
        ]
    return out


def _deeper_public(d, w):
    if not d:
        return {}
    out = {}
    t = d.get("trend")
    if t:
        out["trend"] = {
            "kind": t["kind"],
            "periods_used": t["periods_used"],
            "steady": t["steady"],
            "slope_per_period": _dec(t["slope"]),
            "fit_r2": _dec(t["r2"], 3),
            "next_period": t["next_label"],
            "forecast": _dec(t["forecast"]),
            "low": _dec(t["low"]) if t["low"] is not None else None,
            "high": _dec(t["high"]),
            "series": [{"label": a, "total": _dec(b)} for a, b in t["series"]],
            "note": "A straight-line estimate from complete periods. It is not a verified fact.",
        }
    u = d.get("unusual")
    if u:
        out["unusual_change"] = {
            "period": u["label"],
            "latest_change": _dec(u["latest"]),
            "earlier_changes": u["earlier_count"],
            "biggest_earlier_change": _dec(u["biggest_earlier"]),
            "larger_than_any_earlier": u["larger_than_any"],
        }
    c = d.get("customers")
    if c:
        if not c["enough"]:
            out["customers"] = {"enough": False, "customers": c["customers"]}
        else:
            out["customers"] = {
                "enough": True,
                "customers": c["customers"],
                "records_without_customer": c["without_key"],
                "repeat_customers": c["repeat"],
                "repeat_pct": _dec(c["repeat_pct"], 1),
                "cohorts": [
                    {
                        "period": k["label"],
                        "customers": k["size"],
                        "ordered_again_next_period": k["kept"],
                        "pct": _dec(k["kept_pct"], 1),
                    }
                    for k in c["cohorts"]
                ],
                "top_customer_share_pct": _dec(c["top1_pct"], 1),
                "top_five_share_pct": _dec(c["top5_pct"], 1),
                "note": "Customers are not named in reports.",
            }
    return out


def _public(
    result, check, context, mapping, dimension_names, setup, source, version, flag_count, actor
):
    w = words.Writer(context, mapping)
    change = result["change"]
    blocked = check["status"] == "BLOCKED"
    composed = (
        {"findings": [], "withheld": []}
        if blocked
        else words.compose(context, mapping, result, dimension_names)
    )
    periods = [
        {
            "label": p["label"],
            "start": p["start"].isoformat(),
            "end": p["end"].isoformat(),
            "total": _dec(p["total"]),
            "display": w.amount(p["total"]),
            "rows": p["rows"],
            "coverage": p["coverage"],
            "complete": p["complete"],
        }
        for p in result["periods"]
    ]
    segments = [
        {
            "dimension": s["dimension"],
            "distinct": s["distinct"],
            "top1_share_pct": _dec(s["top1_share_pct"], 1),
            "top3_share_pct": _dec(s["top3_share_pct"], 1),
            "values": [
                {
                    "value": v["value"],
                    "total": _dec(v["total"]),
                    "display": w.amount(v["total"]),
                    "share_pct": _dec(v["share_pct"], 1),
                    "rows": v["rows"],
                }
                for v in s["values"]
            ],
        }
        for s in result["segments"]
    ]
    change_public = None
    if change:
        change_public = {
            "previous": next(p for p in periods if p["label"] == change["previous"]["label"]),
            "current": next(p for p in periods if p["label"] == change["current"]["label"]),
            "delta": _dec(change["delta"]),
            "pct": _dec(change["pct"], 1),
            "by_segment": [
                {
                    "dimension": s["dimension"],
                    "values": [
                        {
                            "value": v["value"],
                            "before": _dec(v["before"]),
                            "after": _dec(v["after"]),
                            "delta": _dec(v["delta"]),
                            "display": w.amount(v["delta"]),
                            "share_of_change_pct": _dec(v["share_of_change_pct"], 1),
                        }
                        for v in s["values"]
                    ],
                }
                for s in change["by_segment"]
            ],
        }
    pv = result["price_volume"]
    pv_public = None
    if pv:
        pv_public = {
            "volume_effect": _dec(pv["volume_effect"]),
            "price_effect": _dec(pv["price_effect"]),
            "change": _dec(pv["change"]),
            "units_before": _dec(pv["before"]["units"]),
            "units_after": _dec(pv["after"]["units"]),
            "per_unit_before": _dec(pv["before"]["per_unit"]),
            "per_unit_after": _dec(pv["after"]["per_unit"]),
        }
    return {
        "schema": SCHEMA,
        "generated_at": _now(),
        "generated_by": actor,
        "context": context,
        "measure": {
            "label": w.label,
            "kind": mapping["measure_kind"],
            "column": setup["columns"][mapping["measure"]],
        },
        "source": {
            "file": source["filename"],
            "table": mapping["table"],
            "version": version,
            "source_sha256": source["source_hash"],
            "columns": setup["columns"],
        },
        "rows": {
            "total": result["rows_total"],
            "used": result["rows_used"],
            "left_out_bad_amount": result["left_out"]["bad_amount"],
            "left_out_missing_date": result["left_out"]["missing_date"],
            "amount_left_out": _dec(result["left_out"]["amount_left_out"]),
        },
        "open_data_flags": flag_count,
        "span": result["span"]
        and {k: (v.isoformat() if isinstance(v, date) else v) for k, v in result["span"].items()},
        "granularity": result["granularity"],
        "kpis": [] if blocked else _kpis(w, result, change),
        "periods": periods,
        "segments": segments,
        "change": change_public,
        "price_volume": pv_public,
        "deeper": {} if blocked else _deeper_public(result.get("deeper"), w),
        "findings": composed["findings"],
        "withheld_findings": composed["withheld"],
        "verification": {
            "status": check["status"],
            "reason": check["reason"],
            "checks_run": len(check["checks"]),
            "checks_failed": [c for c in check["checks"] if not c["ok"]],
            "checks": check["checks"][:300],
            "method": "Every total, period, segment and effect is computed twice: exactly in "
            "Python, then again by an independent database query. Both must agree to the last digit.",
        },
        "honesty": [
            "Amounts are used exactly as written; no currency conversion or filters were applied.",
            "Records without a readable amount or date are left out and counted, never guessed.",
            "Only complete periods are compared.",
            "Options are suggestions to look into, not verified facts and not instructions.",
        ],
    }


def write_narrative(engine, project, actor, provider):
    from . import narrative

    with engine.lock:
        briefing = latest_briefing(engine, project)
    result = narrative.write(briefing, provider)  # network call, outside the lock
    with engine.lock:
        current = latest_briefing(engine, project)
        if current["generated_at"] != briefing["generated_at"]:
            raise EngineError("The briefing was re-run while the summary was written. Try again.")
        current["narrative"] = result
        engine._put("briefing", project, current, record_id=f"briefing-{project}")
        engine._log(
            project,
            "briefing_narrative",
            actor,
            {"kept": len(result["paragraphs"]), "withheld": len(result["withheld"])},
        )
    return current
