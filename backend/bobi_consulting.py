"""Hosted BOBI adapter. Keep engine and product packages unchanged."""
from fastapi import Request, Response
from bobi_windows_sql import execute_approved
from bobi_sql import query
import bobi_studio
import bobi_performance
import bobi_sources
import bobi_reviews
import bobi_sql_assist
from bobi_reports import export, recommendations
from starlette.concurrency import run_in_threadpool

from analyst_engine.hosted import create_hosted_app
from analyst_engine.product.service import ProductService, owner_actor, ApiFailure
from analyst_engine.product.routes import _body, default_provider
from analyst_engine.product import ask
from analyst_engine.errors import EngineError, ClarificationRequired
from analyst_engine.ingestion import ImportOptions


def required(q):
    return q["severity"] == "high" or q["id"] == "q_status"


class Consulting(ProductService):
    header = None
    sheet = None

    def create(self, owner, name, business_type, goal):
        if not goal.strip():
            raise ApiFailure(422, "What decision should this analysis help you make?")
        return super().create(owner, name, business_type, goal)

    def _ingest(self, data, filename):
        try:
            options = ImportOptions(header=self.header, sheets=(self.sheet,) if self.sheet else None)
            result = self.engine.ingest(data, filename, options, require_rows=True)
        except ClarificationRequired as exc:
            if exc.details.get("question") == "header":
                raise ApiFailure(422, "Choose whether the first row contains column names.") from exc
            raise
        if len(result["datasets"]) > 1:
            # Hosted snapshots are committed only on successful writes.
            raise ApiFailure(422, "This workbook has multiple sheets. Enter the sheet name to analyse.")
        return result

    def _prepare(self,p):
        super()._prepare(p)
        bobi_performance.interview(self.engine.read_table(p['dataset_id'],p['working_version']),p)
        bobi_performance.configure_scope(p)

    def _ready(self,project_id,owner):
        p=super()._ready(project_id,owner)
        if p.get("performance_version") != p["verified_version"] or p.get("advisor_revision")!=1:
            table=self.engine.read_table(p["dataset_id"],p["verified_version"])
            info,dashboard,evidence=bobi_performance.review(table,p)
            old=p.get("evidence",{})
            for f in p.get("insights",{}).get("findings",[]):
                if f.get("label")=="correlation" and f["id"] in old:
                    info["findings"].append(f)
                    evidence[f["id"]]=old[f["id"]]
            evidence.update({q["id"]:old[q["id"]] for q in p["questions"] if q["id"] in old})
            p.update(advisor_revision=1,insights=info,dashboard=dashboard,evidence=evidence,performance_version=p["verified_version"])
        from bobi_decisions import refresh
        refresh(p)
        return p

    def questions(self, project_id, owner):
        result = super().questions(project_id, owner)
        for q in result["questions"]:
            q["required"] = required(q)
        return result

    def answer(self, project_id, owner, qid, option_id, apply_to_similar):
        p = self._get(project_id, owner)
        if option_id is None and any(q["id"] == qid and required(q) for q in p["questions"]):
            raise ApiFailure(422, "This choice affects the analysis. Select an answer.")
        answer = super().answer(project_id, owner, qid, option_id, apply_to_similar)
        return {**answer, "required": required(answer)}

    def confirm(self, project_id, owner):
        p = self._get(project_id, owner)
        self._needs_answers(p)
        for q in p["questions"]:
            if not q["answer"] or (required(q) and not q["answer"].get("option_id")):
                raise ApiFailure(422, "Review before confirming: " + q["title"])
        bobi_performance.configure_scope(p)
        self.store.save(p)
        result=super().confirm(project_id,owner)
        self.store.save(self._ready(project_id,owner))
        return result

    def dashboard(self, project_id, owner):
        p = self._ready(project_id,owner)
        table = self.engine.read_table(p["dataset_id"],p["verified_version"])
        return {**p["dashboard"], "version":p["verified_version"],
                "columns":[{"id":c["id"],"name":c["name"]} for c in table.columns],
                "views":p.get("views",{})}

    def insights(self, project_id, owner):
        p = self._ready(project_id, owner)
        skipped = [q["title"] for q in p["questions"] if (q.get("answer") or {}).get("skipped")]
        result = {**p["insights"], "objective": p.get("goal"), "skipped": skipped,
                "version": p["verified_version"], "source": p["filename"]}

        return {**result, "recommendations": recommendations(result)}

    def chat(self, project_id, owner, message, providers):
        p = self._ready(project_id, owner)
        if message.strip().startswith("/"):
            from bobi_decisions import command
            return ask.reply(command(self,p,owner,message))
        actor = owner_actor(owner)
        try:
            provider = providers()
            if getattr(provider, "key", "set") in (None, ""):
                return ask.reply(ask.ASK_OFF)
            project = ask.link(self.engine, p, actor)
            record = self.engine.ask(project, message, actor, provider)
        except EngineError as exc:
            return ask.failure(exc)
        p.pop("pending_plan", None)
        if record["status"] == "awaiting_plan_approval":
            plan = record["plan"]
            p["pending_plan"] = {"id": record["id"], "version": p["verified_version"]}
            description = "Proposed analysis: " + plan["interpretation"]
            if any(q["id"] == "q_status" and (q.get("answer") or {}).get("option_id") == "exclude"
                   for q in p["questions"]):
                description += ("\n\nConfirmed exclusions apply. " if p.get("uniform_scope") else
                                "\n\nLegacy analysis includes excluded statuses. ")
                description += "Check the plan filters before comparing totals."
            result = {**ask.reply(description),
                      "plan_id": record["id"], "plan": plan}
        else:
            result = ask.answer(self.engine, p, record)
        self.store.save(p)
        return result

    def decide_plan(self, project_id, owner, plan_id, approve, providers):
        p = self._ready(project_id, owner)
        if p.get("pending_plan") != {"id": plan_id, "version": p["verified_version"]}:
            raise ApiFailure(409, "This plan is no longer current. Ask again.")
        del p["pending_plan"]
        result = ask.reply("Plan dismissed. You can rephrase your question.")
        if approve:
            try:
                record = execute_approved(self.engine, plan_id, owner_actor(owner), providers())
                result = ask.answer(self.engine, p, record)
            except EngineError as exc:
                result = ask.failure(exc)
        self.store.save(p)
        return result


