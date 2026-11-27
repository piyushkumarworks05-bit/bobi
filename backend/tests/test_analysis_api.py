from fastapi.testclient import TestClient
from analyst_engine.api import create_app
from analyst_engine.analysis import FakeProvider

HEADERS = {"X-Review-Intent": "local-review"}


def test_api_question_to_audit_replay_and_review_guards(tmp_path):
    with TestClient(create_app(tmp_path / "state")) as client:
        e = client.app.state.engine
        from analyst_engine.analysis.contracts import AnalysisConfig

        e.analysis_config = AnalysisConfig(minimum_sample=1)
        ds = client.post(
            "/api/import",
            headers=HEADERS,
            files={
                "file": (
                    "sample.csv",
                    b"amount,region\n10,A\n20,B\n30,A\n40,B\n50,A\n60,B\n",
                    "text/csv",
                )
            },
            data={"options": '{"header":true}'},
        ).json()["datasets"][0]
        p = client.post(
            "/api/analysis/projects",
            headers=HEADERS,
            json={"name": "Test", "tables": {"t0": ds["dataset_id"]}, "actor": "Reviewer"},
        ).json()
        assert (
            client.post(
                "/api/analysis/projects", json={"name": "bad", "tables": {}, "actor": "x"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/analysis/projects/{p['id']}/versions/approve",
                headers=HEADERS,
                json={
                    "table": "t0",
                    "version": ds["version_id"],
                    "actor": "Reviewer",
                    "confirmed": False,
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/api/analysis/projects/{p['id']}/versions/approve",
                headers=HEADERS,
                json={
                    "table": "t0",
                    "version": ds["version_id"],
                    "actor": "Reviewer",
                    "confirmed": True,
                },
            ).status_code
            == 200
        )
        metric = {
            "name": "amount",
            "definition": "Sum every amount.",
            "table": "t0",
            "column": "c0001",
            "owner": "Reviewer",
        }
        d = client.post(
            f"/api/analysis/projects/{p['id']}/metrics",
            headers=HEADERS,
            json={"spec": metric, "actor": "Reviewer"},
        ).json()
        assert (
            client.post(
                f"/api/analysis/definitions/{d['id']}/confirm",
                headers=HEADERS,
                json={"actor": "Reviewer", "confirmed": True},
            ).status_code
            == 200
        )
        assert client.get(f"/api/analysis/definitions/{d['id']}").json()["status"] == "confirmed"
        plan = {
            "status": "ready",
            "metric_id": d["id"],
            "tables": ["t0"],
            "group_by": ["t0.c0002"],
            "interpretation": "Sum every amount by region.",
        }
        client.app.state.analysis_provider_factory = lambda: FakeProvider([plan])
        q = client.post(
            f"/api/analysis/projects/{p['id']}/ask",
            headers=HEADERS,
            json={"question": "Amount by region?", "actor": "Reviewer"},
        ).json()
        assert q["status"] == "awaiting_plan_approval"
        fake = FakeProvider(
            [
                {"language": "sql", "code": q["canonical_sql"]},
                {
                    "claims": [
                        {
                            "label": "FACT",
                            "text": "The returned group total is {{result.0.value}}.",
                            "references": ["result.0.value"],
                        }
                    ]
                },
            ]
        )
        client.app.state.analysis_provider_factory = lambda: fake
        r = client.post(
            f"/api/analysis/questions/{q['id']}/execute",
            headers=HEADERS,
            json={"actor": "Reviewer", "confirmed": True},
        ).json()
        assert r["status"] == "preliminary" and r["result"][0]["value"].startswith("90")
        assert r["chart"]["rows"] == r["result"] and r["chart"]["source_query_id"] == q["id"]
        assert client.post(
            f"/api/analysis/questions/{q['id']}/rerun", headers=HEADERS, json={"actor": "Reviewer"}
        ).json()["identical_result"]
        audit = client.get(f"/api/analysis/questions/{q['id']}").json()
        assert len(audit["provider_requests"]) == 3 and not audit["stale"]
        assert audit["definition_links"] and audit["row_accounting"]["lineage"][0]["row_ids"][0][
            "t0"
        ].startswith("r")
        assert client.get("/module5.js").status_code == 200
        assert "analysisQuestion" in client.get("/module5.js").text
        assert client.get("/").headers["Content-Security-Policy"]
        settings = client.get("/api/analysis/settings").json()
        settings["sample_rows"] = 0
        assert (
            client.post("/api/analysis/settings", headers=HEADERS, json=settings).json()[
                "sample_rows"
            ]
            == 0
        )
