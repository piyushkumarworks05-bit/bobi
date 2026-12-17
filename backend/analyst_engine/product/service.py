"""The product flow over the engine: upload → safe fixes + questions → confirm → insights.

The engine keeps every version and the original file; this layer only decides which reviewed
steps to propose and records the user's answers. Nothing changes the data without either being
a safe fix (spaces, capitals) that the user can undo, or an answer the user gave.
"""

import threading

from ..checks import CheckConfig
from ..errors import ClarificationRequired, EngineError
from ..ingestion import ImportOptions
from . import ask
from . import formatting as fmt
from . import insights as insight_engine
from . import questions as qb

NOT_READY = "Your analysis isn't ready yet. Answer the open questions and confirm first."
STEP_LIMIT = 50


class ApiFailure(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


_locks = {}
_locks_guard = threading.Lock()


def project_lock(project_id):
    with _locks_guard:
        return _locks.setdefault(project_id, threading.Lock())


class ProductService:
    def __init__(self, engine, store):
        self.engine = engine
        self.store = store

    # ------------------------------------------------------------- projects

    def _get(self, project_id, owner):
        project = self.store.get(project_id, owner)
        if project is None:
            raise ApiFailure(404, "Project not found.")
        return project

    def create(self, owner, name, business_type, goal):
        project = self.store.create(
            owner, name=name, business_type=business_type, goal=goal, progress=0, message="",
            filename=None, rows=0,
        )
        return {"project_id": project["project_id"]}

    def list(self, owner):
        out = []
        for p in self.store.list(owner):
            open_q = sum(1 for q in p.get("questions", []) if not q["answer"]) if p["stage"] == "needs_answers" else 0
            out.append({
                "project_id": p["project_id"], "name": p["name"], "stage": p["stage"],
                "updated_at": p["updated_at"], "rows": p.get("rows", 0), "questions_open": open_q,
                "filename": p.get("filename") or "",
            })
        return {"projects": out}

    def delete(self, project_id, owner):
        """Delete a project for good: its file, every version, answers, insights and Ask history."""
        with project_lock(project_id):
            p = self._get(project_id, owner)
            analysis = (p.get("analysis") or {}).get("project")
            if analysis:
                self.engine.purge_project(analysis)
            ids = list(dict.fromkeys(p.get("dataset_ids") or [])) or [p.get("dataset_id")]
            for dataset in ids:
                if dataset:
                    self.engine.purge_dataset(dataset)
            self.store.delete(project_id, owner)
        with _locks_guard:
            _locks.pop(project_id, None)
        return {"deleted": True}

    def status(self, project_id, owner):
        p = self._get(project_id, owner)
        return {"stage": p["stage"], "progress": p.get("progress", 0), "message": p.get("message", ""),
                "log": p["log"], "error": p["error"]}

    def _say(self, p, stage, progress, message, log=True):
        p["stage"], p["progress"], p["message"] = stage, progress, message
        if log:
            p["log"].append(message)
        self.store.save(p)

    # --------------------------------------------------------------- upload

    def _ingest(self, data, filename):
        try:
            return self.engine.ingest(data, filename, ImportOptions(), require_rows=True)
        except ClarificationRequired as exc:
            # A first row of column names is the normal case; anything else needs the user.
            if exc.details.get("question") == "header":
                return self.engine.ingest(data, filename, ImportOptions(header=True), require_rows=True)
            raise

    def upload(self, project_id, owner, data, filename):
        with project_lock(project_id):
            p = self._get(project_id, owner)
            if p["stage"] not in ("empty", "failed"):
                raise ApiFailure(409, "This project already has a file. Start a new project for another file.")
            p.update(log=[], error=None, filename=filename)
            self._say(p, "checking", 10, f"Received {filename}")
            try:
                result = self._ingest(data, filename)
                dataset = result["datasets"][0]
                # Every table the file produced (one per sheet), so deleting removes them all.
                p["dataset_ids"] = [d["dataset_id"] for d in result["datasets"]]
                table = self.engine.read_table(dataset["dataset_id"], dataset["version_id"])
                p.update(dataset_id=dataset["dataset_id"], original_version=dataset["version_id"],
                         rows=len(table.rows), disabled_changes=[])
                self._say(p, "checking", 25,
                          f"Read {filename}: {fmt.count(len(table.rows))} rows, {fmt.count(len(table.columns))} columns")
                self._say(p, "checking", 35, "Checking spacing, labels, duplicates, blanks, units and dates")
                self._prepare(p)
            except EngineError as exc:
                p["error"] = f"I couldn't read this file: {_reason(exc)}"
                self._say(p, "failed", 5, p["error"], log=False)
                return {"file_id": p.get("dataset_id") or "", "status": "failed", "error": p["error"]}
            n = len(p["questions"])
            self._say(p, "needs_answers", 60, f"I need you to confirm {fmt.count(n)} thing(s) before analysing"
                      if n else "Nothing needs your answer. Confirm to start the analysis")
            return {"file_id": p["dataset_id"], "status": "needs_answers"}

    def _prepare(self, p):
        """Safe fixes on the original version, then checks and questions on the result."""
        dataset = p["dataset_id"]
        original = self.engine.read_table(dataset, p["original_version"])
        disabled = set(p.get("disabled_changes", []))
        fixes = qb.auto_fixes(original, disabled)
        current = self.engine._dataset(dataset)["current_version"]
        if fixes:
            for chunk in _chunks([s for _, s in fixes]):
                preview = self.engine.propose(dataset, current, chunk)
                current = self.engine.decide(preview["proposal_id"], "apply", "bobi:safe-fix", confirmed=True)[
                    "version_id"]
        table = self.engine.read_table(dataset, current)
        run = self.engine.checks(dataset, CheckConfig(question_cap=1000), current)
        questions, notes = qb.build(table, run, disabled_changes=disabled)
        previous = {q["id"]: q["answer"] for q in p.get("questions", [])}
        for q in questions:
            q["answer"] = previous.get(q["id"])
        p["questions"] = questions
        p["changes"] = [c for c, _ in fixes] + notes
        p["working_version"] = current

    # ------------------------------------------------------------ questions

    def _needs_answers(self, p):
        if p["stage"] != "needs_answers":
            raise ApiFailure(409, "These questions are already confirmed." if p["stage"] == "ready"
                             else "There are no questions to answer yet.")

    def questions(self, project_id, owner):
        p = self._get(project_id, owner)
        qs = p.get("questions", [])
        return {"total": len(qs), "answered": sum(1 for q in qs if q["answer"]),
                "questions": [qb.public(q, qs) for q in qs]}

    def answer(self, project_id, owner, qid, option_id, apply_to_similar):
        with project_lock(project_id):
            p = self._get(project_id, owner)
            self._needs_answers(p)
            qs = p["questions"]
            q = next((x for x in qs if x["id"] == qid), None)
            if q is None:
                raise ApiFailure(404, "Question not found.")
            if option_id is not None and option_id not in {o["id"] for o in q["options"]}:
                raise ApiFailure(422, "That answer isn't one of the options.")
            similar = [x for x in qs if x is not q and x["similar_key"] == q["similar_key"] and not x["answer"]]
            q["answer"] = {"option_id": option_id, "skipped": option_id is None,
                           "via_similar": bool(apply_to_similar and option_id is not None and similar)}
            if apply_to_similar and option_id is not None:
                for x in similar:
                    if option_id in {o["id"] for o in x["options"]}:
                        x["answer"] = {"option_id": option_id, "skipped": False, "via_similar": True}
            self.store.save(p)
            return qb.public(q, qs)

    # -------------------------------------------------------------- changes

    def changes(self, project_id, owner):
        p = self._get(project_id, owner)
        return {"changes": [_change(c) for c in p.get("changes", [])]}

    def undo(self, project_id, owner, change_id):
        with project_lock(project_id):
            p = self._get(project_id, owner)
            if p["stage"] != "needs_answers":
                raise ApiFailure(409, "Changes can't be undone after you confirm." if p["stage"] in
                                 ("applying", "analysing", "ready") else "There are no changes to undo yet.")
            change = next((c for c in p.get("changes", []) if c["id"] == change_id), None)
            if change is None or not change["undoable"]:
                raise ApiFailure(409, "This change can't be undone.")
            dataset = p["dataset_id"]
            current = self.engine._dataset(dataset)["current_version"]
            self.engine.restore(dataset, p["original_version"], current, owner_actor(owner),
                                f"Undo: {change['text']}", confirmed=True)
            p["disabled_changes"] = sorted(set(p.get("disabled_changes", [])) | {change_id})
            self._prepare(p)
            n = len(p["questions"])
            p["message"] = f"I need you to confirm {fmt.count(n)} thing(s) before analysing"
            p["log"].append(f"Undid: {change['text']}")
            self.store.save(p)
            return {"changes": [_change(c) for c in p["changes"]]}

    # -------------------------------------------------------------- confirm

    def confirm(self, project_id, owner):
        with project_lock(project_id):
            p = self._get(project_id, owner)
            self._needs_answers(p)
            self._say(p, "applying", 75, "Applying your answers")
            chosen = {}
            steps, drops = [], []
            for q in p["questions"]:
                option_id = (q["answer"] or {}).get("option_id")
                chosen[q["id"]] = option_id
                option = next((o for o in q["options"] if o["id"] == option_id), None)
                for step in (option or {}).get("steps", []):
                    step = dict(step)
                    if not str(step.get("reason") or "").strip():
                        step["reason"] = f"You answered '{option['label']}' to: {q['title']}"
                    (drops if step["op"] == "drop_rows" else steps).append(step)
            corrections = sum(1 for q in p["questions"] if any(
                o["steps"] for o in q["options"] if o["id"] == chosen[q["id"]]))
            dataset = p["dataset_id"]
            current = self.engine._dataset(dataset)["current_version"]
            if drops:
                ids = list(dict.fromkeys(r for s in drops for r in s["row_ids"]))
                steps.append({"op": "drop_rows", "row_ids": ids, "args": {},
                              "reason": "You confirmed these rows should be removed."})
            try:
                for chunk in _chunks(steps):
                    preview = self.engine.propose(dataset, current, chunk)
                    current = self.engine.decide(preview["proposal_id"], "apply", owner_actor(owner),
                                                 confirmed=True)["version_id"]
            except EngineError as exc:
                p["error"] = f"I couldn't apply your answers: {_sentence(str(exc))}"
                self._say(p, "needs_answers", 60, p["error"])
                raise ApiFailure(422, p["error"]) from exc
            with self.engine.lock:
                self.engine._event(dataset, current, "product_confirm", owner_actor(owner),
                                   {"answers": chosen, "disabled_changes": p.get("disabled_changes", [])})
            p["verified_version"] = current
            p["log"].append(f"Applied {fmt.count(corrections)} correction(s) you confirmed")
            self._say(p, "analysing", 90, "Your data is verified. A new version was saved; the original is untouched")
            table = self.engine.read_table(dataset, current)
            currency = chosen.get("q_currency") or "NONE"
            exclude = chosen.get("q_status") == "exclude"
            insights, dashboard, evidence = insight_engine.compute(
                table, project_id, currency=currency, exclude_status=exclude)
            for q in p["questions"]:
                if q["row_ids"]:
                    live = {r["_row_id"]: r for r in table.rows}
                    rows = [live[r] for r in q["row_ids"] if r in live]
                    names = [c["name"] for c in table.columns]
                    evidence[q["id"]] = {
                        "columns": names,
                        "rows": [[("" if r[c["id"]] is None else str(r[c["id"]])) for c in table.columns]
                                 for r in rows[: insight_engine.EVIDENCE_ROWS]],
                        "note": f"Rows behind: {q['title']}" + (" (first 50 shown)" if len(rows) > 50 else ""),
                    }
            p.update(insights=insights, dashboard=dashboard, evidence=evidence, error=None,
                     rows=len(table.rows))
            self._say(p, "ready", 100, "Analysis complete")
            return {"status": "ready"}

    # -------------------------------------------------------------- results

    def _ready(self, project_id, owner):
        p = self._get(project_id, owner)
        if p["stage"] != "ready":
            raise ApiFailure(409, NOT_READY)
        return p

    def insights(self, project_id, owner):
        return self._ready(project_id, owner)["insights"]

    def dashboard(self, project_id, owner):
        return self._ready(project_id, owner)["dashboard"]

    def evidence(self, project_id, owner, item):
        p = self._ready(project_id, owner)
        if item not in p["evidence"]:
            raise ApiFailure(404, "There is no evidence with that name.")
        return p["evidence"][item]

    # ------------------------------------------------------------------ ask

    def suggestions(self, project_id, owner):
        with project_lock(project_id):
            p = self._ready(project_id, owner)
            fresh = "ask_suggestions" not in p
            found = ask.suggestions(self.engine, p)
            if fresh:
                self.store.save(p)
            return {"suggestions": found}

    def chat(self, project_id, owner, message, providers):
        """Answer one question through the engine's checked question path (see ask.py)."""
        with project_lock(project_id):
            p = self._ready(project_id, owner)
            from .. import provider_check
            if message == "Check AI connections once" and provider_check.allowed(project_id):
                return ask.reply(provider_check.run())
            try:
                provider = providers()
            except EngineError as exc:
                return ask.failure(exc)
            if getattr(provider, "key", "set") in (None, ""):
                return ask.reply(ask.ASK_OFF)
            actor = owner_actor(owner)
            try:
                project = ask.link(self.engine, p, actor)
            except EngineError as exc:
                self.store.save(p)
                raise ApiFailure(422, f"{ask.SET_UP_FAILED}: {_sentence(str(exc))}") from exc
            self.store.save(p)
            try:
                record = self.engine.ask(project, message, actor, provider)
                if record["status"] == "awaiting_plan_approval":
                    record = self.engine.execute(record["id"], actor, True, providers())
            except EngineError as exc:
                return ask.failure(exc)
            result = ask.answer(self.engine, p, record)
            if result["text"] == ask.UNREACHABLE and provider_check.allowed(project_id):
                import re
                code = re.search(r"HTTP [0-9]{3}|timeout|rate limited|network|timed out", str(record.get("error")))
                result["text"] += " " + provider.name + " " + (code.group() if code else "unknown")
            self.store.save(p)
            return result


def owner_actor(owner):
    return f"user:{owner}"


def _change(c):
    return {"id": c["id"], "text": c["text"], "undoable": c["undoable"]}


def _chunks(steps):
    return [steps[i : i + STEP_LIMIT] for i in range(0, len(steps), STEP_LIMIT)]


SIZE_LIMITS = ("Cell limit exceeded", "Row limit exceeded", "Column limit exceeded")
TOO_BIG = ("it has more rows or columns than I can analyse at once. "
           "Upload a smaller file, or remove columns you don't need.")


def _reason(exc):
    """The engine's limit messages are written for whoever runs the server; say it plainly."""
    text = str(exc).strip()
    return TOO_BIG if text.startswith(SIZE_LIMITS) else _sentence(text)


def _sentence(text):
    text = text.strip()
    return text[:1].lower() + text[1:] if text[:2] != text[:2].upper() else text
