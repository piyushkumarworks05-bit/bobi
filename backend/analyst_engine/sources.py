"""Bring data in from a web link, refresh it later, and swap a refreshed file into a project.

Nothing is replaced silently: a refresh is a new import that must be reviewed and approved like any
other, and swapping it into a project needs an explicit confirmation and an identical set of columns.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from . import remote
from .analysis.service import actor_name
from .errors import EngineError
from .ingestion import ImportOptions, Limits

LINK = "source_link"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _options(stored):
    known = {"encoding", "delimiter", "header", "header_row", "sheets", "record_path"}
    data = {k: v for k, v in (json.loads(stored) if stored else {}).items() if k in known}
    if data.get("sheets") is not None:
        data["sheets"] = tuple(data["sheets"])
    return ImportOptions(**data)


def import_url(engine, url, options, remember=False):
    data, filename = remote.fetch(url, Limits.from_env().max_bytes)
    result = engine.ingest(data, filename, options, True)
    if remember:
        with engine.lock:
            for item in result["datasets"]:
                engine._put(
                    LINK,
                    item["dataset_id"],
                    {"url": remote.normalise(url.strip()), "fetched_at": _now()},
                    record_id=f"srclink-{item['dataset_id']}",
                )
    result["source"] = {"link": remote.shown(url), "remembered": bool(remember)}
    return result


def _columns(engine, dataset):
    table, _version = engine._load(dataset)
    return [(c["id"], c["name"]) for c in table.columns], len(table.rows)


def refresh(engine, dataset):
    """Download the remembered link again as a NEW dataset and say how it differs from the old one."""
    with engine.lock:
        old = engine._dataset(dataset)
        try:
            link = engine._get(f"srclink-{dataset}", LINK)
        except EngineError as exc:
            raise EngineError(
                "This dataset was not imported from a remembered link, so there is nothing to refresh."
            ) from exc
        old_cols, old_rows = _columns(engine, dataset)
    if link.get("db"):
        from . import dbsource

        data, filename, _cut = dbsource.fetch(link["db"], link["schema"], link["table"], Limits.from_env().max_bytes)
    else:
        data, filename = remote.fetch(link["url"], Limits.from_env().max_bytes)
    result = engine.ingest(data, filename, _options(old["import_options"]), True)
    match = next((d for d in result["datasets"] if d["table"] == old["table_name"]), None)
    if match is None:
        raise EngineError(
            f"The refreshed file has no table named '{old['table_name']}'. Nothing was changed."
        )
    with engine.lock:
        new_cols, new_rows = _columns(engine, match["dataset_id"])
        engine._put(
            LINK,
            match["dataset_id"],
            {**{k: v for k, v in link.items() if k != "fetched_at"}, "fetched_at": _now(), "refreshed_from": dataset},
            record_id=f"srclink-{match['dataset_id']}",
        )
    same = new_cols == old_cols
    return {
        "new_dataset_id": match["dataset_id"],
        "refreshed_from": dataset,
        "same_columns": same,
        "columns_added": [n for _, n in new_cols if n not in {n2 for _, n2 in old_cols}],
        "columns_removed": [n for _, n in old_cols if n not in {n2 for _, n2 in new_cols}],
        "rows_before": old_rows,
        "rows_after": new_rows,
        "unchanged_file": result["source_sha256"] == old["source_hash"],
        "next": "Review and approve the new dataset, then swap it into your project.",
    }


def replace_table(engine, project, alias, dataset, actor, confirmed):
    if confirmed is not True:
        raise EngineError("Review the refreshed table and confirm the swap explicitly.")
    actor = actor_name(actor)
    with engine.lock:
        p = engine._get(project, "project")
        if alias not in p["tables"]:
            raise EngineError("That table is not in this project.")
        if dataset in p["tables"].values():
            raise EngineError("That dataset is already in this project.")
        engine._dataset(dataset)
        old_cols, _ = _columns(engine, p["tables"][alias])
        new_cols, _ = _columns(engine, dataset)
        if old_cols != new_cols:
            raise EngineError(
                "The refreshed table does not have exactly the same columns, so it cannot replace "
                "the old one inside this project's definitions. Create a new project instead."
            )
        before = p["tables"][alias]
        p["tables"] = {**p["tables"], alias: dataset}
        engine._put("project", project, p, project)
        engine._log(
            project,
            "table_replaced",
            actor,
            {"table": alias, "from": before, "to": dataset},
        )
        return {
            "project_id": project,
            "table": alias,
            "dataset_id": dataset,
            "next": "Approve the new version if asked, then confirm the briefing setup again.",
        }
