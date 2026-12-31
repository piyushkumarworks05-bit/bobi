import json
import uuid

import httpx
from fastapi.testclient import TestClient

from bobi_consulting import create_app
from test_product_ask import Scripted, SMALL


def test_decisions(monkeypatch):
    orders = SMALL + (b"A9,2026-03-21,c7,Email,100,Delivered\n"
                      b"A10,2026-03-22,c8,Organic,100,Delivered\n")
    orders += b"".join(f"A{i},2026-03-23,c{i},Email,{i},Delivered\n".encode() for i in range(11,23))
    for key, value in dict(SUPABASE_URL="https://example.invalid", SUPABASE_PUBLISHABLE_KEY="sb_publishable_test",
                           WORKSPACE_SECRET="x"*32, ANALYST_CORS_ORIGINS="https://example.org").items():
        monkeypatch.setenv(key, value)
    owners = {k: str(uuid.uuid4()) for k in ("a", "b")}
    rows = {}

    def handle(req):
        who = owners[req.headers["authorization"].split()[1]]
        if req.url.path == "/auth/v1/user":
            return httpx.Response(200, json={"id": who, "email_confirmed_at": "now"})
        if req.method == "GET":
            return httpx.Response(200, json=[rows[who]] if who in rows else [])
        rows[who] = json.loads(req.content)
        return httpx.Response(200, json=[rows[who]])

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    app = create_app()
    provider = Scripted()
    app.state.analysis_provider_factory = lambda: provider
    base = "/api/v1/projects"
    with TestClient(app, headers={"Authorization": "Bearer a"}) as c:
        assert c.post(base, json={"name": "Sales"}).status_code == 422
        assert c.get(base+"/sources/catalog").json()["sources"] == []
        sid = base+"/"+c.post(base,json={"name":"Import","goal":"Trend"}).json()["project_id"]
        assert c.post(sid+"/source",json={"source":"unauthorized"}).status_code==404
        monkeypatch.setattr("bobi_sources.remote.fetch",lambda *args,**kwargs:(orders,"sales.csv"))
        assert c.post(sid+"/source",json={"url":"https://example.org/sales.csv","header":"yes","monitor":True}).json()["status"]=="needs_answers"
        assert c.get(base+"/monitor/status/all").json()["items"]
        assert c.post(sid+"/monitor",json={"action":"stop"}).is_success
        assert not c.get(base+"/monitor/status/all").json()["items"]
        assert c.delete(sid).is_success
        p = base + "/" + c.post(base, json={"name": "Sales", "goal": "Compare channels"}).json()["project_id"]
        assert c.post(p+"/files", files={"file": ("orders.csv", orders)}).status_code == 422
        assert c.get(p+"/status").json()["stage"] == "empty"
        assert c.post(p+"/files?header=yes", files={"file": ("orders.csv", orders)}).json()["status"] == "needs_answers"
        assert c.post(p+"/confirm").status_code == 422
        qs = c.get(p+"/questions").json()["questions"]
        assert any(q["required"] for q in qs)
        for q in qs:
            path = p+"/questions/"+q["id"]+"/answer"
            if q["required"]:
                assert c.post(path, json={"option_id": None}).status_code == 422
            # The large 450 sale is real and already in major currency units.
            options=[o["id"] for o in q["options"]]
            chosen="keep" if "keep" in options else options[0]
            assert c.post(path, json={"option_id":chosen if q["required"] else None}).is_success
        assert c.post(p+"/confirm").is_success
        assert c.get(p+"/insights").json()["objective"] == "Compare channels"

        overview=c.get(p+"/insights").json()
        assert overview["kpis"][0]["value"]=="2,048.00"
        assert any("status exclusions" in w for w in overview["warnings"])
        assert c.get(p+"/evidence/"+overview["findings"][0]["id"]).is_success
        endpoint = p + "/sql"
        class Writer:
            def complete(self,messages,schema):
                return json.dumps({"sql":"SELECT COUNT(*) FROM data","explanation":"Count all rows."})
        app.state.analysis_provider_factory=Writer
        draft=c.post(endpoint+"/chat",json={"question":"Count rows."})
        assert draft.is_success and draft.json()["plan"],draft.text
        assert c.get(endpoint).json()["history"]==[]
        app.state.analysis_provider_factory=lambda:provider
        assert "channel" in c.get(endpoint).json()["columns"]
        assert c.get(endpoint, headers={"Authorization":"Bearer b"}).status_code == 404
        for bad in ("DROP TABLE data", "SELECT * FROM sqlite_master", "SELECT load_extension('x')",
                    "SELECT 1; DELETE FROM data", "SELECT * FROM other"):
            assert c.post(endpoint, json={"sql": bad}).status_code == 422
        totals = c.post(endpoint, json={"sql": "SELECT channel, SUM(revenue) FROM data GROUP BY channel"})
        assert totals.is_success, totals.text
        assert {r[0]: float(r[1]) for r in totals.json()["rows"]} == {"Organic": 900, "Email": 1148}
        assert int(c.post(endpoint, json={"sql": "SELECT COUNT(*) FROM data"}).json()["rows"][0][0]) > 0
        from io import BytesIO
        from pypdf import PdfReader
        from pptx import Presentation
        for kind in ("pdf", "pptx"):
            url = p+"/report/"+kind
            assert c.get(url, headers={"Authorization":"Bearer b"}).status_code == 404
            response = c.get(url)
            assert response.is_success, response.text[:200]
            stream = BytesIO(response.content)
            if kind == "pdf":
                assert len(PdfReader(stream).pages) >= 3
            else:
                deck = Presentation(stream)
                assert "Compare channels" in deck.slides[0].shapes[-1].text
                assert any(shape.has_chart for slide in deck.slides for shape in slide.shapes)

        statement = "SELECT COUNT(*) FROM data"
        assert c.get(endpoint).json()["history"][0] == statement
        assert c.post(p+"/queries",json={"sql":statement,"save":True}).is_success
        assert c.get(endpoint).json()["saved"] == [statement]
        assert c.post(p+"/queries",json={"sql":statement,"save":False}).json()["saved"] == []
        version = c.get(p+"/insights").json()["version"]
        def studio(action, **fields):
            r = c.post(p+"/studio/"+action,json={"version":version,"confirmed":True,**fields})
            assert r.is_success,r.text[:500]
            return r.json()
        setup = studio("setup")
        ids = {col["name"]:col["id"] for col in setup["columns"]}
        chart = studio("save-chart",message="Revenue",config={"measure":ids["revenue"],"operation":"sum","group":ids["channel"]})
        assert chart["matched"]==20 and chart["chart"]["series"][0]["values"]==[1148,900]
        assert "Revenue" in c.get(p+"/dashboard").json()["views"]
        assert not studio("remove-chart",message="Revenue")["views"]
        assert studio("outliers",config={"columns":[ids["revenue"]]})["verification"]
        config = setup["table"]["suggested"]
        assert config["measure"]
        brief = studio("brief",config=config,context=setup["context"])
        assert brief["verification"]["status"] == "VERIFIED"
        assert studio("setup")["brief"]["generated_at"] == brief["generated_at"]
        assert [step["day"] for step in brief["strategy"]] == [30,60,90]
        studio("progress",config={"days":[30],"run":brief["generated_at"]})
        assert studio("setup")["days"] == [30]
        files=base+"/reviews/files/"
        other={"Authorization":"Bearer b"}
        invitation={"recipient":owners["b"],"project":p.split("/")[-1],"run":brief["generated_at"]}
        assert c.post(files+"request",json={**invitation,"recipient":owners["a"]}).status_code==422
        token=c.post(files+"request",json=invitation).json()["token"]
        assert c.post(files+"open",json={"token":token}).status_code==403
        assert c.post(files+"open",json={"token":token},headers=other).json()["snapshot"]["kpis"]
        answer=c.post(files+"respond",json={"token":token,"approve":True},headers=other).json()["token"]
        payload={"token":answer,"project":invitation["project"]}
        assert c.post(files+"apply",json=payload).json()["status"]=="approved"
        assert c.post(files+"apply",json=payload).status_code==409
        assert "/plan" in c.post(p+"/chat",json={"message":"/help"}).json()["text"]
        class Summary:
            name, model = "test", "summary"
            def complete(self,messages,schema):
                finding=json.loads(messages[-1]["content"])["DATA"]["findings"][0]
                return json.dumps({"paragraphs":[{"text":"Results are available for review.","cites":[finding["id"]]}]})
        app.state.analysis_provider_factory=Summary
        assert studio("summary/chat",config={"run":brief["generated_at"]})["narrative"]["paragraphs"]
        app.state.analysis_provider_factory=lambda:provider
        assert c.get(p+"/studio/report/pdf").content.startswith(b"%PDF")
        from openpyxl import load_workbook
        book = load_workbook(BytesIO(c.get(p+"/studio/report/xlsx").content))
        assert book["Data"].max_row == 21
        assert book["KPIs"]["B2"].value=="2,048.00"
        assert book["Action plan"].max_row==4
        assert "Business review" in book.sheetnames
        assert studio("profile")["row_count"] == 20
        assert studio("audit")
        assert version in studio("models",config={"model":"versions"})["lines"]
        assert "copied" in studio("models",config={"model":"restore","snapshot":version})["lines"][0]
        assert studio("chat",message="What changed?")["messages"]
        assert not studio("clear")["messages"]
        assert studio("patterns")["verification"]["status"] == "VERIFIED"
        def propose():
            result = c.post(p+"/chat", json={"message": "Revenue by channel?"}).json()
            assert "plan_id" in result, result
            return {"plan_id": result["plan_id"], "approve": True}
        body = propose()
        assert "Check the plan filters" in c.post(p+"/chat", json={"message": "Revenue by channel?"}).json()["text"]
        assert c.post(p+"/decision", json=body).status_code == 409
        body = propose()
        assert provider.phases == ["interpret"] * 3
        decision = p+"/decision"
        assert c.post(decision, json=body, headers={"Authorization": "Bearer b"}).status_code == 404
        assert c.post(decision, json={**body, "approve": False}).is_success
        assert c.post(decision, json=body).status_code == 409
        assert "generate" not in provider.phases
        body = propose()
        result = c.post(decision, json=body)
        assert result.is_success and "explain" in provider.phases, result.text
        chart = result.json()["chart"]
        assert dict(zip(chart["x"], chart["series"][0]["values"])) == {"Organic": 900, "Email": 1148}
        assert c.post(decision, json=body).status_code == 409
