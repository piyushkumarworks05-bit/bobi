"""Setup, run and storage for correlation, drivers (regression), group comparison and outliers."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..errors import EngineError
from . import experiment_service, relationships
from .service import _now

MODES = ("correlations", "drivers", "compare", "outliers")


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Predictor(_M):
    column: str
    kind: str = Field(pattern="^(number|category)$")


class CorrelationsConfig(_M):
    table: str
    columns: list[str] = Field(min_length=2, max_length=12)


class DriversConfig(_M):
    table: str
    target: str
    target_kind: str = Field(pattern="^(number|binary)$")
    predictors: list[Predictor] = Field(min_length=1, max_length=8)
    interactions: list[list[str]] = Field(default_factory=list, max_length=3)


class CompareConfig(_M):
    table: str
    value: str
    value_kind: str = Field(pattern="^(number|category)$")
    group: str


class OutliersConfig(_M):
    table: str
    columns: list[str] = Field(min_length=1, max_length=12)


CONFIGS = {
    "correlations": CorrelationsConfig,
    "drivers": DriversConfig,
    "compare": CompareConfig,
    "outliers": OutliersConfig,
}


def suggest(engine, project):
    base = experiment_service.suggest(engine, project)
    for t in base["tables"]:
        for c in t["columns"]:
            c["category"] = bool(2 <= c.get("distinct", 0) <= relationships.MAX_GROUP_LEVELS)
    base["modes"] = list(MODES)
    base["note"] = "Pick an analysis, then the columns. Nothing here shows what causes what."
    return base


def _columns(mode, cfg):
    if mode == "correlations":
        return list(cfg.columns)
    if mode == "outliers":
        return list(cfg.columns)
    if mode == "drivers":
        return [cfg.target, *[p.column for p in cfg.predictors]]
    return [cfg.value, cfg.group]


def run(engine, project, actor, confirmed, mode, config, approve_versions=False):
    if confirmed is not True:
        raise EngineError("Review the choices and confirm them explicitly.")
    if mode not in MODES:
        raise EngineError("Choose one of: correlations, drivers, compare, outliers.")
    try:
        cfg = CONFIGS[mode].model_validate(config)
    except ValidationError as exc:
        raise EngineError(
            "The setup is not valid.", details={"validation": str(exc)[:600]}
        ) from exc
    with engine.lock:
        p, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        if approvals:
            if not approve_versions:
                raise EngineError(
                    "The latest version of a table has not been approved for analysis. Review its profile, then tick the approval box."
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
        used = _columns(mode, cfg)
        if any(u not in names for u in used):
            raise EngineError("A chosen column was not found in this table.")
        if len(set(used)) != len(used):
            raise EngineError("Each column can be used once.")
        if mode == "drivers":
            numeric = {p.column for p in cfg.predictors if p.kind == "number"}
            for pair in cfg.interactions:
                if len(pair) != 2 or pair[0] == pair[1] or not set(pair) <= numeric:
                    raise EngineError("An interaction needs two different columns that are both chosen as numbers.")
        rows, dataset = table.rows, p["tables"][cfg.table]
        version = versions[dataset]
    if not rows:
        raise EngineError("The table has no rows.")
    if mode == "correlations":
        result = relationships.correlations(rows, names, cfg.columns)
    elif mode == "outliers":
        result = relationships.outliers(rows, names, cfg.columns)
    elif mode == "drivers":
        preds = [x.model_dump() for x in cfg.predictors]
        fn = (
            relationships.drivers_linear
            if cfg.target_kind == "number"
            else relationships.drivers_logistic
        )
        result = fn(rows, names, cfg.target, preds, [tuple(x) for x in cfg.interactions])
    else:
        if cfg.value_kind == "number":
            result = relationships.compare_numeric(rows, names, cfg.value, cfg.group)
        else:
            result = relationships.compare_categories(rows, names, cfg.value, cfg.group)
    payload = relationships.finish(result, actor, _now())
    payload["source"] = {
        "table": cfg.table,
        "dataset": dataset,
        "version": version,
        "rows": len(rows),
    }
    with engine.lock:
        engine._put("stats", project, payload, record_id=f"stats-{mode}-{project}")
        engine._log(
            project, "stats_run", actor, {"mode": mode, "status": payload["verification"]["status"]}
        )
    return payload


def latest(engine, project, mode, required=True):
    if mode not in MODES:
        raise EngineError("Unknown analysis.")
    with engine.lock:
        items = [i for i in engine._list(project, "stats") if i["id"] == f"stats-{mode}-{project}"]
    if not items:
        if required:
            raise EngineError("Run this analysis first.")
        return {"exists": False}
    return items[-1]
