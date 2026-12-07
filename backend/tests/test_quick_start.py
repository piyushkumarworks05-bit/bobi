from fastapi.testclient import TestClient

from analyst_engine.analysis import FakeProvider
from analyst_engine.analysis.contracts import AnalysisConfig
from analyst_engine.api import create_app

H = {"X-Review-Intent": "local-review"}
ORDERS = b"order_id,customer_id,amount,order_date,status,discount_pct\n" + b"".join(
    f"{i},{'C%d' % (i % 4 + 1)},{10 + i}.50,2026-01-{i % 27 + 1:02d},{'paid' if i % 5 else 'refunded'},{i % 3}\n".encode()
    for i in range(1, 31)
)
CUSTOMERS = b"customer_id,city\nC1,Pune\nC2,Delhi\nC3,Pune\nC4,Goa\n"
CUSTOMERS_PARTIAL = b"customer_id,city\nC1,Pune\nC2,Delhi\n"


def upload(client, name, data):
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": (name, data, "text/csv")},
        data={"options": '{"header":true}'},
    )
    assert r.status_code == 200, r.text
    return r.json()["datasets"][0]


def project(client, files):
    tables, datasets = {}, {}
    for i, (name, data) in enumerate(files):
        ds = upload(client, name, data)
        tables[f"t{i}"] = ds["dataset_id"]
        datasets[f"t{i}"] = ds
    p = client.post(
        "/api/analysis/projects",
        headers=H,
        json={"name": "Quick", "tables": tables, "actor": "Reviewer"},
    ).json()
    return p, datasets


def approve(client, p, datasets):
    for alias, ds in datasets.items():
        assert (
            client.post(
                f"/api/analysis/projects/{p['id']}/versions/approve",
                headers=H,
                json={
                    "table": alias,
                    "version": ds["version_id"],
                    "actor": "Reviewer",
                    "confirmed": True,
                },
            ).status_code
            == 200
        )


def test_suggestions_are_sensible_and_make_no_changes(tmp_path):
    with TestClient(create_app(tmp_path / "s")) as client:
        p, datasets = project(client, [("orders.csv", ORDERS)])
        plan = client.get(f"/api/analysis/projects/{p['id']}/quick-start").json()
        titles = {i["title"] for i in plan["suggestions"]}
        assert "Row count · t0" in titles
        assert "Total amount · t0" in titles
        assert not any("order id" in t.lower() or "discount" in t.lower() for t in titles)
        skipped = {s["column"]: s["reason"] for s in plan["skipped_columns"]}
        assert "order_id" in skipped and "discount_pct" in skipped
        assert any("by status" in q for q in plan["starter_questions"])
        assert any("by month" in q for q in plan["starter_questions"])
        assert plan["approvals_needed"] and plan["tables"]["t0"]["rows"] == 30
        total = next(i for i in plan["suggestions"] if i["title"] == "Total amount · t0")
        assert total["spec"]["aggregate"] == "sum" and not total["spec"].get("filters")
        assert (
            "no filters" in total["plain_language"].lower()
            or "all rows" in total["plain_language"].lower()
        )
        # Looking is read-only: no definitions exist yet.
        defs = client.get(f"/api/analysis/projects/{p['id']}/definitions").json()
        assert defs["metrics"] == [] and defs["joins"] == []


def test_apply_requires_explicit_confirmation_and_known_ids(tmp_path):
    with TestClient(create_app(tmp_path / "s")) as client:
        p, datasets = project(client, [("orders.csv", ORDERS)])
        base = f"/api/analysis/projects/{p['id']}/quick-start/apply"
        r = client.post(base, headers=H, json={"actor": "Reviewer", "confirmed": False})
        assert r.status_code == 422
        r = client.post(base, headers=H, json={"actor": "Reviewer"})
        assert r.status_code == 422
        r = client.post(
            base, headers=H, json={"actor": "Reviewer", "confirmed": True, "item_ids": ["nope"]}
        )
        assert r.status_code == 422 and "Unknown suggestion" in r.json()["error"]
        assert client.post(base, json={"actor": "R", "confirmed": True}).status_code == 403
        defs = client.get(f"/api/analysis/projects/{p['id']}/definitions").json()
        assert defs["metrics"] == []


def test_apply_confirms_defaults_is_idempotent_and_audited(tmp_path):
    with TestClient(create_app(tmp_path / "s")) as client:
        p, datasets = project(client, [("orders.csv", ORDERS)])
        base = f"/api/analysis/projects/{p['id']}/quick-start"
        first = client.post(
            base + "/apply",
            headers=H,
            json={"actor": "Reviewer", "confirmed": True, "approve_versions": True},
        ).json()
        assert first["applied"] and not first["failed"] and first["approved_versions"]
        defs = client.get(f"/api/analysis/projects/{p['id']}/definitions").json()["metrics"]
        assert {d["status"] for d in defs} == {"confirmed"}
        assert all(d["confirmed_by"] == "Reviewer" for d in defs)
        assert all(d["spec"]["filters"] == [] for d in defs)  # nothing guessed
        again = client.post(
            base + "/apply",
            headers=H,
            json={"actor": "Reviewer", "confirmed": True},
        ).json()
        assert again["applied"] == []  # already-defined items are not selected by default
        plan = client.get(base).json()
        assert plan["approvals_needed"] == []
        assert all(
            i["already_defined"]
            for i in plan["suggestions"]
            if i["kind"] == "metric" and "count" in i["id"]
        )
        events = client.get(f"/api/datasets/{datasets['t0']['dataset_id']}/audit").json()
        names = (
            [e["event"] for e in events["events"]]
            if isinstance(events, dict)
            else [e["event"] for e in events]
        )
        assert "quick_start_applied" in names and "analysis_definition_confirmed" in names


