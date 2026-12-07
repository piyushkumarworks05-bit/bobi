import time

import pytest
from fastapi.testclient import TestClient

from analyst_engine.accounts import AccountStore
from analyst_engine.api import EngineRouter, create_app
from analyst_engine.errors import EngineError

H = {"X-Review-Intent": "local-review"}
CSV = b"amount,region\n10,A\n20,B\n30,A\n40,B\n50,A\n60,B\n"


# ---- account store ---------------------------------------------------------------------
def test_create_login_resolve_logout(tmp_path):
    store = AccountStore(tmp_path)
    user = store.create_user("Priya_01", "correct horse battery")
    assert store.data_dir(user["id"]).is_dir()
    token, who = store.login("priya_01", "correct horse battery")  # case-insensitive username
    assert who["id"] == user["id"]
    assert store.resolve(token)["username"] == "Priya_01"
    store.logout(token)
    assert store.resolve(token) is None
    store.close()


def test_validation_and_duplicates(tmp_path):
    store = AccountStore(tmp_path)
    with pytest.raises(EngineError, match="Username"):
        store.create_user("a b", "long enough password")
    with pytest.raises(EngineError, match="at least 10"):
        store.create_user("validname", "short")
    store.create_user("validname", "long enough password")
    with pytest.raises(EngineError, match="already taken"):
        store.create_user("VALIDNAME", "another long password")
    store.close()


def test_wrong_password_unknown_user_and_throttle(tmp_path):
    store = AccountStore(tmp_path)
    store.create_user("someone", "long enough password")
    for _ in range(5):
        with pytest.raises(EngineError, match="Incorrect"):
            store.login("someone", "wrong password!!", "1.2.3.4")
    with pytest.raises(EngineError, match="Too many"):
        store.login("someone", "long enough password", "1.2.3.4")  # even the right one waits
    # a different client is not locked out
    token, _ = store.login("someone", "long enough password", "9.9.9.9")
    assert store.resolve(token)
    with pytest.raises(EngineError, match="Incorrect"):
        store.login("nobody", "whatever password", "5.5.5.5")
    store.close()


def test_expired_session_and_password_change_ends_sessions(tmp_path):
    store = AccountStore(tmp_path)
    store.create_user("someone", "long enough password")
    token, _ = store.login("someone", "long enough password")
    store.db.execute("UPDATE sessions SET expires=?", [time.time() - 1])
    assert store.resolve(token) is None
    token, _ = store.login("someone", "long enough password")
    store.set_password("someone", "a brand new password")
    assert store.resolve(token) is None
    store.login("someone", "a brand new password")
    store.close()


def test_delete_user_keeps_or_purges_data(tmp_path):
    store = AccountStore(tmp_path)
    a = store.create_user("keepme", "long enough password")
    b = store.create_user("purgeme", "long enough password")
    (store.data_dir(a["id"]) / "f.txt").write_text("x")
    (store.data_dir(b["id"]) / "f.txt").write_text("x")
    store.delete_user("keepme")
    store.delete_user("purgeme", purge=True)
    assert store.data_dir(a["id"]).exists() and not store.data_dir(b["id"]).exists()
    with pytest.raises(EngineError):
        store.data_dir("../escape")
    store.close()


def test_passwords_not_stored_in_clear(tmp_path):
    store = AccountStore(tmp_path)
    store.create_user("someone", "very secret phrase")
    token, _ = store.login("someone", "very secret phrase")
    store.close()
    raw = (tmp_path / "accounts.db").read_bytes()
    assert b"very secret phrase" not in raw
    assert token.encode() not in raw  # only a digest of the session token is stored


# ---- API in login mode -----------------------------------------------------------------
def login(client, name, password="long enough password"):
    client.cookies.clear()
    return client.post("/api/auth/login", headers=H, json={"username": name, "password": password})


def upload(client):
    return client.post(
        "/api/import",
        headers=H,
        files={"file": ("sample.csv", CSV, "text/csv")},
        data={"options": '{"header":true}'},
    )


