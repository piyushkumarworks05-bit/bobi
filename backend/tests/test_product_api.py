"""/api/v1: the BOBI product flow, session tokens, project owners and CORS."""

import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.product.auth import TokenVerifier

H = {"X-Review-Intent": "local-review"}
FIXTURE = Path(__file__).parent / "fixtures" / "ecommerce_orders_messy.csv"
ISSUER = "https://example-instance.clerk.accounts.dev"
SMALL = (
    b"order_id,order_date,customer,channel,revenue,status\n"
    b"A1,2026-01-05,c1,Organic ,100,Delivered\n"
    b"A2,2026-01-09,c2,organic,200,Delivered\n"
    b"A3,2026-02-03,c1,Email,300,Cancelled\n"
    b"A4,2026-02-11,c3,Email,400,Delivered\n"
    b"A5,2026-02-15,c4,Organic,150,Delivered\n"
    b"A6,2026-03-02,c2,Email,250,Returned\n"
    b"A7,2026-03-08,c5,Organic,350,Delivered\n"
    b"A8,2026-03-20,c3,Email,450,Delivered\n"
)


@pytest.fixture(autouse=True)
def no_auth_env(monkeypatch):
    for name in ("ANALYST_AUTH_ISSUER", "ANALYST_AUTH_JWKS_URL", "ANALYST_CORS_ORIGINS",
                 "GEMINI_API_KEY", "OPENAI_API_KEY", "ANALYST_PROVIDER"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="module")
def keys():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    jwk.update(kid="test-key", use="sig", alg="RS256")
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, {"keys": [jwk]}, other


def token(private, sub, *, issuer=ISSUER, exp=None, azp="http://localhost:3000", kid="test-key"):
    now = int(time.time())
    claims = {"sub": sub, "iss": issuer, "iat": now, "exp": exp or now + 300}
    if azp:
        claims["azp"] = azp
    return jwt.encode(claims, private, algorithm="RS256", headers={"kid": kid})


def bearer(t):
    return {**H, "Authorization": f"Bearer {t}"}


@pytest.fixture
def local(tmp_path):
    with TestClient(create_app(tmp_path / "db")) as c:
        yield c


@pytest.fixture
def secured(tmp_path, keys, monkeypatch):
    monkeypatch.setenv("ANALYST_CORS_ORIGINS", "http://localhost:3000")
    verifier = TokenVerifier(ISSUER, jwk_set=keys[1], authorized_parties=("http://localhost:3000",))
    with TestClient(create_app(tmp_path / "db", verifier=verifier)) as c:
        yield c