def test_confirmed_quick_definitions_answer_a_real_question(tmp_path):
    with TestClient(create_app(tmp_path / "s")) as client:
        client.app.state.engine.analysis_config = AnalysisConfig(minimum_sample=1)
        p, datasets = project(client, [("orders.csv", ORDERS)])
        client.post(
            f"/api/analysis/projects/{p['id']}/quick-start/apply",
            headers=H,
            json={"actor": "Reviewer", "confirmed": True, "approve_versions": True},
        )
        defs = client.get(f"/api/analysis/projects/{p['id']}/definitions").json()["metrics"]
        metric = next(d for d in defs if d["spec"]["name"] == "Total amount · t0")
        status_col = next(
            c["id"]
            for c in client.get(f"/api/datasets/{datasets['t0']['dataset_id']}/profile").json()[
                "columns"
            ]
            if c["name"] == "status"
        )
        plan = {
            "status": "ready",
            "metric_id": metric["id"],
            "tables": ["t0"],
            "group_by": [f"t0.{status_col}"],
            "interpretation": "Total amount by status.",
        }
        client.app.state.analysis_provider_factory = lambda: FakeProvider([plan])
        q = client.post(
            f"/api/analysis/projects/{p['id']}/ask",
            headers=H,
            json={"question": "Total amount by status?", "actor": "Reviewer"},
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
            headers=H,
            json={"actor": "Reviewer", "confirmed": True},
        ).json()
        assert r["status"] in ("preliminary", "verified")
        assert len(r["result"]) == 2  # paid and refunded


def test_join_suggested_only_when_safe(tmp_path):
    with TestClient(create_app(tmp_path / "s")) as client:
        p, datasets = project(client, [("orders.csv", ORDERS), ("customers.csv", CUSTOMERS)])
        plan = client.get(f"/api/analysis/projects/{p['id']}/quick-start").json()
        joins = [i for i in plan["suggestions"] if i["kind"] == "join"]
        assert len(joins) == 1
        j = joins[0]
        assert j["spec"]["left"] == "t0" and j["spec"]["right"] == "t1"
        assert j["spec"]["cardinality"] == "many_to_one" and j["evidence"]["orphans"] == 0
        assert j["default_selected"] and j["needs_decision"] is None
        applied = client.post(
            f"/api/analysis/projects/{p['id']}/quick-start/apply",
            headers=H,
            json={"actor": "Reviewer", "confirmed": True},
        ).json()
        assert any(a["id"] == j["id"] for a in applied["applied"])
        assert (
            client.get(f"/api/analysis/projects/{p['id']}/definitions").json()["joins"][0]["status"]
            == "confirmed"
        )


def test_partial_join_needs_a_decision_and_is_not_preselected(tmp_path):
    with TestClient(create_app(tmp_path / "s")) as client:
        p, _ = project(client, [("orders.csv", ORDERS), ("customers.csv", CUSTOMERS_PARTIAL)])
        plan = client.get(f"/api/analysis/projects/{p['id']}/quick-start").json()
        j = next(i for i in plan["suggestions"] if i["kind"] == "join")
        assert j["evidence"]["orphans"] > 0 and j["needs_decision"]
        assert j["default_selected"] is False and j["confidence"] == "low"


def test_duplicate_right_key_is_never_suggested(tmp_path):
    dup = b"customer_id,city\nC1,Pune\nC1,Delhi\nC2,Goa\nC3,Goa\nC4,Goa\n"
    with TestClient(create_app(tmp_path / "s")) as client:
        p, _ = project(client, [("orders.csv", ORDERS), ("customers.csv", dup)])
        plan = client.get(f"/api/analysis/projects/{p['id']}/quick-start").json()
        assert not [i for i in plan["suggestions"] if i["kind"] == "join"]


def test_ambiguous_dates_do_not_get_time_questions_and_hostile_names_are_data(tmp_path):
    rows = b"".join(
        f"{i},{i}/{(i % 11) + 1}/2026,Region <b>{i % 3}</b>\n".encode() for i in range(1, 25)
    )
    data = b"amount,day,region\n" + rows
    with TestClient(create_app(tmp_path / "s")) as client:
        p, _ = project(client, [("x.csv", data)])
        plan = client.get(f"/api/analysis/projects/{p['id']}/quick-start").json()
        assert not any("by month" in q for q in plan["starter_questions"])


def test_quick_start_is_scoped_to_the_signed_in_user(tmp_path):
    with TestClient(create_app(tmp_path / "s", require_login=True)) as client:
        accounts = client.app.state.accounts
        accounts.create_user("alice", "long enough password")
        accounts.create_user("bob", "long enough password")
        client.post(
            "/api/auth/login",
            headers=H,
            json={"username": "alice", "password": "long enough password"},
        )
        p, _ = project(client, [("orders.csv", ORDERS)])
        assert client.get(f"/api/analysis/projects/{p['id']}/quick-start").status_code == 200
        client.cookies.clear()
        client.post(
            "/api/auth/login",
            headers=H,
            json={"username": "bob", "password": "long enough password"},
        )
        assert client.get(f"/api/analysis/projects/{p['id']}/quick-start").status_code in (
            404,
            409,
            422,
        )
        r = client.post(
            f"/api/analysis/projects/{p['id']}/quick-start/apply",
            headers=H,
            json={"actor": "bob", "confirmed": True},
        )
        assert r.status_code in (404, 409, 422)


def test_quick_script_is_served():
    from analyst_engine.api import create_app as make
    import tempfile

    with tempfile.TemporaryDirectory() as d, TestClient(make(d)) as client:
        assert "Confirm selected definitions" in client.get("/quick.js").text
        assert 'src="/quick.js"' in client.get("/").text