def adapt(handler):
    # Route dispatch runs inside hosted authentication, revision lock and storage.
    async def dispatch(scope, receive, send):
        request = Request(scope)
        base = request.state.workspace
        service = Consulting(base.engine, base.store)
        if request.url.path.endswith("/files"):
            service.header = {"yes": True, "no": False}.get(request.query_params.get("header"))
            service.sheet = request.query_params.get("sheet") or None
        request.state.workspace = service
        await handler(scope, receive, send)
    return dispatch


def _release_probe():
    # Transient Render verification. No uploaded data, raw responses or keys in logs.
    import httpx
    import json
    from analyst_engine.analysis.providers import _provider
    schema = {"type":"object","properties":{"total":{"type":"integer"}},
              "required":["total"],"additionalProperties":False}
    messages = [{"role":"system","content":"Return JSON with a single integer field total."},
                {"role":"user","content":"Two sales of 11 and 26. What is their combined sales total?"}]
    for name in ("gemini","groq","nvidia"):
        codes = []
        status = "unavailable"
        try:
            p = _provider(name)
            if not p.key:
                status = "missing"
            else:
                p.retries = 0
                p.output_limit = min(p.output_limit, 1024)
                with httpx.Client(event_hooks={"response":[lambda r: codes.append(r.status_code)]}) as client:
                    p.client = client
                    reply = p.complete(messages, schema)
                    status = "verified" if json.loads(reply)=={"total":37} else "incorrect"
        except Exception:
            if codes and codes[-1]==200:
                status = "invalid_response"
        print("BOBI_CHECK", name, codes[-1] if codes else 0, status, flush=True)


