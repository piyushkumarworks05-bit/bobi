"""Compile a narrow analytic grammar; generated SQL must match the reviewed semantics."""

from __future__ import annotations
import re
from decimal import Decimal, InvalidOperation
from datetime import date
import sqlglot
from sqlglot import exp
from ..errors import EngineError
from .contracts import Filter, Plan, Metric

IDENT = re.compile(r"^[a-z][a-z0-9_]*$")


def ident(value):
    if not IDENT.fullmatch(value):
        raise EngineError("Invalid table or column identifier.")
    return '"' + value + '"'


def ref(value, tables):
    try:
        table, column = value.split(".")
    except ValueError as exc:
        raise EngineError("Use table.column references.") from exc
    if table not in tables or column not in {c["id"] for c in tables[table].columns}:
        raise EngineError(f"Unapproved or unknown column: {value}")
    return ident(table) + "." + ident(column)


def numeric(value):
    try:
        n = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise EngineError("Expected an explicit finite decimal value.") from exc
    if not n.is_finite() or len(n.as_tuple().digits) > 26 or abs(n.adjusted()) > 18:
        raise EngineError("Numeric value exceeds the supported exact DECIMAL(38,10) domain.")
    if n != n.quantize(Decimal("0.0000000001")):
        raise EngineError(
            "More than ten decimal places needs an explicit reviewed rounding decision."
        )
    return n


def predicate(f: Filter, tables, params):
    value = ref(f.column, tables)
    if f.op in ("is_null", "not_null"):
        return value + (" IS NULL" if f.op == "is_null" else " IS NOT NULL")
    if f.value is None:
        raise EngineError("A filter comparison requires a value; use is_null for nulls.")
    if f.kind == "number":
        numeric(f.value)
        value = f"CAST({value} AS DECIMAL(38,10))"
        param = "CAST(? AS DECIMAL(38,10))"
    elif f.kind == "date":
        date.fromisoformat(f.value)
        value, param = f"CAST({value} AS DATE)", "CAST(? AS DATE)"
    else:
        param = "?"
    params.append(f.value)
    if f.op == "ieq":
        if f.kind != "text":
            raise EngineError("Case-insensitive equality applies only to text.")
        return f"lower({value}) = lower({param})"
    return (
        f"{value} "
        + {"eq": "=", "ne": "<>", "gt": ">", "ge": ">=", "lt": "<", "le": "<="}[f.op]
        + f" {param}"
    )


def compile_plan(plan: Plan, metric: Metric, tables, joins):
    if plan.status != "ready" or not plan.tables or len(set(plan.tables)) != len(plan.tables):
        raise EngineError("A ready plan with distinct approved tables is required.")
    if set(plan.tables) != set(tables) or metric.table != plan.tables[0]:
        raise EngineError(
            "Metric table and plan tables do not match the approved project selection."
        )
    params = []
    groups = [ref(c, tables) for c in plan.group_by]
    aggregate = (
        "COUNT(*)"
        if metric.aggregate == "count"
        else (
            {"sum": "SUM", "mean": "AVG", "min": "MIN", "max": "MAX"}[metric.aggregate]
            + f"(CAST({ref(metric.table + '.' + metric.column, tables)} AS DECIMAL(38,10)))"
        )
    )
    if metric.conversion:
        rate = numeric(metric.conversion.rate)
        if rate <= 0:
            raise EngineError("A currency rate must be positive.")
        date.fromisoformat(metric.conversion.rate_date)
        params.append(str(rate))
        aggregate = f"({aggregate}) * CAST(? AS DECIMAL(38,10))"
    selections = [f"{g} AS g{i}" for i, g in enumerate(groups)] + [f"{aggregate} AS value"]
    source = ident(plan.tables[0])
    if len(tables) > 1:
        j = joins.get(plan.join_id)
        if not j or j["left"] != plan.tables[0] or j["right"] != plan.tables[1]:
            raise EngineError("Every join must use an explicitly confirmed join record.")
        left = ref(j["left"] + "." + j["left_key"], tables)
        right = ref(j["right"] + "." + j["right_key"], tables)
        source += f" {j['kind'].upper()} JOIN {ident(j['right'])} ON {left} = {right}"
    elif plan.join_id:
        raise EngineError("Join specified for a single-table plan.")
    where = [
        predicate(f, tables, params)
        for f in metric.filters + plan.filters + ([plan.time_window] if plan.time_window else [])
    ]
    sql = "SELECT " + ", ".join(selections) + " FROM " + source
    if where:
        sql += " WHERE " + " AND ".join("(" + p + ")" for p in where)
    if groups:
        sql += (
            " GROUP BY "
            + ", ".join(groups)
            + " ORDER BY "
            + ", ".join(f"g{i} NULLS FIRST" for i in range(len(groups)))
        )
    return sql, params


def validate_sql(code, canonical):
    try:
        statements = sqlglot.parse(code, read="duckdb")
        expected = sqlglot.parse_one(canonical, read="duckdb")
    except sqlglot.errors.SqlglotError as exc:
        raise EngineError("SQL could not be parsed.") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise EngineError(
            "Only a single approved SELECT is allowed; unsupported WITH queries are rejected."
        )
    # Exact AST equivalence is stronger than a blacklist. No aliases, expressions, functions,
    # file paths, subqueries, extensions or extra statements can be added by the model.
    if statements[0] != expected:
        raise EngineError(
            "Generated SQL differs from the approved plan (tables, filters, grouping or metric)."
        )
    return statements[0].sql(dialect="duckdb")
