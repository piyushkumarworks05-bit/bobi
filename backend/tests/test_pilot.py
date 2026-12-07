from fastapi.testclient import TestClient
from analyst_engine.api import create_app
from analyst_engine.analysis import FakeProvider

HEADERS = {"X-Review-Intent": "local-review"}


def test_readiness_never_discloses_secret_or_claims_live_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-private-sentinel")
    with TestClient(create_app(tmp_path / "state")) as c:
        r = c.get("/api/pilot/readiness")
        assert r.json()["key_configured"] is True
        assert r.json()["live_provider_verified"] is False
        assert r.json()["public_release_ready"] is False
        assert "test-private-sentinel" not in r.text


def test_sampling_survives_restart_and_invalid_settings_do_not_overwrite(tmp_path):
    directory = tmp_path / "state"
    with TestClient(create_app(directory)) as c:
        config = c.get("/api/analysis/settings").json()
        config["sample_rows"] = 0
        assert c.post("/api/analysis/settings", json=config).status_code == 403
        assert c.post("/api/analysis/settings", headers=HEADERS, json=config).status_code == 200
        assert (
            c.post(
                "/api/analysis/settings", headers=HEADERS, json={**config, "sample_rows": 101}
            ).status_code
            == 422
        )
    with TestClient(create_app(directory)) as c:
        assert c.get("/api/analysis/settings").json()["sample_rows"] == 0
        assert c.get("/pilot.js").status_code == 200


def test_history_is_project_scoped_and_reopening_preserves_audit(tmp_path):
    with TestClient(create_app(tmp_path / "state")) as c:
        e = c.app.state.engine
        from analyst_engine.ingestion import ImportOptions

        ds = e.ingest(b"amount\n1\n2\n3\n", "pilot.csv", ImportOptions(header=True))["datasets"][0]
        p = e.create_project("First", {"t0": ds["dataset_id"]}, "Reviewer")
        other = e.create_project("Other", {"t0": ds["dataset_id"]}, "Reviewer")
        e.approve_analysis_version(p["id"], "t0", ds["version_id"], "Reviewer", True)
        q = e.ask(
            p["id"],
            "What is revenue?",
            "Reviewer",
            FakeProvider(
                [
                    {
                        "status": "needs_definition",
                        "interpretation": "Confirm the meaning of revenue first.",
                    }
                ]
            ),
        )
        history = c.get("/api/analysis/projects/" + p["id"] + "/questions").json()
        assert len(history) == 1 and history[0]["id"] == q["id"]
        assert "provider_requests" not in history[0]
        assert c.get("/api/analysis/projects/" + other["id"] + "/questions").json() == []
        assert c.get("/api/analysis/projects/missing/questions").status_code == 422
        reopened = c.get("/api/analysis/questions/" + q["id"]).json()
        assert reopened["status"] == "needs_definition" and len(reopened["provider_requests"]) == 1


def test_readiness_reports_the_selected_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-sentinel")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(create_app(tmp_path / "state")) as c:
        r = c.get("/api/pilot/readiness").json()
        assert r["provider"] == "openai-compatible" and r["key_configured"] is True
        assert "test-private-sentinel" not in str(r)
