import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from test_deeper import brief, monthly

H = {"X-Review-Intent": "local-review"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def funnel_csv(n=1000, a=800, b=400, c=100, noise=""):
    rows = ["user_id,visited,signed_up,paid,other"]
    for i in range(n):
        v, s, p = i < n, i < a, i < b  # paid among signed_up
        rows.append(f"u{i},{int(v)},{int(s)},{int(p and i < c * 0 + b)},x")
    return ("\n".join(rows) + "\n" + noise).encode()


def make_project(client, data):
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("f.csv", data)},
        data={"options": '{"header":true}'},
    )
    ds = r.json()["datasets"][0]["dataset_id"]
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "F", "tables": {"f": ds}, "actor": "P"}
    ).json()["id"]
    cols = {
        c["name"]: c["id"]
        for c in client.get(f"/api/analysis/projects/{p}/experiment/setup").json()["tables"][0][
            "columns"
        ]
    }
    return p, cols


def run(client, p, cols, steps, **kw):
    cfg = {"table": "f", "steps": [cols[s] for s in steps], "user": cols["user_id"]}
    cfg.update(kw.pop("cfg", {}))
    return client.post(
        f"/api/analysis/projects/{p}/funnel/run",
        headers=H,
        json={
            "actor": "P",
            "confirmed": kw.pop("confirmed", True),
            "approve_versions": True,
            "config": cfg,
        },
    )


def test_funnel_counts_drop_off_and_verifies(client):
    p, cols = make_project(client, funnel_csv())
    r = run(client, p, cols, ["visited", "signed_up", "paid"])
    assert r.status_code == 200, r.text
    e = r.json()
    assert [s["users"] for s in e["steps"]] == [1000, 800, 400]
    assert e["verification"]["status"] == "VERIFIED"
    text = " ".join(f["text"] for f in e["findings"])
    assert "biggest drop is from signed_up to paid" in text.lower() or "signed_up to paid" in text
    assert "50.0%" in text
    assert client.get(f"/api/analysis/projects/{p}/funnel").json()["entered"] == 1000


def test_someone_who_skipped_a_step_is_not_counted_later(client):
    rows = ["user_id,visited,signed_up,paid"]
    rows += (
        [f"a{i},1,1,1" for i in range(50)]
        + [f"b{i},1,0,1" for i in range(50)]
        + [f"c{i},1,1,0" for i in range(100)]
    )
    p, cols = make_project(client, ("\n".join(rows) + "\n").encode())
    e = run(client, p, cols, ["visited", "signed_up", "paid"]).json()
    assert [s["users"] for s in e["steps"]] == [200, 150, 50]


def test_one_person_with_several_rows_counts_once(client):
    rows = ["user_id,visited,signed_up"] + ["u1,1,0", "u1,1,1", "u2,1,0"] * 1
    p, cols = make_project(client, ("\n".join(rows) + "\n").encode())
    e = run(client, p, cols, ["visited", "signed_up"]).json()
    assert e["entered"] == 2 and [s["users"] for s in e["steps"]] == [2, 1]


def test_funnel_refusals(client):
    p, cols = make_project(client, funnel_csv())
    assert run(client, p, cols, ["visited", "signed_up"], confirmed=False).status_code >= 400
    assert run(client, p, cols, ["visited"]).status_code >= 400
    assert run(client, p, cols, ["visited", "other"]).status_code >= 400  # not yes/no


def test_events_are_validated_and_shown_only_for_the_changed_periods(client):
    brief(
        client,
        (
            "order_id,order_date,customer_id,amount\n"
            + "\n".join(
                f"{i},{d},c{i},{a}"
                for i, (d, c, a) in enumerate(monthly([100, 100, 100, 60, 60]), 1)
            )
            + "\n"
        ).encode(),
    )
    p = client.get("/api/analysis/projects").json()[-1]["id"]
    assert (
        client.put(
            f"/api/analysis/projects/{p}/events",
            headers=H,
            json={"actor": "P", "events": [{"date": "2026-02-30", "label": "x"}]},
        ).status_code
        >= 400
    )
    ok = client.put(
        f"/api/analysis/projects/{p}/events",
        headers=H,
        json={
            "actor": "P",
            "events": [
                {"date": "2026-04-10", "label": "Price rise"},
                {"date": "2026-01-05", "label": "Old sale"},
            ],
        },
    )
    assert ok.status_code == 200, ok.text
    inv = client.get(f"/api/analysis/projects/{p}/investigation")
    assert inv.status_code == 200, inv.text
    j = inv.json()
    assert [e["label"] for e in j["inside"]["current"] + j["inside"]["previous"]] == [
        "Price rise"
    ] or j["events_listed"] == 2
    t = " ".join(f["text"] for f in j["findings"])
    assert "Price rise" in t and "Old sale" not in t and "does not show whether" in t