def create_app():
    app = create_hosted_app()
    import os, threading
    if os.environ.get("RENDER") and os.environ.get("RENDER_GIT_BRANCH")=="deploy/bobi-supabase":
        threading.Thread(target=_release_probe, daemon=True).start()

    @app.post("/api/v1/projects/{project_id}/decision")
    async def decision(project_id: str, request: Request):
        body = await _body(request, {"plan_id": ("text", True), "approve": ("bool", True)})
        owner = request.state.verified_owner
        providers = getattr(app.state, "analysis_provider_factory", None) or default_provider

        def run():
            with app.state.gate.slot(owner):
                return request.state.workspace.decide_plan(
                    project_id, owner, body["plan_id"], body["approve"], providers)
        return await run_in_threadpool(run)

    @app.api_route("/api/v1/projects/{project_id}/sql", methods=["GET", "POST"])
    async def sql(project_id: str, request: Request):
        service = request.state.workspace
        owner = request.state.verified_owner
        statement = lookup_id = ""
        if request.method == "POST":
            body = await _body(request, {"sql": ("text", True),"lookup":("text",False)})
            statement,lookup_id = body["sql"],body.get("lookup","")

        def run():
            with app.state.gate.slot(owner):
                project = service._ready(project_id, owner)
                table = service.engine.read_table(project["dataset_id"], project["verified_version"])
                lookup = None
                if lookup_id:
                    other = service._ready(lookup_id,owner)
                    lookup = service.engine.read_table(other["dataset_id"],other["verified_version"])
                result = query(table, statement, lookup)
                if statement:
                    history = project.get("sql_history", [])
                    project["sql_history"] = [statement, *[q for q in history if q != statement][:19]]
                    service.store.save(project)
                return {**result, "history":project.get("sql_history",[]), "saved":project.get("sql_saved",[])}

        return await run_in_threadpool(run)

    @app.post("/api/v1/projects/{project_id}/queries")
    async def queries(project_id: str, request: Request):
        body = await _body(request, {"sql":("text",True), "save":("bool",True)})
        service = request.state.workspace
        owner = request.state.verified_owner
        project = service._ready(project_id,owner)
        saved = [q for q in project.get("sql_saved",[]) if q != body["sql"]]
        if body["save"]:
            if len(saved) >= 20:
                raise ApiFailure(422,"Remove a saved query before adding another.")
            saved.insert(0,body["sql"])
        project["sql_saved"] = saved
        service.store.save(project)
        return {"saved":saved}

    @app.get("/api/v1/projects/{project_id}/report/{kind}")
    async def report(project_id: str, kind: str, request: Request):
        if kind not in {"pdf", "pptx"}:
            raise ApiFailure(404, "Unknown format.")
        service = request.state.workspace
        owner = request.state.verified_owner

        def render():
            with app.state.gate.slot(owner):
                import re
                data=service.insights(project_id,owner)
                project=service._ready(project_id,owner)
                key=project.get("analysis",{}).get("project")
                if key:
                    brief=bobi_studio.service.latest_briefing(service.engine,key,False)
                    data["projection"]=bobi_studio.forecast(brief)
                    data.setdefault("strategy",bobi_studio.strategy(brief))
                brand=request.query_params.get("brand","").strip()
                accent=request.query_params.get("accent","11695E")
                if not re.fullmatch("[0-9a-fA-F]{6}",accent) or len(brand)>32 or not (brand or "BOBI").isprintable():
                    raise ApiFailure(422,"Choose a short company name and a valid color.")
                return export({**data,"brand":brand,"accent":accent.upper()},service.dashboard(project_id,owner),kind)

        media = "application/pdf" if kind == "pdf" else "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        return Response(await run_in_threadpool(render), media_type=media,
                        headers={"Cache-Control":"private, no-store", "Content-Disposition":f'attachment; filename="BOBI-review.{kind}"'})

    bobi_studio.connect(app)
    bobi_sources.connect(app)
    bobi_reviews.connect(app)
    bobi_sql_assist.connect(app)
    for route in app.routes:
        if route.path.startswith("/api/v1/projects"):
            route.app = adapt(route.app)
    return app
