from fastapi.testclient import TestClient
from analyst_engine.analysis import FakeProvider
from analyst_engine.api import create_app
from test_module7 import CASES, proposals, sentence, start

HEADERS = {"X-Review-Intent": "local-review"}


def test_investigation_api_full_workflow_and_replay(tmp_path):
    with TestClient(create_app(tmp_path / "state")) as client:
        engine = client.app.state.engine
        initial, _ = start(engine, CASES["price_cut"])
        start_url = "/api/analysis/questions/" + initial["source_query_id"] + "/investigations"
        body = {"spec": initial["plan"], "actor": "API reviewer"}
        assert client.get("/module7.js").status_code == 200
        assert "/module7.js" in client.get("/").text
        assert client.post(start_url, json=body).status_code == 403
        response = client.post(start_url, json=body, headers=HEADERS)
        assert response.status_code == 200, response.text
        record = response.json()
        url = "/api/analysis/investigations/" + record["id"]

        def advance(step, approve=False):
            response = client.post(
                url + "/steps",
                headers=HEADERS,
                json={
                    "step": step,
                    "actor": "API reviewer",
                    "acknowledge": approve,
                },
            )
            assert response.status_code == 200, response.text
            return response.json()

        assert advance("define")["stage"] == "decompose"
        assert advance("decompose")["stage"] == "locate"
        assert advance("locate")["stage"] == "data_quality"
        assert advance("data_quality")["step_results"]["data_quality"]["findings"]
        assert advance("data_quality", True)["stage"] == "context"
        note = client.post(
            url + "/annotations",
            headers=HEADERS,
            json={
                "actor": "API reviewer",
                "spec": {
                    "event_type": "price",
                    "start": "2025-04-14",
                    "end": "2025-04-14",
                    "scope": "all",
                    "source": "Reviewer log",
                },
            },
        )
        assert note.status_code == 200, note.text
        record = advance("context", True)
        script = FakeProvider([proposals(record, "price_cut"), {"sentences": [sentence("price")]}])
        client.app.state.analysis_provider_factory = lambda: script
        assert advance("hypotheses")["stage"] == "present"
        assert advance("present")["stage"] == "completed"
        finished = client.get(url).json()
        assert finished["annotations"][0]["actor"] == "API reviewer"
        assert finished["step_results"]["present"]["claims"][0]["label"] == "HYPOTHESIS"
        assert finished["evidence_index"]["versions"]
        replay = client.post(url + "/replay", headers=HEADERS, json={"actor": "API reviewer"})
        assert replay.status_code == 200, replay.text
        assert replay.json()["identical_result"]
