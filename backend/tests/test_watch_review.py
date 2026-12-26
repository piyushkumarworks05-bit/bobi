import datetime as dt

import pytest
from fastapi.testclient import TestClient

from analyst_engine import watch
from analyst_engine.api import create_app
from test_deeper import brief, csv_of, monthly
from test_sources_and_narrative import CSV, H, Handler, server  # noqa: F401


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def start(client, server, **kw):  # noqa: F811
    first = client.post(
        "/api/import-url",
        headers=H,
        json={"url": server + "/data.csv", "options": {"header": True}, "remember": True},
    ).json()
    ds = first["datasets"][0]["dataset_id"]
    r = client.put(
        "/api/watches",
        headers=H,
        json={"dataset": ds, "every_hours": 24, "alert_pct": kw.get("pct", 20), "actor": "P"},
    )
    assert r.status_code == 200, r.text
    return ds


def engine_of(client):
    return client.app.state.engine


def later(hours):
    return dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)


def test_nothing_runs_before_it_is_due_and_an_unchanged_file_makes_no_alert(client, server):  # noqa: F811
    ds = start(client, server)
    e = engine_of(client)
    assert watch.run_due(e)["ran"] == []
    out = watch.run_due(e, later(25))
    assert out["ran"][0]["status"] == "unchanged" and out["ran"][0]["alert"] is None
    assert client.get("/api/alerts", headers=H).json()["alerts"] == []
    assert client.get("/api/watches", headers=H).json()["watches"][0]["origin"] == ds


def test_big_row_change_and_column_change_raise_alerts_but_do_not_swap_anything(client, server):  # noqa: F811
    ds = start(client, server, pct=5)
    e = engine_of(client)
    Handler.routes["/data.csv"] = (
        200,
        {"Content-Type": "text/csv"},
        CSV + b"".join(f"{900 + i},2026-03-30,N,5\n".encode() for i in range(30)),
    )
    out = watch.run_due(e, later(25))["ran"][0]
    assert out["status"] == "needs_review" and out["alert"]
    a = client.get("/api/alerts", headers=H).json()["alerts"][0]
    assert (
        "row count moved" in a["reason"] and a["detail"]["rows_after"] > a["detail"]["rows_before"]
    )
    w = client.get("/api/watches", headers=H).json()["watches"][0]
    assert w["dataset"] != ds and w["origin"] == ds  # now follows the newest download
    Handler.routes["/data.csv"] = (
        200,
        {"Content-Type": "text/csv"},
        b"order_id,when,amount\n1,2026-01-01,5\n",
    )
    out = watch.run_due(e, later(50))["ran"][0]
    assert "columns changed" in client.get("/api/alerts", headers=H).json()["alerts"][0]["reason"]
    ack = client.post(f"/api/alerts/{out['alert']}/acknowledge", headers=H, json={"actor": "Q"})
    assert ack.status_code == 200 and all(
        a["id"] != out["alert"] for a in client.get("/api/alerts", headers=H).json()["alerts"]
    )


def test_a_failing_link_becomes_an_alert_not_a_crash(client, server):  # noqa: F811
    start(client, server)
    Handler.routes["/data.csv"] = (404, {}, b"")
    out = watch.run_due(engine_of(client), later(25))["ran"][0]
    assert out["status"] == "failed"
    a = client.get("/api/alerts", headers=H).json()["alerts"][0]
    assert a["level"] == "problem" and a["reason"].startswith("The scheduled refresh failed")


def test_watch_rules(client, server):  # noqa: F811
    assert (
        client.put(
            "/api/watches", headers=H, json={"dataset": "nope", "every_hours": 24, "actor": "P"}
        ).status_code
        >= 400
    )
    ds = start(client, server)
    assert (
        client.put(
            "/api/watches", headers=H, json={"dataset": ds, "every_hours": 0, "actor": "P"}
        ).status_code
        >= 400
    )
    assert (
        client.put(
            "/api/watches", headers=H, json={"dataset": ds, "every_hours": 24, "actor": "P", "x": 1}
        ).status_code
        >= 400
    )
    client.post(f"/api/watches/{ds}/stop", headers=H, json={"actor": "P"})
    assert watch.run_due(engine_of(client), later(25), run_all=True)["ran"] == []
    # the run-due endpoint works over the API too
    assert client.post("/api/watches/run-due", headers=H).status_code == 200


def test_run_due_is_limited_per_call(client, server):  # noqa: F811
    e = engine_of(client)
    for i in range(7):
        ds = client.post(
            "/api/import-url",
            headers=H,
            json={"url": server + f"/data.csv?{i}", "options": {"header": True}, "remember": True},
        ).json()["datasets"][0]["dataset_id"]
        client.put("/api/watches", headers=H, json={"dataset": ds, "every_hours": 1, "actor": "P"})
    out = watch.run_due(e, later(2))
    assert len(out["ran"]) == watch.MAX_PER_RUN and out["waiting"] == 2


# ---------- reviewer sign-off ----------


def project_id(client):
    return client.get("/api/analysis/projects").json()[-1]["id"]


def make_briefing(client):
    b = brief(client, csv_of(monthly([100, 120, 130, 150])))
    assert b["verification"]["status"] == "VERIFIED"
    return project_id(client)


def post(client, p, what, **body):
    return client.post(f"/api/analysis/projects/{p}/briefing/review/{what}", headers=H, json=body)


def test_a_second_person_must_approve(client):
    p = make_briefing(client)
    assert (
        client.get(f"/api/analysis/projects/{p}/briefing/review").json()["status"]
        == "not_requested"
    )
    assert (
        post(client, p, "decision", actor="B", approve=True).status_code >= 400
    )  # nothing requested yet
    assert (
        post(client, p, "request", actor="Asha", note="please check").json()["status"]
        == "requested"
    )
    same = post(client, p, "decision", actor=" asha ", approve=True)
    assert same.status_code >= 400 and "second person" in same.text
    assert (
        post(client, p, "decision", actor="Ben", approve=False).status_code >= 400
    )  # needs a reason
    ok = post(client, p, "decision", actor="Ben", approve=True, note="numbers match the ledger")
    assert ok.json()["status"] == "approved" and ok.json()["decided_by"] == "Ben"
    assert (
        post(client, p, "decision", actor="Cy", approve=False, note="x").status_code >= 400
    )  # already decided
    assert client.get(f"/api/analysis/projects/{p}/briefing/review").json()["status"] == "approved"


def test_changes_requested_and_stale_after_a_new_run(client):
    p = make_briefing(client)
    post(client, p, "request", actor="Asha")
    r = post(client, p, "decision", actor="Ben", approve=False, note="Check March")
    assert r.json()["status"] == "changes_requested"
    post(client, p, "request", actor="Asha")
    post(client, p, "decision", actor="Ben", approve=True)
    import time

    time.sleep(1.1)
    assert (
        client.post(
            f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "P"}
        ).status_code
        == 200
    )
    assert client.get(f"/api/analysis/projects/{p}/briefing/review").json()["status"] == "stale"
    assert post(client, p, "decision", actor="Cy", approve=True).status_code >= 400
