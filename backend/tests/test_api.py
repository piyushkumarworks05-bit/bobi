import json

import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app

HEADERS = {"X-Review-Intent": "local-review"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "db")) as c:
        yield c


def upload(client, content=b"id,amount\n001,0.1\n002,0.2\n"):
    response = client.post(
        "/api/import",
        headers=HEADERS,
        files={"file": ("input.csv", content, "text/csv")},
        data={"options": json.dumps({"header": True})},
    )
    assert response.status_code == 200, response.text
    return response.json()["datasets"][0]


def test_ui_and_api_docs_are_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Understand first. Analyze later." in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/openapi.json").status_code == 200


def test_uncertain_import_returns_question_and_no_dataset(client):
    response = client.post("/api/import", headers=HEADERS, files={"file": ("a.csv", b"a,b\n1,2\n")})
    assert response.status_code == 422
    assert response.json()["clarification_required"] is True
    assert response.json()["details"]["question"] == "header"
    assert client.get("/api/datasets").json() == []


def test_bad_options_and_unknown_keys_rejected(client):
    for options in ('{"header":"false"}', '{"unknown":true}', "not json", '{"header_row":true}'):
        response = client.post(
            "/api/import",
            headers=HEADERS,
            files={"file": ("a.csv", b"a\n1\n")},
            data={"options": options},
        )
        assert response.status_code == 422
    assert client.get("/api/datasets").json() == []


def test_end_to_end_import_profile_preview_approval_rows_audit_and_restore(client):
    original = b"id,amount\n001,0.1\n002,0.2\n"
    ds = upload(client, original)
    did = ds["dataset_id"]
    profile = client.get(f"/api/datasets/{did}/profile").json()
    assert profile["columns"][1]["numeric"]["sum"] == "0.3"
    assert profile["lineage"]["storage_sql"].startswith("SELECT")
    response = client.post(
        f"/api/datasets/{did}/proposals",
        headers=HEADERS,
        json={
            "base_version": ds["version_id"],
            "steps": [
                {
                    "op": "scale",
                    "column": "c0002",
                    "args": {"factor": "100"},
                    "reason": "Reviewer confirms units",
                }
            ],
        },
    )
    assert response.status_code == 200
    p = response.json()
    assert p["after"]["columns"]["c0002"]["numeric"]["sum"] == "30.0"
    decision = f"/api/proposals/{p['proposal_id']}/decision"
    assert (
        client.post(
            decision, headers=HEADERS, json={"decision": "apply", "actor": "Junior"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            decision,
            headers=HEADERS,
            json={"decision": "apply", "actor": "Junior", "confirmed": "true"},
        ).status_code
        == 422
    )
    approved = client.post(
        decision, headers=HEADERS, json={"decision": "apply", "actor": "Junior", "confirmed": True}
    )
    assert approved.status_code == 200
    version = approved.json()["version_id"]
    assert (
        client.post(
            decision,
            headers=HEADERS,
            json={"decision": "apply", "actor": "Junior", "confirmed": True},
        ).status_code
        == 409
    )
    rows = client.get(f"/api/datasets/{did}/rows", params={"row_id": "r00000001"}).json()
    assert rows["total"] == 1 and rows["rows"][0]["c0002"] == "10.0"
    old = client.get(f"/api/datasets/{did}/rows", params={"version": ds["version_id"]}).json()
    assert old["rows"][0]["c0002"] == "0.1"
    assert client.get(f"/api/datasets/{did}/original").content == original
    assert len(client.get(f"/api/datasets/{did}/audit.json").json()) == 2
    restored = client.post(
        f"/api/datasets/{did}/restore",
        headers=HEADERS,
        json={
            "base_version": version,
            "target_version": ds["version_id"],
            "actor": "Senior",
            "reason": "Undo scaling",
            "confirmed": True,
        },
    )
    assert restored.status_code == 200
    assert client.get(f"/api/datasets/{did}/rows").json()["rows"][0]["c0002"] == "0.1"
    assert len(client.get(f"/api/datasets/{did}/audit").json()) == 3


def test_missing_resource_and_invalid_pagination(client):
    assert client.get("/api/datasets/none/profile").status_code == 422
    ds = upload(client)["dataset_id"]
    assert client.get(f"/api/datasets/{ds}/rows?limit=1001").status_code == 422
    assert client.get(f"/api/datasets/{ds}/rows?offset=-1").status_code == 422


def test_cross_origin_and_simple_form_writes_blocked(client):
    assert client.post("/api/import", files={"file": ("a.csv", b"a\n1")}).status_code == 403
    assert (
        client.post(
            "/api/import",
            headers={**HEADERS, "Origin": "https://other.example"},
            files={"file": ("a.csv", b"a\n1")},
        ).status_code
        == 403
    )
    assert client.get("/", headers={"Host": "attacker.example"}).status_code == 400


def test_uploaded_html_names_and_formula_strings_remain_data(client):
    ds = upload(client, b"<script>alert(1)</script>,value\n=HYPERLINK(1),12\n")
    result = client.get(f"/api/datasets/{ds['dataset_id']}/rows").json()
    assert result["columns"][0]["name"] == "<script>alert(1)</script>"
    assert result["rows"][0]["c0001"] == "=HYPERLINK(1)"


def test_generated_code_and_insights_endpoints_do_not_exist(client):
    assert client.post("/api/execute", headers=HEADERS, json={"code": "1+1"}).status_code == 404
    assert client.get("/api/insights").status_code == 404
