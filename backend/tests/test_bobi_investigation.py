from types import SimpleNamespace

from analyst_engine.analysis import AnalysisEngine
from analyst_engine.ingestion import ImportOptions
from analyst_engine.consult import service
from bobi_investigation import process
from test_consult import orders_csv
from test_module7 import proposals, sentence, FakeProvider


def test_compare(tmp_path):
    engine=AnalysisEngine(tmp_path/"data")
    try:
        data=engine.ingest(orders_csv(), "orders.csv",ImportOptions(header=True))["datasets"][0]
        key=engine.create_project("Sales",{"data":data["dataset_id"]},"Alice")["id"]
        suggested=service.suggest_setup(engine,key)["tables"][0]["suggested"]
        service.confirm_setup(engine,key,"Alice",True,{"currency":"USD"},{"table":"data",**suggested},True)
        service.run_briefing(engine,key,"Alice")
        project={}
        ws=SimpleNamespace(engine=engine,store=SimpleNamespace(save=lambda p:None))
        def run(action,**kwargs):
            return process(ws,project,key,"Alice",action,kwargs,"",lambda:FakeProvider([reply]))
        p=run("prepare")["proposal"]
        assert p["sql"]
        r=run("begin",id=p["id"])
        assert r["details"]["stage"]=="define"
        r=run("advance",id=r["record"],stage="define")
        assert r["details"]["stage"] in ("decompose","noise_pause")
        for _ in range(12):
            stage=r["details"]["stage"]
            if stage=="completed":
                break
            reply={}
            if stage=="hypotheses":
                reply=proposals(r["details"],"sales")
            if stage=="present":
                ranked=r["details"]["step_results"]["hypotheses"]["ranked"]
                reply={"sentences":[sentence(ranked[0]["id"])] if ranked else []}
            r=run("advance",id=r["record"],stage=stage,acknowledge=True,override=True)
        assert r["details"]["stage"]=="completed"
        replay=run("replay",id=r["record"])
        assert replay["record"]==r["record"] and replay["replay"]["identical"]
    finally:
        engine.close()
