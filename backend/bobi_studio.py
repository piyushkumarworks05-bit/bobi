"""Owner-scoped bridge to native consulting services and saved analyses."""
from datetime import date
from bobi_workbook import workbook
from bobi_dashboard import view
import bobi_investigation
from math import isfinite
from statistics import mean
from fastapi import Request, Response
from pydantic import BaseModel, Field, ConfigDict
from starlette.concurrency import run_in_threadpool

from analyst_engine.consult import (service, report, review, investigate, patterns_service, relationships_service,
                                    experiment_service, converse_service)
from analyst_engine.errors import EngineError
from analyst_engine.product.service import ApiFailure, owner_actor
from analyst_engine.product import ask
from analyst_engine.analysis.providers import default_provider


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: bool = False
    version: str = Field(max_length=200)
    config: dict = Field(default_factory=dict)
    context: dict = Field(default_factory=dict)
    message: str = Field(default="", max_length=500)


def forecast(brief):
    """Choose a baseline on expanding history. Hold out the last three periods."""
    if brief.get("verification", {}).get("status") != "VERIFIED":
        return None
    periods = [x for x in brief.get("periods", []) if x["complete"]]
    if len(periods) < 12 or any((date.fromisoformat(b["start"]) - date.fromisoformat(a["end"])).days != 1
                                for a,b in zip(periods, periods[1:])):
        return None
    values = [float(x["total"]) for x in periods]
    if not all(map(isfinite, values)):
        return None
    models = {"Last period": lambda x: x[-1], "Trailing mean": lambda x: mean(x[-3:]),
              "Linear drift": lambda x: x[-1] + (x[-1] - x[0]) / (len(x)-1)}
    season = {"week":52, "month":12}.get(brief.get("granularity"))
    first = 4
    if season and len(values) >= 2*season+3:
        first = season
        models["Seasonal repeat"] = lambda x:x[-season]
    # Split training, calibration and evaluation in time order.
    split = len(values)-3
    calibration = min(24, (split-first)//2) if split-first >= 18 else 0
    train_end = split-calibration
    scores = {k:mean(abs(fn(values[:i])-values[i]) for i in range(max(first,train_end-24),train_end))
              for k,fn in models.items()}
    name=min(scores,key=scores.get)
    model=models[name]
    def predict(series,n,model=model):
        current=list(series)
        for _ in range(n):
            current.append(model(current))
        return current[-n:]
    holdout = [{"period":periods[i]["label"],"observed":values[i],"estimate":round(model(values[:i]),2)}
               for i in range(split,len(values))]
    mae = mean(abs(x["estimate"]-x["observed"]) for x in holdout)
    baseline_error=mean(abs(values[i]-values[i-1]) for i in range(split,len(values)))
    future,bands,validation=[],[],[]
    for h in range(1,13):
        origins=range(max(first,train_end-h-23),train_end-h+1)
        def error(fn,windows):
            return mean(abs(predict(values[:i],h,fn)[-1]-values[i+h-1]) for i in windows)
        selected=min(models,key=lambda k:error(models[k],origins)) if origins else "Last period"
        fn=models[selected]
        # Each test target is unseen at its origin. Never tune on the test outcomes.
        tests=range(max(train_end,split-h+1),len(values)-h+1)
        test=round(error(fn,tests),2) if tests else None
        naive=round(error(models["Last period"],tests),2) if tests else None
        status="Insufficient history" if not tests or not origins else (
            "Scenario only" if test>naive else "Limited test")
        validation.append(dict(h=h,method=selected,windows=len(origins),tested=len(tests),
                               error=test,naive=naive,status=status))
        v=round(predict(values,h,fn)[-1],2)
        future.append(v)
        residuals=sorted(abs(predict(values[:i],h,fn)[-1]-values[i+h-1])
                         for i in range(train_end,split-h+1))
        radius=residuals[(9*(len(residuals)+1)+9)//10-1] if len(residuals)>=9 else None
        bands.append(None if radius is None else [round(v-radius,2),round(v+radius,2)])
    name=validation[0]["method"]
    if mae>baseline_error:
        name += " (last value had lower test error, treat as a scenario)"
    if any(v["method"]!=validation[0]["method"] for v in validation):
        name += " (one step, model varies by horizon)"
    return {"validation":validation,"method":name,"backtest":holdout,"mae":round(mae,2),"baseline":future[:3],
            "horizon":future,"bands":bands,"through":periods[-1]["end"],"unit":brief.get("granularity")}


def strategy(brief):
    if brief.get("verification",{}).get("status") != "VERIFIED":
        return []
    metric = brief["measure"]["label"]
    change = brief.get("change")
    candidates = [(line,group["dimension"]) for group in (change or {}).get("by_segment",[])
                  for line in group["values"] if line.get("delta") is not None]
    focus = metric
    if candidates:
        row,dim = max(candidates,key=lambda pair:abs(float(pair[0]["delta"])))
        focus = f'{metric} for {dim} = {row["value"]} (observed change {row["delta"]})'
    option = next((o["text"] for f in brief["findings"] for o in f.get("options",[])),None)
    return [
        {"day":30,"text":f"Validate {focus} against the source records. Confirm the baseline and identify an owner."},
        {"day":60,"text":(option or f"Select one reversible change to test for {metric}.")
            + " Define a comparison group and record the cost before starting."},
        {"day":90,"text":f"Compare {metric} against the baseline and comparison group. Expand only if the improvement covers the cost."}
    ]


def connect(app):
    base = "/api/v1/projects/{project_id}/studio"

    @app.post(base + "/{action}")
    async def studio(project_id: str, action: str, body: Action, request: Request):
        workspace = request.state.workspace
        owner = request.state.verified_owner
        actor = owner_actor(owner)
        engine = workspace.engine

        def perform():
            if action in ("advance","replay","begin","prepare","annotate") and not body.confirmed:
                raise ApiFailure(422,"Confirm the investigation step.")
            project = workspace._ready(project_id, owner)
            version = project["verified_version"]
            if body.version != version:
                raise ApiFailure(409, "Data changed. Reload this project.")
            if action in ("chart","save-chart","remove-chart"):
                views = project.get("views",{})
                name = body.message.strip()
                if action!="chart" and (not name or len(name)>60 or not body.confirmed):
                    raise ApiFailure(422,"Confirm the view name.")
                if action=="remove-chart":
                    views.pop(name,None)
                    project["views"]=views
                    workspace.store.save(project)
                    return {"views":views}
                config={k:body.config.get(k,"") for k in ("group","measure","operation","date","start","end")}
                if not all(isinstance(v,str) and len(v)<=150 for v in config.values()):
                    raise ApiFailure(422,"Invalid chart selection.")
                result=view(workspace,project,{**config,"drill":body.config.get("drill",0)})
                if action=="save-chart":
                    if name not in views and len(views)>=12:
                        raise ApiFailure(422,"Remove a saved chart before adding another.")
                    views[name]=config
                    project["views"]=views
                    workspace.store.save(project)
                return {**result,"views":views}
            link = project.get("analysis") or {}
            if not link:
                native = engine.create_project(project["name"][:200], {"data":project["dataset_id"]}, actor)
                link = {"project":native["id"], "dataset_id":project["dataset_id"]}
                project["analysis"] = link
                workspace.store.save(project)
            key = link["project"]
            if action == "models" and body.confirmed:
                import bobi_models
                return bobi_models.run(workspace,project,owner,body.config)
            if action == "profile":
                return engine.report(project["dataset_id"],version)
            if action == "audit":
                return engine.history(project["dataset_id"])
            if action == "setup":
                setup = service.suggest_setup(engine,key)
                table = setup["tables"][0]
                mapping=project["insights"].get("mapping",{})
                table["customers"]=[c for c in table["customers"] if c["id"]==mapping.get("customer")]
                table["suggested"]["customer"]=table["customers"][0]["id"] if table["customers"] else None
                for m in table["measures"]:
                    if m["id"]==mapping.get("revenue"):
                        table["suggested"].update(measure=m["id"],measure_label=m["label"].lower())
                for d in table["dates"]:
                    if d["id"]==mapping.get("date"):
                        table["suggested"].update(date=d["id"],date_format=d["format_default"])
                if mapping.get("period_data"):
                    table["dates"]=[]
                    table["suggested"].update(date=None,date_format=None)
                    setup["note"]="Reporting periods detected. Use Insights for fiscal comparisons. Monthly and weekly breakdowns require transaction dates."
                if table["version"] != version:
                    raise ApiFailure(409, "The reviewed version is no longer current.")
                currency = ask.currency(project)
                return {"review":review.status(engine,key),"table":table, "note":setup["note"], "investigation":bobi_investigation.current(engine,project),
                        "columns":relationships_service.suggest(engine,key)["tables"][0]["columns"],
                        "context":{"business_name":project["name"][:80], "notes":project.get("goal","")[:500],
                                   "business_type":{"ecommerce":"ecommerce_retail","retail":"ecommerce_retail",
                                   "services":"services","saas":"subscription"}.get(project.get("business_type"),"other"),
                                   "currency":"" if currency=="NONE" else currency},
                        "saved":setup["saved"], "brief":service.latest_briefing(engine,key,False),
                        "messages":converse_service.history(engine,key)["messages"]}
            if not body.confirmed:
                raise ApiFailure(422, "Confirm your selections before running.")
            if action in ("prepare","begin","advance","replay","annotate"):
                provider=getattr(app.state,"analysis_provider_factory",None) or default_provider
                return bobi_investigation.process(workspace,project,key,actor,action,body.config,body.message,provider)
            if action == "brief":
                if body.config.get("date") and project["insights"].get("mapping",{}).get("period_data"):
                    raise ApiFailure(422,"Reporting periods cannot be used as transaction dates. Use the fiscal review in Insights.")
                if body.config.get("customer"):
                    candidates=service.suggest_setup(engine,key)["tables"][0]["customers"]
                    if body.config["customer"]!=project["insights"].get("mapping",{}).get("customer") or not any(c["id"]==body.config["customer"] for c in candidates):
                        raise ApiFailure(422,"Select a customer identifier or leave the field blank.")
                service.confirm_setup(engine,key,actor,True,body.context,{**body.config,"table":"data"},True)
                result = service.run_briefing(engine,key,actor)
                project.pop("invitation",None)
                project.pop("case",None)
                project["milestones"]=[]
                workspace.store.save(project)
                converse_service.clear(engine,key,actor)
                return result
            if action == "events":
                history=investigate.get_events(engine,key)["events"]
                if body.message.strip():
                    history.append({"date":body.config.get("when"),"label":body.message.strip()})
                    investigate.save_events(engine,key,actor,{"events":history})
                return investigate.investigate(engine,key)
            if action == "progress":
                current = service.latest_briefing(engine,key)
                if body.config.get("run") != current["generated_at"]:
                    raise ApiFailure(409,"Reload the latest briefing before tracking progress.")
                days=body.config.get("days")
                if not isinstance(days,list) or any(d not in (30,60,90) for d in days):
                    raise ApiFailure(422,"Unknown milestone.")
                project["milestones"]=days
                workspace.store.save(project)
                return {"days":days}
            if action == "patterns":
                return patterns_service.run(engine,key,actor)
            if action in relationships_service.MODES:
                return relationships_service.run(engine,key,actor,True,action,{**body.config,"table":"data"},True)
            if action == "funnel":
                return investigate.run_funnel(engine,key,actor,True,{**body.config,"table":"data"},True)
            if action == "experiment":
                return experiment_service.run(engine,key,actor,True,{**body.config,"table":"data"},True)
            if action == "chat" and body.message.strip():
                from bobi_performance import business_question
                converse_service.chat(engine,key,actor,business_question(body.message))
                return converse_service.history(engine,key)
            if action == "clear":
                return converse_service.clear(engine,key,actor)
            raise ApiFailure(422,"Choose an analysis or enter a question.")

        def run():
            with app.state.gate.slot(owner):
                try:
                    result = perform()
                    if action in ("setup","brief"):
                        result["forecast"] = forecast(result.get("brief",result))
                        saved_project=workspace._ready(project_id,owner)
                        result["strategy"]=saved_project["insights"].get("strategy") or strategy(result.get("brief",result))
                        result["days"]=workspace._ready(project_id,owner).get("milestones",[])
                    return result
                except EngineError as exc:
                    raise ApiFailure(422,str(exc)[:400]) from exc

        return await run_in_threadpool(run)

    @app.post(base + "/summary/chat")
    async def summary(project_id: str, body: Action, request: Request):
        workspace = request.state.workspace
        owner = request.state.verified_owner
        def render():
            with app.state.gate.slot(owner):
                project=workspace._ready(project_id,owner)
                key=(project.get("analysis") or {}).get("project")
                if not key or not body.confirmed or body.version!=project["verified_version"]:
                    raise ApiFailure(409,"Review the current briefing before requesting a summary.")
                try:
                    current=service.latest_briefing(workspace.engine,key)
                    if current["generated_at"]!=body.config.get("run"):
                        raise ApiFailure(409,"The briefing changed. Reload it before sharing.")
                    provider=getattr(app.state,"analysis_provider_factory",None) or default_provider
                    from bobi_advisor import GroundedSummary
                    latest=service.write_narrative(workspace.engine,key,owner_actor(owner),GroundedSummary(provider()))
                    return {"narrative":latest["narrative"]}
                except EngineError as exc:
                    raise ApiFailure(422,"Summary unavailable. Check the verified findings and provider availability.") from exc
        return await run_in_threadpool(render)

    @app.get(base + "/report/investigation/{kind}")
    async def investigation_report(project_id: str,kind: str,request: Request):
        from analyst_engine.presentation.routes import _presentation,powerpoint,pdf_report
        workspace=request.state.workspace
        owner=request.state.verified_owner
        def render():
            with app.state.gate.slot(owner):
                p=workspace._ready(project_id,owner)
                rid=p.get("case",{}).get("record")
                if not rid or kind not in ("pptx","pdf"):
                    raise ApiFailure(404,"Investigation unavailable.")
                try:
                    view=_presentation(workspace.engine,rid,"international",False,8)
                    return powerpoint(view) if kind=="pptx" else pdf_report(view)
                except EngineError as exc:
                    raise ApiFailure(422,str(exc)) from exc
        return Response(await run_in_threadpool(render),media_type="application/pdf" if kind=="pdf" else
                        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        headers={"Cache-Control":"private, no-store"})

    @app.get(base + "/report/xlsx")
    async def excel(project_id: str, request: Request):
        workspace = request.state.workspace
        owner = request.state.verified_owner
        def render():
            with app.state.gate.slot(owner):
                p = workspace._ready(project_id,owner)
                key = (p.get("analysis") or {}).get("project")
                b = service.latest_briefing(workspace.engine,key,False) if key else {}
                table = workspace.engine.read_table(p["dataset_id"],p["verified_version"])
                return workbook(p,table,b,forecast(b))
        return Response(await run_in_threadpool(render),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Cache-Control":"private, no-store"})

    @app.get(base + "/report/pdf")
    async def download(project_id: str, request: Request):
        workspace = request.state.workspace
        owner = request.state.verified_owner

        def render():
            with app.state.gate.slot(owner):
                p = workspace._ready(project_id,owner)
                key = (p.get("analysis") or {}).get("project")
                if not key:
                    raise ApiFailure(404,"Run a briefing first.")
                try:
                    return report.pdf_report(service.latest_briefing(workspace.engine,key))
                except EngineError as exc:
                    raise ApiFailure(422,str(exc)) from exc
        return Response(await run_in_threadpool(render), media_type="application/pdf",
                        headers={"Cache-Control":"private, no-store"})
