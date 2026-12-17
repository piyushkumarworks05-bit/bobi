"""The app runs on another origin, so even an unexpected failure must be readable there."""

from fastapi.testclient import TestClient

from analyst_engine.api import create_app

ORIGIN = "http://localhost:3000"


def test_unexpected_error_reaches_the_app_with_cors_and_no_details(tmp_path, monkeypatch):
    monkeypatch.delenv("ANALYST_AUTH_ISSUER", raising=False)
    monkeypatch.setenv("ANALYST_CORS_ORIGINS", ORIGIN)
    app = create_app(str(tmp_path))

    @app.get("/api/v1/boom")
    def boom():
        raise RuntimeError("database password is hunter2")

    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/boom", headers={"Origin": ORIGIN})
    assert r.status_code == 500 and "hunter2" not in r.text
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert r.json()["error"] and r.json()["request_id"] == r.headers["x-request-id"]
