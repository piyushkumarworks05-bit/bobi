"""/api/v1 Ask your data: answers go through the engine's checked question path.

No real AI service is called: a scripted provider plays the model's three parts (read the
question into a plan, return the canonical query, word the result in fixed sentence shapes).
"""

import json

import pytest
from fastapi.testclient import TestClient

from analyst_engine.analysis.contracts import AnalysisConfig
from analyst_engine.api import create_app
from analyst_engine.product.ask import ASK_OFF, UNREACHABLE, VERIFY_FAILED

from test_product_api import H, SMALL, new_project, send

KEYS = ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANALYST_PROVIDER",
        "ANALYST_AUTH_ISSUER", "ANALYST_AUTH_JWKS_URL", "ANALYST_CORS_ORIGINS")


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def local(tmp_path):
    with TestClient(create_app(tmp_path / "db")) as c:
        yield c


class Scripted:
    """Answers like a well-behaved model, reading the real request the engine sends."""

    name, model = "scripted", "test"

    def __init__(self, measure="Total revenue", by="channel", explain=None, fail=None):
        self.measure, self.by, self.explain, self.fail = measure, by, explain, fail
        self.phases = []

    def complete(self, messages, json_schema):
        request = json.loads(messages[-1]["content"])
        phase, data = request["phase"], request["DATA"]
        self.phases.append(phase)
        if self.fail:
            from analyst_engine.errors import EngineError
            raise EngineError(self.fail)
        if phase == "interpret":
            ctx = data["context"]
            metric = next(i for i, m in ctx["confirmed_metrics"].items()
                          if m["spec"]["name"].startswith(self.measure))
            plan = {"status": "ready", "metric_id": metric, "tables": ["data"],
                    "interpretation": f"{self.measure}, split by {self.by}." if self.by else self.measure}
            if self.by:
                column = next(c["id"] for c in ctx["tables"]["data"]["schema"] if c["name"] == self.by)
                plan["group_by"] = [f"data.{column}"]
            return json.dumps(plan)
        if phase == "generate":
            return json.dumps({"language": "sql", "code": data["canonical_sql"]})
        if self.explain:
            return json.dumps(self.explain)
        if self.by:
            claim = {"label": "FACT", "text": "{{result.0.g0}}: {{result.0.value}}.",
                     "references": ["result.0.g0", "result.0.value"]}
        else:
            claim = {"label": "FACT", "text": "Total {{result.0.value}}.", "references": ["result.0.value"]}
        return json.dumps({"claims": [claim]})


def ready_project(client):
    pid = new_project(client)
    assert send(client, pid, SMALL).status_code == 200
    for q in client.get(f"/api/v1/projects/{pid}/questions").json()["questions"]:
        r = client.post(f"/api/v1/projects/{pid}/questions/{q['id']}/answer",
                        json={"option_id": q["recommended_option"], "apply_to_similar": False}, headers=H)
        assert r.status_code == 200, r.text
    assert client.post(f"/api/v1/projects/{pid}/confirm", headers=H).json() == {"status": "ready"}
    return pid


def ask(client, pid, message):
    return client.post(f"/api/v1/projects/{pid}/chat", json={"message": message}, headers=H)


def test_without_an_ai_key_ask_says_so_plainly(local):
    pid = ready_project(local)
    r = ask(local, pid, "What is total revenue by channel?")
    assert r.status_code == 200
    assert r.json() == {"text": ASK_OFF, "table": None, "chart": None, "label": None, "evidence_url": None}


def test_ask_waits_until_the_data_is_confirmed(local):
    pid = new_project(local)
    send(local, pid, SMALL)
    r = ask(local, pid, "What is total revenue?")
    assert r.status_code == 409 and "isn't ready" in r.json()["error"]


def test_empty_question_is_refused_plainly(local):
    pid = ready_project(local)
    r = ask(local, pid, "   ")
    assert r.status_code == 422 and r.json() == {"error": "Please fill in message."}


