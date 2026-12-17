"""/api/v1 project deletion: a deleted project leaves nothing of the user's data behind."""
# ruff: noqa: F811  (the shared fixtures are imported, then requested by name)

import hashlib

from analyst_engine.analysis.contracts import AnalysisConfig

from test_product_api import H, SMALL, bearer, keys, local, new_project, no_auth_env, secured, send, token  # noqa: F401
from test_product_ask import Scripted, ask, ready_project


def tables(engine):
    return {r[0] for r in engine.db.execute("SELECT table_name FROM information_schema.tables").fetchall()}


def count(engine, sql, args=()):
    return engine.db.execute(sql, list(args)).fetchone()[0]


def test_delete_removes_the_project_its_data_and_its_analysis(local):
    engine = local.app.state.engine
    engine.analysis_config = AnalysisConfig(minimum_sample=1)
    pid = ready_project(local)
    local.app.state.analysis_provider_factory = lambda: Scripted()
    assert ask(local, pid, "What is total revenue by channel?").status_code == 200
    original = engine.originals / hashlib.sha256(SMALL).hexdigest()
    assert original.exists()
    before = {t for t in tables(engine) if t.startswith("v_")}
    assert before
    assert count(engine, "SELECT count(*) FROM analysis_records") > 0

    r = local.delete(f"/api/v1/projects/{pid}", headers=H)
    assert r.status_code == 200 and r.json() == {"deleted": True}

    assert local.get(f"/api/v1/projects/{pid}/status").status_code == 404
    assert local.get("/api/v1/projects").json() == {"projects": []}
    assert not {t for t in tables(engine) if t.startswith("v_")}
    for name in ("datasets", "versions", "proposals", "audit", "finding_runs", "analysis_records"):
        assert count(engine, f"SELECT count(*) FROM {name}") == 0, name
    assert not original.exists()

    r = local.delete(f"/api/v1/projects/{pid}", headers=H)
    assert r.status_code == 404 and r.json() == {"error": "Project not found."}


def test_a_file_shared_with_another_project_stays_until_both_are_gone(local):
    engine = local.app.state.engine
    first, second = new_project(local, name="One"), new_project(local, name="Two")
    assert send(local, first, SMALL).status_code == 200
    assert send(local, second, SMALL).status_code == 200
    original = engine.originals / hashlib.sha256(SMALL).hexdigest()

    assert local.delete(f"/api/v1/projects/{first}", headers=H).status_code == 200
    assert original.exists()
    assert local.get(f"/api/v1/projects/{second}/status").json()["stage"] == "needs_answers"
    assert local.get(f"/api/v1/projects/{second}/questions").status_code == 200

    assert local.delete(f"/api/v1/projects/{second}", headers=H).status_code == 200
    assert not original.exists()
    assert count(engine, "SELECT count(*) FROM datasets") == 0


def test_an_empty_project_can_be_deleted(local):
    pid = new_project(local)
    assert local.delete(f"/api/v1/projects/{pid}", headers=H).json() == {"deleted": True}
    assert local.get("/api/v1/projects").json() == {"projects": []}


def test_only_the_owner_can_delete(secured, keys):
    private = keys[0]
    alice, bob = bearer(token(private, "user_alice")), bearer(token(private, "user_bob"))
    pid = new_project(secured, alice)
    assert send(secured, pid, SMALL, headers=alice).status_code == 200

    r = secured.delete(f"/api/v1/projects/{pid}", headers=bob)
    assert r.status_code == 404 and r.json() == {"error": "Project not found."}
    assert secured.get(f"/api/v1/projects/{pid}/status", headers=alice).json()["stage"] == "needs_answers"

    assert secured.delete(f"/api/v1/projects/{pid}", headers=alice).json() == {"deleted": True}
    assert secured.get("/api/v1/projects", headers=alice).json() == {"projects": []}


def test_purging_a_dataset_forgets_its_web_link_and_keeps_other_links(local, monkeypatch):
    from analyst_engine import remote

    engine = local.app.state.engine
    files = iter([b"a,b\n1,2\n3,4\n", b"a,b\n5,6\n7,8\n"])
    monkeypatch.setattr(remote, "fetch", lambda url, limit: (next(files), "orders.csv"))
    ids = []
    for name in ("one", "two"):
        r = local.post("/api/import-url", headers=H, json={
            "url": f"https://example.com/{name}.csv", "options": {"header": True}, "remember": True,
        })
        assert r.status_code == 200, r.text
        ids.append(r.json()["datasets"][0]["dataset_id"])

    assert engine.purge_dataset(ids[0]) is True
    left = engine.db.execute("SELECT project_id FROM analysis_records WHERE kind = 'source_link'").fetchall()
    assert left == [(ids[1],)]
