import uuid
import httpx
from fastapi.testclient import TestClient
from analyst_engine import hosted


def test_hosted(monkeypatch):
    for name, val in dict(SUPABASE_URL="https://example.invalid", SUPABASE_PUBLISHABLE_KEY="sb_publishable_test",
                          WORKSPACE_SECRET="x"*32, ANALYST_CORS_ORIGINS="https://example.org").items():
        monkeypatch.setenv(name, val)
    users = {k: str(uuid.uuid4()) for k in ("a", "b")}
    rows = {}
    def handle(req):
        import json
        who = users[req.headers["authorization"].split()[1]]
        if req.url.path == "/auth/v1/user":
            return httpx.Response(200, json={"id": who, "email_confirmed_at": "now"})
        if req.method == "GET":
            return httpx.Response(200, json=[rows[who]] if who in rows else [])
        rows[who] = json.loads(req.content)
        return httpx.Response(200, json=[rows[who]])
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    path = "/api/v1/projects"
    a = {"Authorization": "Bearer a"}
    b = {"Authorization": "Bearer b"}
    with TestClient(hosted.create_hosted_app()) as c:
        assert c.get(path).status_code == 401
        assert c.get("/api/pilot/readiness").status_code == 404
        assert c.get("/api/v1/health").status_code == 200
        project = c.post(path, headers=a, json={"name":"Test"}).json()["project_id"]
        p = path + "/" + project
        upload = c.post(p+"/files", headers=a, files={"file":("test.csv", b"sku,price\na,1\nb,2\nc,3\n")})
        assert upload.json()["status"] == "needs_answers", upload.text
    with TestClient(hosted.create_hosted_app()) as c:
        assert c.get(path, headers=b).json()["projects"] == []
        assert c.get(p+"/status", headers=b).status_code == 404
        assert c.get(path, headers=a).json()["projects"][0]["rows"] == 3
        assert c.delete(p, headers=a).status_code == 200
        assert c.get(path, headers=a).json()["projects"] == []
