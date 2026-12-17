"""Append-only version snapshots and audit events in DuckDB; immutable source bytes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from .cleaning import preview_steps
from .errors import Conflict, EngineError
from .ingestion import ImportOptions, RawTable, ingest_bytes
from .ingestion import require_rows as _require_rows
from .profiling import metrics, profile


def _id():
    return uuid.uuid4().hex


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def _digest(table):
    return hashlib.sha256(_json(asdict(table)).encode()).hexdigest()


class Engine:
    """One owner/process per data directory. Not a multi-tenant public service."""

    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.originals = self.directory / "originals"
        self.originals.mkdir(exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.db = duckdb.connect(str(self.directory / "engine.duckdb"))
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS datasets (
              id VARCHAR PRIMARY KEY, filename VARCHAR, source_hash VARCHAR,
              table_name VARCHAR, current_version VARCHAR, import_options VARCHAR);
            CREATE TABLE IF NOT EXISTS versions (
              id VARCHAR PRIMARY KEY, dataset_id VARCHAR, parent_id VARCHAR,
              storage_table VARCHAR, metadata VARCHAR, digest VARCHAR, created_at VARCHAR);
            CREATE TABLE IF NOT EXISTS proposals (
              id VARCHAR PRIMARY KEY, dataset_id VARCHAR, base_version VARCHAR,
              steps VARCHAR, preview VARCHAR, result_digest VARCHAR, state VARCHAR);
            CREATE TABLE IF NOT EXISTS audit (
              event_id VARCHAR PRIMARY KEY, dataset_id VARCHAR, version_id VARCHAR,
              event VARCHAR, actor VARCHAR, recorded_at VARCHAR, details VARCHAR);
        """)

    def close(self):
        with self.lock:
            self.db.close()

    @contextmanager
    def _transaction(self):
        self.db.execute("BEGIN TRANSACTION")
        try:
            yield
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def _source_path(self, sha):
        if not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise EngineError("Invalid original file hash.")
        return self.originals / sha

    def _save_original(self, data, sha):
        path = self._source_path(sha)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
        except FileExistsError:
            if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                raise EngineError("Original-file integrity check failed.")
        else:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())

    def _event(self, dataset, version, event, actor, details):
        self.db.execute(
            "INSERT INTO audit VALUES (?,?,?,?,?,?,?)",
            [_id(), dataset, version, event, actor, _now(), _json(details)],
        )

    def _save_version(self, dataset, parent, table):
        version = _id()
        storage = "v_" + version  # identifiers are generated, never user SQL
        fields = ["_row_id", "_source_row"] + [c["id"] for c in table.columns]
        self.db.execute(
            f"CREATE TABLE {_quote(storage)} ("
            + ",".join(f"{_quote(c)} VARCHAR" for c in fields)
            + ")"
        )
        if table.rows:
            # Bulk load: row-by-row executemany was ~100x slower on large files. dtype=object keeps
            # every cell exactly as parsed (text or genuine null); nothing is coerced.
            import pandas as pd

            frame = pd.DataFrame(
                [[r[c] for c in fields] for r in table.rows], columns=fields, dtype=object
            )
            self.db.register("_bulk_rows", frame)
            try:
                self.db.execute(f"INSERT INTO {_quote(storage)} SELECT * FROM _bulk_rows")
            finally:
                self.db.unregister("_bulk_rows")
        metadata = asdict(table)
        del metadata["rows"]
        self.db.execute(
            "INSERT INTO versions VALUES (?,?,?,?,?,?,?)",
            [version, dataset, parent, storage, _json(metadata), _digest(table), _now()],
        )
        return version

    def ingest(
        self,
        data: bytes,
        filename: str,
        options: ImportOptions | None = None,
        require_rows: bool = False,
    ):
        if require_rows and not data.replace(b"\xef\xbb\xbf", b"").strip():
            _require_rows(None)  # nothing but whitespace: same plain refusal
        bundle = ingest_bytes(data, filename, options)
        if require_rows:
            _require_rows(bundle)
        with self.lock:
            self._save_original(data, bundle.sha256)
            ids = []
            with self._transaction():
                for table in bundle.tables:
                    dataset = _id()
                    version = self._save_version(dataset, None, table)
                    self.db.execute(
                        "INSERT INTO datasets VALUES (?,?,?,?,?,?)",
                        [
                            dataset,
                            bundle.filename,
                            bundle.sha256,
                            table.name,
                            version,
                            _json(bundle.options),
                        ],
                    )
                    self._event(
                        dataset,
                        version,
                        "ingest",
                        "user",
                        {
                            "source_sha256": bundle.sha256,
                            "options": bundle.options,
                            "interpretations": table.interpretations,
                            "row_count": len(table.rows),
                            "column_count": len(table.columns),
                        },
                    )
                    ids.append({"dataset_id": dataset, "version_id": version, "table": table.name})
            return {"filename": bundle.filename, "source_sha256": bundle.sha256, "datasets": ids}

    def purge_dataset(self, dataset):
        """Permanently delete a dataset: every version table, proposal and audit row.

        The original file is removed too unless another dataset was imported from the same
        bytes. This is the one operation that rewrites history, so it is only for a person
        deleting their own data. Returns False when the dataset is already gone.
        """
        with self.lock:
            row = self.db.execute(
                "SELECT source_hash FROM datasets WHERE id = ?", [dataset]
            ).fetchone()
            if row is None:
                return False
            tables = [
                r[0]
                for r in self.db.execute(
                    "SELECT storage_table FROM versions WHERE dataset_id = ?", [dataset]
                ).fetchall()
            ]
            with self._transaction():
                self._purge_rows(dataset)
                for table in tables:
                    if not re.fullmatch(r"v_[A-Za-z0-9_-]+", table or ""):
                        raise EngineError("Unexpected version table name.")
                    self.db.execute(f"DROP TABLE IF EXISTS {_quote(table)}")
                for name in ("versions", "proposals", "audit"):
                    self.db.execute(f"DELETE FROM {name} WHERE dataset_id = ?", [dataset])
                self.db.execute("DELETE FROM datasets WHERE id = ?", [dataset])
            shared = self.db.execute(
                "SELECT 1 FROM datasets WHERE source_hash = ? LIMIT 1", [row[0]]
            ).fetchone()
            if not shared and row[0]:
                original = self._source_path(row[0])
                if original.exists():
                    original.chmod(0o600)  # originals are read-only; Windows won't delete those
                    original.unlink()
            return True

    def _purge_rows(self, dataset):
        """Hook for subclasses that keep their own per-dataset rows (runs inside the purge)."""

    def _dataset(self, dataset):
        row = self.db.execute("SELECT * FROM datasets WHERE id = ?", [dataset]).fetchone()
        if row is None:
            raise EngineError("Dataset not found.")
        return dict(
            zip(
                [
                    "id",
                    "filename",
                    "source_hash",
                    "table_name",
                    "current_version",
                    "import_options",
                ],
                row,
            )
        )

    def _load(self, dataset, version=None):
        ds = self._dataset(dataset)
        version = version or ds["current_version"]
        v = self.db.execute(
            "SELECT storage_table,metadata,digest FROM versions WHERE id = ? AND dataset_id = ?",
            [version, dataset],
        ).fetchone()
        if v is None:
            raise EngineError("Version not found for this dataset.")
        cursor = self.db.execute(f"SELECT * FROM {_quote(v[0])} ORDER BY _row_id")
        fields = [d[0] for d in cursor.description]
        rows = [dict(zip(fields, row)) for row in cursor.fetchall()]
        t = RawTable(**json.loads(v[1]), rows=rows)
        if _digest(t) != v[2]:
            raise EngineError("Version integrity check failed.")
        return t, version

    def list_datasets(self):
        with self.lock:
            return [
                dict(zip(["dataset_id", "filename", "table", "version_id"], r))
                for r in self.db.execute(
                    "SELECT id,filename,table_name,current_version FROM datasets ORDER BY id"
                ).fetchall()
            ]

    def read_table(self, dataset, version=None):
        with self.lock:
            return self._load(dataset, version)[0]

    def report(self, dataset, version=None):
        with self.lock:
            table, version = self._load(dataset, version)
            ds = self._dataset(dataset)
            return {
                **profile(table),
                "dataset_id": dataset,
                "version_id": version,
                "source_sha256": ds["source_hash"],
                "lineage": {
                    "code": "analyst_engine.profiling.profile(table)",
                    "storage_sql": "SELECT * FROM " + _quote("v_" + version) + " ORDER BY _row_id",
                    "row_lookup": f"/api/datasets/{dataset}/rows?version={version}",
                    "original": f"/api/datasets/{dataset}/original",
                },
            }

    def rows(self, dataset, version=None, offset=0, limit=100, row_ids=None):
        if not 0 <= offset or not 1 <= limit <= 1000:
            raise EngineError("offset must be nonnegative and limit must be between 1 and 1000.")
        with self.lock:
            t, version = self._load(dataset, version)
            rows = t.rows
            if row_ids is not None:
                if not set(row_ids) <= {r["_row_id"] for r in rows}:
                    raise EngineError("Unknown row ID for this version.")
                rows = [r for r in rows if r["_row_id"] in set(row_ids)]
            return {
                "dataset_id": dataset,
                "version_id": version,
                "columns": t.columns,
                "total": len(rows),
                "offset": offset,
                "rows": rows[offset : offset + limit],
            }

    def propose(self, dataset, base_version, steps):
        with self.lock:
            ds = self._dataset(dataset)
            if ds["current_version"] != base_version:
                raise Conflict("Data changed since review. Review the current version first.")
            table, _ = self._load(dataset, base_version)
            result, preview = preview_steps(table, steps)
            proposal = _id()
            preview.update(
                {"proposal_id": proposal, "dataset_id": dataset, "base_version": base_version}
            )
            self.db.execute(
                "INSERT INTO proposals VALUES (?,?,?,?,?,?,?)",
                [
                    proposal,
                    dataset,
                    base_version,
                    _json(steps),
                    _json(preview),
                    _digest(result),
                    "pending",
                ],
            )
            return preview

    def _proposal(self, proposal):
        row = self.db.execute("SELECT * FROM proposals WHERE id = ?", [proposal]).fetchone()
        if row is None:
            raise EngineError("Proposal not found.")
        return dict(zip(["id", "dataset", "base", "steps", "preview", "digest", "state"], row))

    def proposal(self, proposal):
        with self.lock:
            p = self._proposal(proposal)
            return {**json.loads(p["preview"]), "state": p["state"]}

    def decide(self, proposal, decision, actor, *, confirmed=False):
        if decision not in ("apply", "reject", "pending_senior"):
            raise EngineError("Choose apply, reject or pending_senior.")
        if not isinstance(actor, str) or not actor.strip():
            raise EngineError("Record who made this decision.")
        if decision == "apply" and confirmed is not True:
            raise EngineError("Explicit confirmation of the preview is required.")
        with self.lock, self._transaction():
            p = self._proposal(proposal)
            if p["state"] not in ("pending", "pending_senior"):
                raise Conflict("This proposal already has a final decision.")
            ds = self._dataset(p["dataset"])
            if decision == "apply" and ds["current_version"] != p["base"]:
                raise Conflict("This preview is stale. Create and review a new proposal.")
            version = ds["current_version"]
            if decision == "apply":
                table, _ = self._load(p["dataset"], p["base"])
                result, preview = preview_steps(table, json.loads(p["steps"]))
                if _digest(result) != p["digest"]:
                    raise Conflict("The result differs from the approved preview. Nothing applied.")
                version = self._save_version(p["dataset"], p["base"], result)
                self.db.execute(
                    "UPDATE datasets SET current_version = ? WHERE id = ?", [version, p["dataset"]]
                )
                details = {
                    "proposal_id": proposal,
                    "base_version": p["base"],
                    "confirmed": True,
                    **preview,
                }
            else:
                details = {
                    "proposal_id": proposal,
                    "base_version": p["base"],
                    "steps": json.loads(p["steps"]),
                    "decision": decision,
                }
            self.db.execute("UPDATE proposals SET state = ? WHERE id = ?", [decision, proposal])
            self._event(p["dataset"], version, decision, actor.strip(), details)
            return {
                "dataset_id": p["dataset"],
                "version_id": version,
                "decision": decision,
                "stage": "preliminary_unverified",
            }

    def restore(self, dataset, target_version, base_version, actor, reason, *, confirmed=False):
        if (
            confirmed is not True
            or not isinstance(actor, str)
            or not actor.strip()
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            raise EngineError("Restoring needs explicit confirmation, actor and reason.")
        with self.lock, self._transaction():
            if self._dataset(dataset)["current_version"] != base_version:
                raise Conflict("Data changed since review. Review the current version first.")
            before, _ = self._load(dataset, base_version)
            target, _ = self._load(dataset, target_version)
            version = self._save_version(dataset, base_version, target)
            self.db.execute(
                "UPDATE datasets SET current_version = ? WHERE id = ?", [version, dataset]
            )
            self._event(
                dataset,
                version,
                "restore",
                actor,
                {
                    "reason": reason,
                    "confirmed": True,
                    "target_version": target_version,
                    "base_version": base_version,
                    "before": metrics(before),
                    "after": metrics(target),
                },
            )
            return {"dataset_id": dataset, "version_id": version, "restored_from": target_version}

    def history(self, dataset):
        with self.lock:
            self._dataset(dataset)
            return [
                {
                    "event_id": e,
                    "version_id": v,
                    "event": event,
                    "actor": actor,
                    "recorded_at": timestamp,
                    "details": json.loads(details),
                }
                for e, v, event, actor, timestamp, details in self.db.execute(
                    "SELECT event_id,version_id,event,actor,recorded_at,details FROM audit "
                    "WHERE dataset_id = ? ORDER BY recorded_at,event_id",
                    [dataset],
                ).fetchall()
            ]

    def original(self, dataset):
        with self.lock:
            ds = self._dataset(dataset)
            path = self._source_path(ds["source_hash"])
            if (
                not path.exists()
                or hashlib.sha256(path.read_bytes()).hexdigest() != ds["source_hash"]
            ):
                raise EngineError("Original-file integrity check failed.")
            return path, ds["filename"]
