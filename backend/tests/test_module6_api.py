from fastapi.testclient import TestClient
from analyst_engine.api import create_app
from analyst_engine.analysis import FakeProvider
from test_module6 import CASES, setup, claims

HEADERS = {"X-Review-Intent": "local-review"}


def test_broader_endpoints_approval_and_ui(tmp_path):
    with TestClient(create_app(tmp_path / "state")) as client:
        e = client.app.state.engine
        case = next(c for c in CASES if c["name"] == "month_comparison")
        p, ds, plan = setup(e, case)
        assert "/module6.js" in client.get("/").text
        assert client.get("/module6.js").status_code == 200
        assert (
            client.post(
                f"/api/analysis/projects/{p}/broader-definitions",
                json={"spec": plan["broad_spec"], "actor": "Reviewer"},
            ).status_code
            == 403
        )
        record = client.post(
            f"/api/analysis/projects/{p}/broader-definitions",
            headers=HEADERS,
            json={"spec": {**plan["broad_spec"], "name": "API definition"}, "actor": "Reviewer"},
        ).json()
        assert record["status"] == "proposed"
        assert client.get("/api/analysis/definitions/" + record["id"]).status_code == 200
        assert (
            client.post(
                "/api/analysis/definitions/" + record["id"] + "/confirm",
                headers=HEADERS,
                json={"actor": "Reviewer", "confirmed": False},
            ).status_code
            == 422
        )
        d = client.post(
            "/api/analysis/definitions/" + record["id"] + "/confirm",
            headers=HEADERS,
            json={"actor": "Reviewer", "confirmed": True},
        ).json()
        plan.update(
            broad_definition_id=d["id"],
            broad_spec=d["spec"],
            periods_complete=d["periods_complete"],
        )
        client.app.state.analysis_provider_factory = lambda: FakeProvider([plan])
        q = client.post(
            f"/api/analysis/projects/{p}/ask",
            headers=HEADERS,
            json={"question": "Compare approved periods", "actor": "Reviewer"},
        ).json()
        assert q["status"] == "awaiting_plan_approval" and not q.get("result")
        bundle = {"queries": [{"key": x["key"], "code": x["sql"]} for x in q["queries"]]}
        client.app.state.analysis_provider_factory = lambda: FakeProvider(
            [bundle, claims("comparison")]
        )
        r = client.post(
            "/api/analysis/questions/" + q["id"] + "/execute",
            headers=HEADERS,
            json={"actor": "Reviewer", "confirmed": True},
        ).json()
        assert r["status"] == "preliminary", r.get("error")
        a = client.get("/api/analysis/questions/" + q["id"]).json()
        assert a["definition_links"] and not a["stale"]
        replay = client.post(
            "/api/analysis/questions/" + q["id"] + "/rerun",
            headers=HEADERS,
            json={"actor": "Reviewer"},
        ).json()
        assert replay["identical_result"] and replay["status"] == "preliminary"