def new_project(client, headers=H, name="Orders"):
    r = client.post("/api/v1/projects", json={"name": name, "business_type": "ecommerce", "goal": "grow"},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["project_id"]


def send(client, pid, content, headers=H, name="orders.csv"):
    return client.post(f"/api/v1/projects/{pid}/files", files={"file": (name, content, "text/csv")},
                       headers=headers)


# ------------------------------------------------------------------ full flow


def test_full_flow_on_messy_ecommerce_orders(local):
    pid = new_project(local)
    assert local.get(f"/api/v1/projects/{pid}/status").json()["stage"] == "empty"

    r = send(local, pid, FIXTURE.read_bytes(), name="ecommerce_orders_messy.csv")
    assert r.status_code == 200 and r.json()["status"] == "needs_answers", r.text
    status = local.get(f"/api/v1/projects/{pid}/status").json()
    assert status["stage"] == "needs_answers" and status["progress"] == 60 and status["error"] is None
    assert status["log"][1] == "Read ecommerce_orders_messy.csv: 2,427 rows, 12 columns"

    changes = {c["id"]: c for c in local.get(f"/api/v1/projects/{pid}/changes").json()["changes"]}
    assert changes["auto_trim_c0006"]["text"] == "Removed extra spaces around values in 'channel' (7 cells)"
    assert changes["auto_trim_c0007"]["undoable"] is True
    assert "'Paid  Search', 'paid search' → 'Paid Search'" in changes["auto_merge_c0006"]["text"]
    assert any(not c["undoable"] and c["id"].startswith("note_") for c in changes.values())

    qs = local.get(f"/api/v1/projects/{pid}/questions").json()
    by_title = {q["title"]: q for q in qs["questions"]}
    assert qs["total"] == len(qs["questions"]) and qs["answered"] == 0
    big = by_title["Unusually large values in 'revenue'"]
    assert big["question"].startswith("12 value(s) in 'revenue' are far bigger than usual")
    assert big["recommended_option"] == "scale_100"
    assert big["preview"]["columns"][:2] == ["order_id", "order_date"]
    assert all(set(q) == {"id", "title", "question", "why", "severity", "similar_count", "preview",
                          "options", "recommended_option", "answer"} for q in qs["questions"])
    assert "Some rows appear twice" in by_title and "Blanks in 'discount_pct'" in by_title
    assert "Which currency is this?" in by_title

    # Nothing analytic is available before confirmation.
    for path in ("insights", "dashboard", "evidence/f_repeat"):
        r = local.get(f"/api/v1/projects/{pid}/{path}")
        assert r.status_code == 409
        assert r.json() == {"error": "Your analysis isn't ready yet. Answer the open questions and confirm first."}

    picks = {"q_currency": "INR", "q_status": "exclude"}
    for q in qs["questions"]:
        option = picks.get(q["id"]) or q["recommended_option"] or q["options"][0]["id"]
        r = local.post(f"/api/v1/projects/{pid}/questions/{q['id']}/answer",
                       json={"option_id": option, "apply_to_similar": False}, headers=H)
        assert r.status_code == 200, r.text
        assert r.json()["answer"] == {"option_id": option, "skipped": False, "via_similar": False}
    bad = local.post(f"/api/v1/projects/{pid}/questions/{big['id']}/answer",
                     json={"option_id": "nope", "apply_to_similar": False}, headers=H)
    assert bad.status_code == 422 and bad.json() == {"error": "That answer isn't one of the options."}

    r = local.post(f"/api/v1/projects/{pid}/confirm", headers=H)
    assert r.status_code == 200 and r.json() == {"status": "ready"}, r.text
    status = local.get(f"/api/v1/projects/{pid}/status").json()
    assert status["stage"] == "ready" and status["progress"] == 100
    assert status["log"][-2:] == [
        "Your data is verified. A new version was saved; the original is untouched", "Analysis complete"]

    ins = local.get(f"/api/v1/projects/{pid}/insights").json()
    assert ins["definitions"] == {"revenue_column": "revenue", "date_column": "order_date", "currency": "INR"}
    assert ins["kpis"][0]["label"] == "Total revenue" and ins["kpis"][0]["value"].startswith("₹")
    assert {f["label"] for f in ins["findings"]} <= {"fact", "correlation", "hypothesis"}
    assert any(w.startswith("1 row dated after today") for w in ins["warnings"])
    for f in ins["findings"]:
        ev = local.get(f["evidence_url"])
        assert ev.status_code == 200 and ev.json()["columns"][0] == "order_id"
        assert 0 < len(ev.json()["rows"]) <= 50
    charts = {c["id"]: c for c in local.get(f"/api/v1/projects/{pid}/dashboard").json()["charts"]}
    assert charts["ch_rev"]["type"] == "line" and charts["ch_orders"]["type"] == "bar"
    assert len(charts["ch_rev"]["x"]) == len(charts["ch_rev"]["series"][0]["values"])
    assert all(isinstance(v, (int, float)) for v in charts["ch_rev"]["series"][0]["values"])
    rev = charts["ch_rev"]
    assert len(rev["series"][0]["labels"]) == len(rev["x"])
    assert all(label.startswith("₹") for label in rev["series"][0]["labels"])
    ticks = rev["y_ticks"]
    assert ticks[0]["value"] == 0 and ticks[-1]["value"] >= max(rev["series"][0]["values"])
    assert all(t["label"].startswith("₹") for t in ticks)
    assert all("_" not in c["title"] for c in charts.values())

    # Duplicates removed and the 12 inflated values scaled: 2,425 rows remain.
    listed = local.get("/api/v1/projects").json()["projects"]
    assert listed[0]["rows"] == 2425 and listed[0]["stage"] == "ready" and listed[0]["questions_open"] == 0

    # Confirmed means fixed: no more answers or undo.
    again = local.post(f"/api/v1/projects/{pid}/questions/{big['id']}/answer",
                       json={"option_id": "keep", "apply_to_similar": False}, headers=H)
    assert again.status_code == 409
    undo = local.post(f"/api/v1/projects/{pid}/changes/auto_trim_c0006/undo", headers=H)
    assert undo.status_code == 409 and undo.json() == {"error": "Changes can't be undone after you confirm."}

    chat = local.post(f"/api/v1/projects/{pid}/chat", json={"message": "Why did revenue grow?"}, headers=H)
    # No AI key in tests: Ask says so instead of failing (answers are covered in test_product_ask).
    assert chat.status_code == 200 and chat.json()["text"].startswith("Ask isn't switched on yet")


def test_undo_restores_spaces_and_asks_instead(local):
    pid = new_project(local)
    assert send(local, pid, SMALL).json()["status"] == "needs_answers"
    changes = [c["id"] for c in local.get(f"/api/v1/projects/{pid}/changes").json()["changes"]]
    assert "auto_trim_c0004" in changes and "auto_merge_c0004" in changes

    r = local.post(f"/api/v1/projects/{pid}/changes/auto_trim_c0004/undo", headers=H)
    assert r.status_code == 200, r.text
    assert "auto_trim_c0004" not in [c["id"] for c in r.json()["changes"]]
    titles = [q["title"] for q in local.get(f"/api/v1/projects/{pid}/questions").json()["questions"]]
    assert any("'channel'" in t for t in titles)

    missing = local.post(f"/api/v1/projects/{pid}/changes/nope/undo", headers=H)
    assert missing.status_code == 409 and missing.json() == {"error": "This change can't be undone."}


def test_skipped_answers_and_similar(local):
    pid = new_project(local)
    send(local, pid, SMALL)
    q = local.get(f"/api/v1/projects/{pid}/questions").json()["questions"][0]
    r = local.post(f"/api/v1/projects/{pid}/questions/{q['id']}/answer",
                   json={"option_id": None, "apply_to_similar": True}, headers=H)
    assert r.status_code == 200
    assert r.json()["answer"] == {"option_id": None, "skipped": True, "via_similar": False}
    assert local.get(f"/api/v1/projects/{pid}/questions").json()["answered"] == 1


def test_unreadable_file_fails_plainly(local):
    pid = new_project(local)
    r = send(local, pid, b"\xff\xfe\x00garbage\x00\x81\x82", name="broken.csv")
    assert r.status_code == 200 and r.json()["status"] == "failed"
    assert r.json()["error"].startswith("I couldn't read this file:")
    status = local.get(f"/api/v1/projects/{pid}/status").json()
    assert status["stage"] == "failed" and status["error"] == r.json()["error"]


def test_errors_are_plain_json(local):
    assert local.get("/api/v1/health").json() == {"status": "ok"}
    assert local.get("/api/v1/projects/p_000000000000000000000000/status").json() == {"error": "Project not found."}
    assert local.get("/api/v1/projects/../../etc/status").status_code == 404
    r = local.post("/api/v1/projects", json={"name": "  "}, headers=H)
    assert r.status_code == 422 and r.json() == {"error": "Please fill in name."}
    r = local.post("/api/v1/projects", json={"name": "x", "owner": "someone"}, headers=H)
    assert r.status_code == 422 and r.json() == {"error": "Unexpected field: owner."}
    # The existing write guard still applies to the new routes.
    assert local.post("/api/v1/projects", json={"name": "x"}).status_code == 403


# ----------------------------------------------------------- tokens and owners


def test_token_required_when_auth_is_configured(secured, keys):
    private, _, other = keys
    assert secured.get("/api/v1/health").status_code == 200
    r = secured.get("/api/v1/projects")
    assert r.status_code == 401 and r.json() == {"error": "Sign in to use BOBI."}
    assert secured.post("/api/v1/projects", json={"name": "x"}, headers=H).status_code == 401
    cases = [
        token(other, "user_a"),  # signed by someone else
        token(private, "user_a", issuer="https://evil.example"),
        token(private, "user_a", azp="https://evil.example"),
        "not-a-token",
    ]
    for t in cases:
        r = secured.get("/api/v1/projects", headers=bearer(t))
        assert r.status_code == 401, t
        assert set(r.json()) == {"error"}
    expired = token(private, "user_a", exp=int(time.time()) - 60)
    r = secured.get("/api/v1/projects", headers=bearer(expired))
    assert r.status_code == 401 and r.json() == {"error": "Your session has expired. Sign in again."}
    assert secured.get("/api/v1/projects", headers=bearer(token(private, "user_a"))).status_code == 200


def test_users_only_see_their_own_projects(secured, keys):
    private = keys[0]
    alice, bob = bearer(token(private, "user_alice")), bearer(token(private, "user_bob"))
    pid = new_project(secured, alice, name="Alice's orders")
    assert send(secured, pid, SMALL, headers=alice).json()["status"] == "needs_answers"

    mine = secured.get("/api/v1/projects", headers=alice).json()["projects"]
    assert [p["project_id"] for p in mine] == [pid]
    assert secured.get("/api/v1/projects", headers=bob).json() == {"projects": []}

    for method, path in [
        ("get", "status"), ("get", "questions"), ("get", "changes"), ("get", "insights"),
        ("get", "dashboard"), ("get", "evidence/f_repeat"), ("post", "confirm"),
        ("post", "changes/auto_trim_c0004/undo"),
    ]:
        r = getattr(secured, method)(f"/api/v1/projects/{pid}/{path}", headers=bob)
        assert r.status_code == 404 and r.json() == {"error": "Project not found."}, path
    r = send(secured, pid, SMALL, headers=bob)
    assert r.status_code == 404
    qid = secured.get(f"/api/v1/projects/{pid}/questions", headers=alice).json()["questions"][0]["id"]
    r = secured.post(f"/api/v1/projects/{pid}/questions/{qid}/answer",
                     json={"option_id": None, "apply_to_similar": False}, headers=bob)
    assert r.status_code == 404
    assert secured.get(f"/api/v1/projects/{pid}/status", headers=alice).json()["stage"] == "needs_answers"


def test_cors_allows_only_the_configured_frontend(secured, keys):
    pre = secured.options("/api/v1/projects", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type,x-review-intent"})
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == "http://localhost:3000"
    ok = secured.post("/api/v1/projects", json={"name": "x"},
                      headers={**bearer(token(keys[0], "user_a")), "Origin": "http://localhost:3000"})
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == "http://localhost:3000"

    bad = secured.options("/api/v1/projects", headers={
        "Origin": "https://other.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers
    blocked = secured.post("/api/v1/projects", json={"name": "x"},
                           headers={**bearer(token(keys[0], "user_a")), "Origin": "https://other.example"})
    assert blocked.status_code == 403


def test_without_configured_origins_cross_origin_writes_stay_blocked(local):
    r = local.post("/api/v1/projects", json={"name": "x"}, headers={**H, "Origin": "http://localhost:3000"})
    assert r.status_code == 403 and r.json() == {"error": "Cross-origin writes are disabled."}
    assert "access-control-allow-origin" not in r.headers


# ------------------------------------------- engine 0.4.1: gate, size, cells, empty files


def test_heavy_work_goes_through_the_gate_and_busy_reads_plainly(local):
    from analyst_engine.gate import HeavyGate
    from analyst_engine.product.auth import LOCAL_OWNER

    gate = HeavyGate(slots=1, queue=1, per_user=1, wait_seconds=1)
    local.app.state.gate = gate
    pid = new_project(local)
    # This user already has a job running: refused at once, with a plain sentence.
    with gate.slot(LOCAL_OWNER):
        r = send(local, pid, SMALL)
    assert r.status_code == 429 and r.headers["retry-after"] == "10"
    assert r.json() == {"error": "You already have analyses running. Wait for one to finish, then try again."}
    # Someone else holds the only slot: this request waits, then gives up plainly.
    with gate.slot("someone-else"):
        r = send(local, pid, SMALL)
    assert r.status_code == 429 and "Try again in a minute" in r.json()["error"]
    # Nothing was imported by the refused requests, and no slot is left held.
    assert local.get(f"/api/v1/projects/{pid}/status").json()["stage"] == "empty"
    assert gate.status() == {"running": 0, "waiting": 0, "slots": 1}
    r = send(local, pid, SMALL)
    assert r.status_code == 200 and r.json()["status"] == "needs_answers"
    assert local.post(f"/api/v1/projects/{pid}/confirm", headers=H).status_code == 200
    assert gate.status()["running"] == 0


def test_upload_cap_is_25_mb_unless_configured(local, monkeypatch):
    from analyst_engine.product.routes import upload_limit

    monkeypatch.delenv("ANALYST_MAX_BYTES", raising=False)
    assert upload_limit() == 25_000_000  # the engine's own default is 100 MB; BOBI keeps 25
    monkeypatch.setenv("ANALYST_MAX_BYTES", "2000000")
    assert upload_limit() == 2_000_000
    pid = new_project(local)
    r = send(local, pid, b"a,b\n" + b"1,2\n" * 500_000)  # 2,000,004 bytes
    assert r.status_code == 413
    assert r.json() == {"error": "This file is larger than 2 MB. Upload a smaller file."}


def test_cell_limit_from_settings_applies_to_uploads(local, monkeypatch):
    monkeypatch.setenv("ANALYST_MAX_CELLS", "20")  # SMALL is 8 rows x 6 columns = 48 cells
    pid = new_project(local)
    r = send(local, pid, SMALL)
    assert r.status_code == 200 and r.json()["status"] == "failed"
    assert r.json()["error"] == (
        "I couldn't read this file: it has more rows or columns than I can analyse at once. "
        "Upload a smaller file, or remove columns you don't need."
    )
    assert "ANALYST_" not in r.json()["error"]  # no server settings shown to users


@pytest.mark.parametrize("content", [b"order_id,revenue\n", b"\xef\xbb\xbforder_id,revenue\r\n", b"  \n\n "])
def test_file_with_no_data_rows_is_refused_plainly(local, content):
    pid = new_project(local)
    r = send(local, pid, content)
    assert r.status_code == 200 and r.json()["status"] == "failed"
    assert r.json()["error"] == (
        "I couldn't read this file: the file has no data rows. "
        "Upload a file with column names and at least one row of data."
    )