def test_local_mode_is_unchanged(tmp_path):
    with TestClient(create_app(tmp_path / "s")) as client:
        assert not isinstance(client.app.state.engine, EngineRouter)
        status = client.get("/api/auth/status").json()
        assert status["login_required"] is False
        assert client.get("/api/datasets").status_code == 200
        assert login(client, "x").status_code == 422  # login is not enabled


def test_login_required_blocks_everything_but_shell(tmp_path):
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        assert client.get("/").status_code == 200
        assert client.get("/auth.js").status_code == 200
        assert client.get("/api/auth/status").json() == {
            "login_required": True,
            "user": None,
            "signup_open": False,
        }
        for path in ("/api/datasets", "/api/pilot/readiness", "/api/analysis/projects/x/questions"):
            r = client.get(path)
            assert r.status_code == 401 and r.json()["login_required"] is True
        assert upload(client).status_code == 401


def test_users_cannot_see_each_others_data(tmp_path):
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        accounts = client.app.state.accounts
        accounts.create_user("alice", "long enough password")
        accounts.create_user("bob", "long enough password")

        assert login(client, "alice").status_code == 200
        ds = upload(client).json()["datasets"][0]["dataset_id"]
        project = client.post(
            "/api/analysis/projects",
            headers=H,
            json={"name": "A", "tables": {"t0": ds}, "actor": "alice"},
        ).json()["id"]
        assert [d["dataset_id"] for d in client.get("/api/datasets").json()] == [ds]

        assert login(client, "bob").status_code == 200
        assert client.get("/api/datasets").json() == []
        assert client.get(f"/api/datasets/{ds}/profile").status_code in (404, 409, 422)
        assert client.get(f"/api/datasets/{ds}/original").status_code in (404, 409, 422, 500)
        assert client.get(f"/api/analysis/projects/{project}/questions").status_code in (
            404,
            409,
            422,
        )
        # Bob's own upload gets its own ids and does not touch Alice's store.
        bob_ds = upload(client).json()["datasets"][0]["dataset_id"]
        assert bob_ds != ds

        assert login(client, "alice").status_code == 200
        assert [d["dataset_id"] for d in client.get("/api/datasets").json()] == [ds]
        users = sorted(p.name for p in (tmp_path / "s" / "users").iterdir())
        assert len(users) == 2  # one private directory per account


def test_session_cookie_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_COOKIE_SECURE", "1")
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        client.app.state.accounts.create_user("alice", "long enough password")
        cookie = login(client, "alice").headers["set-cookie"].lower()
        # Secure cookies are (correctly) not replayed over the plain-http test transport.
        assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie


def test_bad_login_then_good_login_then_logout(tmp_path):
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        client.app.state.accounts.create_user("alice", "long enough password")
        bad = login(client, "alice", "wrong password!!")
        assert bad.status_code == 422 and "Incorrect" in bad.json()["error"]
        assert "set-cookie" not in bad.headers
        login(client, "alice")
        assert client.get("/api/auth/status").json()["user"]["username"] == "alice"
        assert client.get("/api/datasets").status_code == 200
        client.post("/api/auth/logout", headers=H)
        assert client.get("/api/datasets").status_code == 401


def test_forged_or_garbage_cookie_is_rejected(tmp_path):
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        client.cookies.set("analyst_session", "not-a-real-token")
        assert client.get("/api/datasets").status_code == 401


def test_signup_is_closed_by_default_and_opens_by_flag(tmp_path, monkeypatch):
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        body = {"username": "newuser", "password": "long enough password"}
        assert client.post("/api/auth/register", headers=H, json=body).status_code == 403
        monkeypatch.setenv("ANALYST_ALLOW_SIGNUP", "1")
        assert client.get("/api/auth/status").json()["signup_open"] is True
        r = client.post("/api/auth/register", headers=H, json=body)
        assert r.status_code == 200 and r.json()["user"]["username"] == "newuser"
        assert client.get("/api/datasets").status_code == 200  # signed in by registering


def test_writes_still_need_the_intent_header_when_signed_in(tmp_path):
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        client.app.state.accounts.create_user("alice", "long enough password")
        login(client, "alice")
        r = client.post(
            "/api/import",
            files={"file": ("sample.csv", CSV, "text/csv")},
            data={"options": '{"header":true}'},
        )
        assert r.status_code == 403
