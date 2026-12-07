"""Persistent findings and answers, layered on the unchanged Module 3 store."""

import json
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from uuid import uuid4

from .checks import DETECTOR_BUILD, CheckConfig, digest, run_checks
from .errors import Conflict, EngineError
from .store import Engine


def _now():
    return datetime.now(timezone.utc).isoformat()


class ReviewEngine(Engine):
    def __init__(self, directory):
        super().__init__(directory)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS finding_runs (
                id VARCHAR PRIMARY KEY, dataset_id VARCHAR, version_id VARCHAR,
                config_hash VARCHAR, schema_hash VARCHAR, payload VARCHAR, created_at VARCHAR);
            CREATE TABLE IF NOT EXISTS finding_answers (
                id VARCHAR PRIMARY KEY, run_id VARCHAR, finding_id VARCHAR, fingerprint VARCHAR,
                option_id VARCHAR, actor VARCHAR, recorded_at VARCHAR, parameters VARCHAR,
                note VARCHAR, proposal_id VARCHAR, reusable BOOLEAN, reused_from VARCHAR);
        """)

    def _purge_rows(self, dataset):
        super()._purge_rows(dataset)
        self.db.execute(
            "DELETE FROM finding_answers WHERE run_id IN "
            "(SELECT id FROM finding_runs WHERE dataset_id = ?)",
            [dataset],
        )
        self.db.execute("DELETE FROM finding_runs WHERE dataset_id = ?", [dataset])

    def _schema(self, table, config):
        return digest(
            {
                "columns": [(c["name"], c["position"]) for c in table.columns],
                "roles": config.roles,
                "date_formats": config.date_formats,
            }
        )

    def _fingerprint(self, schema, finding):
        return digest([schema, finding["check"], finding["affected_columns"], finding["pattern"]])

    def checks(self, dataset, config=None, version=None):
        config = config or CheckConfig()
        with self.lock:
            table, version = self._load(dataset, version)
            config.validate(table)
            config_hash = digest({"config": asdict(config), "detector_build": DETECTOR_BUILD})
            schema = self._schema(table, config)
            row = self.db.execute(
                "SELECT id FROM finding_runs WHERE dataset_id=? AND version_id=? AND config_hash=? ORDER BY created_at DESC LIMIT 1",
                [dataset, version, config_hash],
            ).fetchone()
            if row:
                return self.finding_run(row[0])
            # Detection is pure; only the metadata result is persisted here.
            result = run_checks(table, config)
            rid = uuid4().hex
            self.db.execute(
                "INSERT INTO finding_runs VALUES (?,?,?,?,?,?,?)",
                [rid, dataset, version, config_hash, schema, json.dumps(result), _now()],
            )
            return self.finding_run(rid)

    def _run(self, run):
        row = self.db.execute(
            "SELECT dataset_id,version_id,schema_hash,payload FROM finding_runs WHERE id=?", [run]
        ).fetchone()
        if row is None:
            raise EngineError("Finding run not found.")
        return row[0], row[1], row[2], json.loads(row[3])

    def _answers(self, run):
        rows = self.db.execute(
            "SELECT id,finding_id,option_id,actor,recorded_at,parameters,note,proposal_id,reusable,reused_from FROM finding_answers WHERE run_id=? ORDER BY recorded_at,id",
            [run],
        ).fetchall()
        return [
            dict(
                zip(
                    [
                        "id",
                        "finding_id",
                        "option_id",
                        "actor",
                        "recorded_at",
                        "parameters",
                        "note",
                        "proposal_id",
                        "reusable",
                        "reused_from",
                    ],
                    r,
                )
            )
            for r in rows
        ]

    def finding_run(self, run):
        with self.lock:
            dataset, version, schema, payload = self._run(run)
            latest = {a["finding_id"]: a for a in self._answers(run)}
            pending = []
            answered = []
            for finding in payload["all_findings"]:
                f = deepcopy(finding)
                f["fingerprint"] = self._fingerprint(schema, f)
                answer = latest.get(f["id"])
                if answer:
                    answer["parameters"] = json.loads(answer["parameters"])
                    f["answer"] = answer
                    f["state"] = (
                        "pending_senior" if answer["option_id"] == "ask_senior" else "answered"
                    )
                    if answer["proposal_id"]:
                        p = self._proposal(answer["proposal_id"])
                        f["proposal_state"] = p["state"]
                        if p["state"] in ("pending", "pending_senior"):
                            f["state"] = "pending_approval"
                        elif p["state"] == "reject":
                            f["state"] = "open_rejected_proposal"
                else:
                    donor = self.db.execute(
                        "SELECT id,option_id,actor,recorded_at FROM finding_answers WHERE fingerprint=? AND reusable=true AND option_id != ? AND run_id != ? ORDER BY recorded_at DESC,id DESC LIMIT 1",
                        [f["fingerprint"], "ask_senior", run],
                    ).fetchone()
                    if donor and donor[1] in {o["id"] for o in f["answer_options"]}:
                        f["reused_answer"] = {
                            "answer_id": donor[0],
                            "option_id": donor[1],
                            "actor": donor[2],
                            "recorded_at": donor[3],
                            "notice": "Stored answer reused as a suggestion for this schema and pattern. Confirm it for this file; no data changed.",
                        }
                        f["state"] = "reused_pending_confirmation"
                (answered if f["state"] == "answered" else pending).append(f)
            cap = payload["config"]["question_cap"]
            return {
                **{k: v for k, v in payload.items() if k not in ("findings", "all_findings")},
                "run_id": run,
                "dataset_id": dataset,
                "version_id": version,
                "findings": pending[:cap],
                "answered_findings": answered,
                "held_back_count": max(0, len(pending) - cap),
                "open_findings": len(pending),
                "pending": bool(pending),
                "stage": "preliminary_pending" if pending else "preliminary_answered",
                "analysis_enabled": False,
                "stale": self._dataset(dataset)["current_version"] != version,
                "answer_history": [
                    {**a, "parameters": json.loads(a["parameters"])} for a in self._answers(run)
                ],
            }

    def record_answer(
        self, dataset, run, finding_id, option_id, actor, parameters=None, note="", reusable=True
    ):
        if not isinstance(actor, str) or not actor.strip():
            raise EngineError("Record the reviewer name.")
        if (
            not isinstance(note, str)
            or not isinstance(parameters or {}, dict)
            or type(reusable) is not bool
        ):
            raise EngineError("Invalid answer note, parameters or reuse flag.")
        parameters = parameters or {}
        with self.lock, self._transaction():
            owner, version, schema, payload = self._run(run)
            if owner != dataset:
                raise EngineError("Finding run belongs to a different dataset.")
            if self._dataset(dataset)["current_version"] != version:
                raise Conflict("This finding is stale. Run checks on the current version first.")
            f = next((f for f in payload["all_findings"] if f["id"] == finding_id), None)
            if f is None:
                raise EngineError("Finding not found in this run.")
            option = next((o for o in f["answer_options"] if o["id"] == option_id), None)
            if option is None:
                raise EngineError("Choose a listed answer option.")
            if set(parameters) - set(option["requires"]):
                raise EngineError("This option does not accept these answer parameters.")
            if any(k not in parameters for k in option["requires"]):
                raise EngineError(
                    "This answer needs source-confirmed parameters: "
                    + ", ".join(option["requires"])
                )
            steps = deepcopy(option["candidate_steps"])
            if "steps" in option["requires"]:
                steps = deepcopy(parameters["steps"])
                if not isinstance(steps, list) or not steps:
                    raise EngineError("Supply concrete source-confirmed cleaning steps.")
                for step in steps:
                    if (
                        not isinstance(step, dict)
                        or not isinstance(step.get("row_ids"), list)
                        or not all(isinstance(r, str) for r in step["row_ids"])
                        or not set(step["row_ids"]) <= set(f["row_ids"])
                    ):
                        raise EngineError(
                            "Source corrections must explicitly target rows in this finding."
                        )
                    if (
                        step.get("column") is not None
                        and step["column"] not in f["affected_columns"]
                    ):
                        raise EngineError("Source corrections must target an affected column.")
            if "candidate_index" in option["requires"]:
                index = parameters["candidate_index"]
                candidates = f["evidence"]["candidates"]
                if type(index) is not int or not 0 <= index < len(candidates):
                    raise EngineError("Choose an existing reconciliation candidate index.")
                steps = deepcopy(candidates[index]["candidate_steps"])
            for step in steps:
                step["reason"] = (
                    f"Reviewer {actor.strip()} answered {option_id}: {f['question']}"
                    + (f" Source note: {note}" if note else "")
                )
            # Make the concrete preview through the existing flow, without applying it.
            proposal = self.propose(dataset, version, steps) if steps else None
            prior = next(
                (a for a in reversed(self._answers(run)) if a["finding_id"] == finding_id), None
            )
            if prior and prior["proposal_id"]:
                state = self._proposal(prior["proposal_id"])["state"]
                if state in ("pending", "pending_senior"):
                    self.db.execute(
                        "UPDATE proposals SET state='reject' WHERE id=?", [prior["proposal_id"]]
                    )
                    self._event(
                        dataset,
                        version,
                        "answer_superseded",
                        actor,
                        {"proposal_id": prior["proposal_id"], "finding_id": finding_id},
                    )
            fingerprint = self._fingerprint(schema, f)
            donor = self.db.execute(
                "SELECT id FROM finding_answers WHERE fingerprint=? AND reusable=true AND option_id=? AND run_id != ? ORDER BY recorded_at DESC,id DESC LIMIT 1",
                [fingerprint, option_id, run],
            ).fetchone()
            answer_id = uuid4().hex
            timestamp = _now()
            can_reuse = reusable and not option["requires"] and option_id != "ask_senior"
            self.db.execute(
                "INSERT INTO finding_answers VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    answer_id,
                    run,
                    finding_id,
                    fingerprint,
                    option_id,
                    actor.strip(),
                    timestamp,
                    json.dumps(parameters),
                    note,
                    proposal["proposal_id"] if proposal else None,
                    can_reuse,
                    donor[0] if donor else None,
                ],
            )
            self._event(
                dataset,
                version,
                "finding_answer",
                actor.strip(),
                {
                    "answer_id": answer_id,
                    "finding_id": finding_id,
                    "run_id": run,
                    "option_id": option_id,
                    "recorded_at": timestamp,
                    "proposal_id": proposal["proposal_id"] if proposal else None,
                },
            )
            return {
                "answer_id": answer_id,
                "recorded_at": timestamp,
                "proposal": proposal,
                "data_changes": 0,
                "status": "pending_senior"
                if option_id == "ask_senior"
                else "pending_approval"
                if proposal
                else "answered",
                "review": self.finding_run(run),
            }

    def review_status(self, dataset, version=None):
        with self.lock:
            version = version or self._dataset(dataset)["current_version"]
            run = self.db.execute(
                "SELECT id FROM finding_runs WHERE dataset_id=? AND version_id=? ORDER BY created_at DESC LIMIT 1",
                [dataset, version],
            ).fetchone()
            if not run:
                return {"status": "not_checked", "pending": True, "analysis_enabled": False}
            result = self.finding_run(run[0])
            return {
                "status": result["stage"],
                "pending": result["pending"],
                "run_id": run[0],
                "open_findings": result["open_findings"],
                "held_back_count": result["held_back_count"],
                "analysis_enabled": False,
            }

    def report(self, dataset, version=None):
        result = super().report(dataset, version)
        result["automated_review"] = self.review_status(dataset, result["version_id"])
        result["dependent_result_status"] = (
            "pending" if result["automated_review"]["pending"] else "preliminary_reviewed"
        )
        return result
