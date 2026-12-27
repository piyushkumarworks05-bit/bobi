"""Build a native comparison from the reviewed briefing, then step through the investigation."""
from datetime import date,timedelta
import json
from analyst_engine.analysis.broad_service import SHELLS
from analyst_engine.errors import EngineError
from analyst_engine.consult import service
from analyst_engine.product.service import ApiFailure
from bobi_windows_sql import execute_approved


class Comparison:
    name, model = "local", "approved-comparison"

    def __init__(self,plan,queries=None):
        self.plan,self.queries=plan,queries

    def complete(self,messages,schema):
        if self.queries is None:
            return json.dumps(self.plan)
        if self.queries:
            queries,self.queries=self.queries,[]
            return json.dumps({"queries":[{"key":q["key"],"language":"sql","code":q["sql"]} for q in queries]})
        text=SHELLS["comparison"]
        refs=[]
        for field in ("value_a","value_b","absolute_change","percentage_change"):
            refs.append("result.0."+field)
            text=text.replace("{fact}","{{"+refs[-1]+"}}",1)
        return json.dumps({"claims":[{"label":"FACT","text":text,"references":refs}]})


def prepare(engine,key,actor):
    b=service.latest_briefing(engine,key)
    if not b.get("change") or b["verification"]["status"]!="VERIFIED":
        raise EngineError("Run a verified briefing with two complete periods first.")
    saved=service.suggest_setup(engine,key)["saved"]
    m=saved["mapping"]
    if not m.get("date") or m.get("links"):
        raise EngineError("Use a dated single-table briefing for comparison.")
    def metric(column):
        spec={"name":"Sum of "+saved["columns"][column],"table":"data","column":column,
              "definition":"Sum of reviewed rows, using source units.","owner":actor}
        record=engine.propose_definition(key,spec,actor)
        return engine.confirm_definition(record["id"],actor,True)["id"]
    target=metric(m["measure"])
    qty=metric(m["quantity"]) if m.get("quantity") else None
    periods=[]
    for side in ("previous","current"):
        p=b["change"][side]
        periods.append({"label":side.title(),"start":p["start"],
                        "end":str(date.fromisoformat(p["end"])+timedelta(days=1))})
    spec={"owner":actor,"name":"Briefing comparison","operation":"comparison","metric_ids":[target],
          "date_column":"data."+m["date"],"timezone":"UTC","reference_date":str(date.today()),
          "date_format":{"iso":"ISO","mdy":"MM/DD/YYYY","dmy":"DD/MM/YYYY"}.get(m["date_format"],"ISO"),
          "event_policy":"Source date as recorded","units_statement":"Source units, no conversion",
          "periods":periods}
    proposal=engine.propose_broad_definition(key,spec,actor)
    definition=engine.confirm_definition(proposal["id"],actor,True)
    plan={"status":"ready","tables":["data"],"interpretation":"Compare the two reviewed periods.",
          "broad_definition_id":definition["id"],"broad_spec":definition["spec"],
          "periods_complete":definition["periods_complete"]}
    q=engine.ask(key,"Compare the two reviewed periods.",actor,Comparison(plan))
    if q["status"]!="awaiting_plan_approval":
        raise EngineError("The comparison requires further review.")
    return {"id":q["id"],"periods":periods,"metric":spec["name"],"source":b["measure"]["column"],
            "dimensions":["data."+x for x in m["dimensions"][:2]],"names":{"data."+x:saved["columns"][x] for x in m["dimensions"][:2]},"quantity":qty,
            "run":b["generated_at"],"sql":[x["sql"] for x in q["queries"]]}


def process(workspace,project,key,actor,action,config,message,provider):
    e=workspace.engine
    state=project.get("case",{})
    if action=="prepare":
        state={"proposal":prepare(e,key,actor)}
    elif action=="begin":
        proposal=state.get("proposal")
        if not proposal or config.get("id")!=proposal["id"] or proposal["run"]!=service.latest_briefing(e,key)["generated_at"]:
            raise ApiFailure(409,"Review the latest comparison first.")
        record=e._get(proposal["id"],"question")
        result=execute_approved(e,proposal["id"],actor,Comparison({},record["queries"]))
        if result["status"] not in ("verified","preliminary"):
            raise EngineError("Comparison failed its checks. Review data quality and periods.")
        product=config.get("product")
        if product and (product not in proposal["dimensions"] or not proposal["quantity"]):
            raise ApiFailure(422,"Choose a reviewed product and quantity.")
        plan={"dimensions":proposal["dimensions"],"quantity_metric":proposal["quantity"] if product else None,
              "product_dimension":product or None,
              "comparable":True,"pack":config.get("pack","general")}
        case=e.start_investigation(proposal["id"],plan,actor)
        state={"record":case["id"],"status":result["status"]}
    else:
        rid=state.get("record")
        if not rid or config.get("id")!=rid:
            raise ApiFailure(409,"Reload the investigation.")
        case=e.investigation(rid)
        import sys
        if sys.platform=="win32":
            from copy import copy
            e=copy(e)
            e.rerun=lambda question,user: execute_approved(e,question,user,None,replay=True)
        if action=="annotate":
            e.investigation_annotation(rid,config.get("annotation",{}),actor)
        elif action=="advance":
            if case["stage"]!=config.get("stage"):
                raise ApiFailure(409,"This step has changed. Reload and review it.")
            use_provider=case["stage"] in ("hypotheses","present")
            case=e.run_investigation_step(rid,case["stage"],actor,
                    acknowledge=config.get("acknowledge") is True,
                    override=config.get("override") is True,
                    provider=provider() if use_provider else None)
        elif action=="replay":
            case=e.replay_investigation(rid,actor)
            state["replay"]={"identical":case["identical_result"],"at":case["created_at"]}
        else:
            raise ApiFailure(422,"Unknown investigation action.")
    project["case"]=state
    workspace.store.save(project)
    return current(e,project)


def current(engine,project):
    state=project.get("case",{})
    if not state.get("record"):
        return state
    record=engine.investigation(state["record"])
    return {**state,"details":{k:record.get(k) for k in
            ("stage","stale","review_changed","step_results","plan","annotations","status","errors")}}
