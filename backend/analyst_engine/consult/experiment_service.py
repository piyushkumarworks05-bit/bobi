"""Setup suggestions, run and storage for the A/B test readout."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..errors import EngineError
from . import experiment
from .service import _now, _saved

GROUP_WORDS = {"group", "variant", "arm", "bucket", "treatment", "experiment", "test", "cell"}
USER_WORDS = {"user", "customer", "visitor", "device", "session", "account", "member"}


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metric(_M):
    column: str
    kind: str = Field(pattern="^(binary|number)$")
    better: str = Field(default="higher", pattern="^(higher|lower)$")


class Config(_M):
    table: str
    group: str
    control: str = Field(min_length=1, max_length=80)
    expected: dict[str, float] | None = None
    user: str | None = None
    primary: Metric
    guardrails: list[Metric] = Field(default_factory=list, max_length=experiment.MAX_GUARDRAILS)
    date: str | None = None
    date_format: str | None = Field(default=None, pattern="^(iso|dmy|mdy)$")
    segment: str | None = None
    number_style: str = Field(default="international", pattern="^(international|indian)$")


def _kind(values):
    """Describe a column from its values: binary, number, and how many different values it has."""
    present = [str(v).strip() for v in values if v is not None and str(v).strip()]
    distinct = set(present)
    if not present:
        return {"distinct": 0}
    binary = all(v.lower() in experiment.BINARY for v in distinct) and len(distinct) <= 2
    numeric = (
        sum(1 for v in present if experiment.parse_value(v, "number") is not None) / len(present)
        >= 0.95
    )
    counts = {}
    for v in present:
        counts[v] = counts.get(v, 0) + 1
    return {
        "distinct": len(distinct),
        "values": [v for v, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
        if len(distinct) <= 12
        else [],
        "binary": binary,
        "number": numeric and not binary,
        "group_like": 2 <= len(distinct) <= experiment.MAX_GROUPS,
    }


def suggest(engine, project):
    with engine.lock:
        _, tables, _versions, _, _, _, _, approvals = engine._snapshot(project, True)
        out = []
        for alias, table in tables.items():
            cols = []
            for c in table.columns:
                k = _kind([r.get(c["id"]) for r in table.rows])
                words_ = set(c["name"].lower().replace("-", "_").split("_"))
                cols.append(
                    {
                        "id": c["id"],
                        "name": c["name"],
                        **k,
                        "group_hint": bool(words_ & GROUP_WORDS),
                        "user_hint": bool(words_ & USER_WORDS),
                    }
                )
            out.append({"table": alias, "rows": len(table.rows), "columns": cols})
        return {
            "tables": out,
            "approvals_needed": bool(approvals),
            "note": "Pick the group column, the control group and a main metric. Add a user column if one user can have several rows.",
        }


def run(engine, project, actor, confirmed, config, approve_versions=False):
    if confirmed is not True:
        raise EngineError("Review the choices and confirm them explicitly.")
    try:
        cfg = Config.model_validate(config)
    except ValidationError as exc:
        raise EngineError(
            "The test setup is not valid.", details={"validation": str(exc)[:600]}
        ) from exc
    with engine.lock:
        p, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        if approvals:
            if not approve_versions:
                raise EngineError(
                    "The latest version of a table has not been approved for analysis. Review its "
                    "profile, then tick the approval box."
                )
            for entry in approvals:
                engine.approve_analysis_version(
                    project, entry["table"], entry["version"], actor, True
                )
            p, tables, versions, *_ = engine._snapshot(project, True)
        if cfg.table not in tables:
            raise EngineError("That table is not in this project.")
        table = tables[cfg.table]
        names = {c["id"]: c["name"] for c in table.columns}
        used = [
            cfg.group,
            cfg.primary.column,
            *[g.column for g in cfg.guardrails],
            *filter(None, [cfg.user, cfg.date, cfg.segment]),
        ]
        if any(u not in names for u in used):
            raise EngineError("A chosen column was not found in this table.")
        if len(set(used)) != len(used):
            raise EngineError("Each chosen column can be used for one role only.")
        if cfg.date and not cfg.date_format:
            raise EngineError("Say how dates are written (day first, month first or ISO).")
        rows = table.rows
        dataset = p["tables"][cfg.table]
        version = versions[dataset]
    d = cfg.model_dump()
    d["primary"] = {**d["primary"], "name": names[cfg.primary.column]}
    d["guardrails"] = [{**g, "name": names[g["column"]]} for g in d["guardrails"]]
    d["expected"] = {k: v for k, v in (cfg.expected or {}).items()} or None
    result = experiment.analyse(rows, d)
    checks = experiment.verify(result)
    kept, withheld = experiment.compose({"number_style": cfg.number_style}, result)
    payload = experiment.public(
        result, {"number_style": cfg.number_style}, checks, kept, withheld, actor, _now()
    )
    payload["source"] = {
        "table": cfg.table,
        "dataset": dataset,
        "version": version,
        "rows": len(rows),
    }
    with engine.lock:
        engine._put("experiment", project, payload, record_id=f"experiment-{project}")
        engine._log(
            project,
            "experiment_run",
            actor,
            {"table": cfg.table, "status": payload["verification"]["status"]},
        )
    return payload


def latest(engine, project, required=True):
    with engine.lock:
        item = _saved(engine, project, "experiment")
    if item is None:
        if required:
            raise EngineError("Run the readout first.")
        return {"exists": False}
    return item