def test_a_grouped_question_gets_checked_numbers_a_chart_and_the_rows_behind(local):
    local.app.state.engine.analysis_config = AnalysisConfig(minimum_sample=1)
    pid = ready_project(local)
    fake = Scripted()
    local.app.state.analysis_provider_factory = lambda: fake
    r = ask(local, pid, "What is total revenue by channel?")
    assert r.status_code == 200, r.text
    body = r.json()
    assert fake.phases == ["interpret", "generate", "explain"]
    assert body["label"] == "fact"
    assert "How I read your question: Total revenue, split by channel." in body["text"]
    assert body["table"]["columns"] == ["channel", "Total revenue"]
    groups = {row[0]: row[1] for row in body["table"]["rows"]}
    # Spaces and capitals were fixed in review, so "Organic " and "organic" are one group.
    assert set(groups) == {"Email", "Organic"}
    assert body["text"].startswith(f"{body['table']['rows'][0][0]}: {body['table']['rows'][0][1]}.")
    chart = body["chart"]
    assert chart["type"] == "bar" and chart["x"] == [row[0] for row in body["table"]["rows"]]
    assert chart["series"][0]["labels"] == [row[1] for row in body["table"]["rows"]]
    evidence = local.get(body["evidence_url"].replace("/api/v1", "/api/v1", 1))
    assert evidence.status_code == 200
    rows = evidence.json()
    assert "revenue" in rows["columns"] and rows["rows"]
    assert rows["note"].startswith("Rows behind: What is total revenue by channel?")

    # The setup is recorded once and reused; the second question does not redo it.
    again = ask(local, pid, "What is total revenue by channel?")
    assert again.status_code == 200 and again.json()["table"] == body["table"]
    defs = local.app.state.engine.definitions(
        json.loads((local.app.state.projects._path(pid)).read_text())["analysis"]["project"])
    assert len([m for m in defs["metrics"] if m["spec"]["name"].startswith("Total revenue")]) == 1


def test_a_single_total_has_no_chart(local):
    local.app.state.engine.analysis_config = AnalysisConfig(minimum_sample=1)
    pid = ready_project(local)
    local.app.state.analysis_provider_factory = lambda: Scripted(by=None)
    body = ask(local, pid, "What is total revenue?").json()
    assert body["chart"] is None and body["table"]["columns"] == ["Total revenue"]
    assert body["text"].startswith(f"Total {body['table']['rows'][0][0]}.")


def test_too_few_rows_per_group_shows_no_number(local):
    # The default minimum is five rows per group; this small file has fewer.
    pid = ready_project(local)
    local.app.state.analysis_provider_factory = lambda: Scripted()
    body = ask(local, pid, "What is total revenue by channel?").json()
    assert body["table"] is None and body["chart"] is None and body["label"] is None
    assert "too few rows" in body["text"]


def test_an_explanation_with_made_up_numbers_is_blocked(local):
    local.app.state.engine.analysis_config = AnalysisConfig(minimum_sample=1)
    pid = ready_project(local)
    lie = {"claims": [{"label": "FACT", "text": "Revenue grew 40 percent.", "references": ["result.0.value"]}]}
    local.app.state.analysis_provider_factory = lambda: Scripted(explain=lie)
    body = ask(local, pid, "Did revenue grow?").json()
    assert body["text"] == VERIFY_FAILED and body["table"] is None


def test_an_unreachable_ai_service_reads_plainly(local):
    pid = ready_project(local)
    local.app.state.analysis_provider_factory = lambda: Scripted(
        fail="Provider request timed out; no result was committed.")
    body = ask(local, pid, "What is total revenue?").json()
    assert body["text"] == UNREACHABLE


def test_a_question_with_two_readings_asks_which_one(local):
    pid = ready_project(local)

    class TwoWays(Scripted):
        def complete(self, messages, json_schema):
            plan = json.loads(super().complete(messages, json_schema))
            plan["choices"] = ["revenue including returns", "revenue excluding returns"]
            return json.dumps(plan)

    local.app.state.analysis_provider_factory = lambda: TwoWays()
    body = ask(local, pid, "What is revenue by channel?").json()
    assert body["text"].startswith("Your question could mean more than one thing: revenue including returns;")
    assert body["table"] is None


def test_suggestions_come_from_the_columns(local):
    pid = ready_project(local)
    r = local.get(f"/api/v1/projects/{pid}/chat/suggestions")
    assert r.status_code == 200
    found = r.json()["suggestions"]
    assert 1 <= len(found) <= 4 and all(q.endswith("?") and " in data" not in q for q in found)
    assert any("revenue" in q for q in found)
