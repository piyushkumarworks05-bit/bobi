from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import converse

H = {"X-Review-Intent": "local-review"}
BASE = {("North", "A"): 100, ("North", "B"): 60, ("South", "A"): 90, ("South", "B"): 50}


def factor(d, south):
    if d.year == 2026 and d.month == 3 and south:
        return Decimal("0.5")  # South halves in March 2026
    return Decimal(1) + Decimal(d.month) / 100


def make_rows(start=date(2026, 1, 1), end=date(2026, 4, 30)):
    rows = ["day,region,product,amount,units"]
    truth = []
    d = start
    while d <= end:
        for (r, p), v in BASE.items():
            amt = (Decimal(v) * factor(d, r == "South")).quantize(Decimal("0.01"))
            rows.append(f"{d.isoformat()},{r},{p},{amt},{v // 10}")
            truth.append((d, r, p, amt))
        d += timedelta(days=1)
    return ("\n".join(rows) + "\n").encode(), truth


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def setup(
    client, start=date(2026, 1, 1), end=date(2026, 4, 30), dims=("region", "product"), run=False
):
    data, truth = make_rows(start, end)
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("s.csv", data)},
        data={"options": '{"header":true}'},
    )
    ds = r.json()["datasets"][0]["dataset_id"]
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "C", "tables": {"s": ds}, "actor": "P"}
    ).json()["id"]
    s = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    t = s["tables"][0]
    ids = {
        c["name"]: c["id"]
        for c in client.get(f"/api/analysis/projects/{p}/experiment/setup").json()["tables"][0][
            "columns"
        ]
    }
    mapping = {
        "table": "s",
        **{k: v for k, v in t["suggested"].items() if k not in ("dimensions", "customer")},
        "customer": None,
        "dimensions": [ids[d] for d in dims],
        "measure_kind": "money",
    }
    cf = client.post(
        f"/api/analysis/projects/{p}/briefing/confirm",
        headers=H,
        json={
            "actor": "P",
            "confirmed": True,
            "approve_versions": True,
            "context": {"currency": "₹"},
            "mapping": mapping,
        },
    )
    assert cf.status_code == 200, cf.text
    if run:
        assert (
            client.post(
                f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "P"}
            ).status_code
            == 200
        )
    return p, truth


def ask(client, p, text):
    r = client.post(
        f"/api/analysis/projects/{p}/chat", headers=H, json={"actor": "P", "message": text}
    )
    assert r.status_code == 200, r.text
    return r.json()


def alltext(reply):
    return " ".join(
        f["text"] + " " + " ".join(o["text"] for o in f["options"]) for f in reply["findings"]
    )


def month_total(truth, m, region=None):
    return sum(a for d, r, _p, a in truth if d.month == m and (region is None or r == region))


def test_why_did_march_fall_is_exact_and_verified(client):
    p, truth = setup(client)
    r = ask(client, p, "Why did sales drop in March?")
    assert r["status"] == "answered" and r["intent"] == "change"
    assert r["verification"]["status"] == "VERIFIED" and all(
        c["ok"] for c in r["verification"]["checks"]
    )
    text = alltext(r)
    feb, mar = month_total(truth, 2), month_total(truth, 3)
    assert f"{feb:,.0f}" in text and f"{mar:,.0f}" in text and "fell" in text
    south_drop = month_total(truth, 2, "South") - month_total(truth, 3, "South")
    movers = next(f for f in r["findings"] if f["id"] == "movers-0")
    assert (
        movers["text"].index("South") < movers["text"].index("North")
        and f"{south_drop:,.0f}" in movers["text"]
    )
    assert any("Feb 2026" in a and "Mar 2026" in a for a in r["assumptions"])
    assert "does not show why" in text


def test_asking_the_wrong_direction_is_corrected(client):
    p, _ = setup(client)
    r = ask(client, p, "Why did sales rise in February?")
    assert r["status"] == "answered" and "went down rather than up" in alltext(r)


def test_two_months_and_unknown_month(client):
    p, truth = setup(client)
    r = ask(client, p, "compare April and January")
    assert r["status"] == "answered" and f"{month_total(truth, 1):,.0f}" in alltext(r)
    r = ask(client, p, "why did sales change in November 2026")
    assert r["status"] == "cannot" and "no November 2026" in r["message"]


def test_a_partly_covered_month_is_refused(client):
    p, _ = setup(client, end=date(2026, 4, 12))
    r = ask(client, p, "why did April change")
    assert r["status"] == "cannot" and "partly covered" in r["message"]


def test_follow_up_by_other_column_keeps_the_periods(client):
    p, _ = setup(client)
    ask(client, p, "Why did sales drop in March?")
    r = ask(client, p, "and by product?")
    assert r["status"] == "answered" and r["intent"] == "change"
    assert [f["id"] for f in r["findings"] if f["id"].startswith("movers")] == ["movers-1"]
    assert any("Same periods as before" in a for a in r["assumptions"])


def test_ranking_asks_which_column_then_answers_exactly(client):
    p, truth = setup(client)
    r = ask(client, p, "which is the best?")
    assert r["status"] == "needs_input" and {o["label"] for o in r["options"]} == {
        "Region",
        "Product",
    }
    r = ask(client, p, r["options"][0]["message"])
    assert r["status"] == "answered" and r["verification"]["status"] == "VERIFIED"
    north = sum(a for _d, rg, _p, a in truth if rg == "North")
    assert "North" in r["findings"][0]["text"] and f"{north:,.0f}" in r["findings"][0]["text"]


def test_lowest_in_a_month(client):
    p, truth = setup(client)
    r = ask(client, p, "which region was lowest in March?")
    f = r["findings"][0]["text"]
    assert r["status"] == "answered" and "lowest" in f and f.index("South") < f.index("North")
    assert f"{month_total(truth, 3, 'South'):,.0f}" in f


def test_quotes_need_the_briefing_then_come_from_it(client):
    p, _ = setup(client)
    r = ask(client, p, "give me a summary")
    assert r["status"] == "needs_action" and r["action"] == {"run": "briefing"}
    assert (
        client.post(
            f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "P"}
        ).status_code
        == 200
    )
    r = ask(client, p, "give me a summary")
    assert r["status"] == "answered" and any(f["id"] == "headline" for f in r["findings"])
    r = ask(client, p, "what is the trend?")
    assert r["status"] == "answered" and r["findings"][0]["id"] == "trend"


def test_unknown_empty_and_relationship(client):
    p, _ = setup(client)
    r = ask(client, p, "tell me a joke about bananas")
    assert r["status"] == "cannot" and r["options"]
    assert ask(client, p, "   ")["status"] == "cannot"
    r = ask(client, p, "is there a correlation between price and units?")
    assert r["status"] == "needs_action" and r["action"] == {"open": "stats"}


def test_no_setup_yet_asks_for_setup(client):
    data, _ = make_rows()
    ds = client.post(
        "/api/import",
        headers=H,
        files={"file": ("s.csv", data)},
        data={"options": '{"header":true}'},
    ).json()["datasets"][0]["dataset_id"]
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "C", "tables": {"s": ds}, "actor": "P"}
    ).json()["id"]
    r = ask(client, p, "why did sales drop")
    assert r["status"] == "needs_action" and r["action"] == {"open": "setup"}


def test_tampered_numbers_are_blocked(client, monkeypatch):
    p, _ = setup(client)
    orig = converse.explain_change

    def bad(*a, **k):
        r = orig(*a, **k)
        r["movers"][0][0]["after"] += 5
        return r

    monkeypatch.setattr(converse, "explain_change", bad)
    r = ask(client, p, "why did sales drop in March")
    assert (
        r["status"] == "blocked"
        and r["findings"] == []
        and r["verification"]["status"] == "BLOCKED"
    )


def test_year_over_year(client):
    p, _ = setup(client, start=date(2025, 1, 1), end=date(2026, 4, 30))
    r = ask(client, p, "why did March 2026 change compared to last year")
    assert r["status"] == "answered" and "Mar 2025" in alltext(r)


def test_history_is_kept_and_can_be_cleared(client):
    p, _ = setup(client)
    ask(client, p, "which region is highest?")
    h = client.get(f"/api/analysis/projects/{p}/chat").json()["messages"]
    assert [m["role"] for m in h] == ["user", "assistant"]
    assert client.post(
        f"/api/analysis/projects/{p}/chat/clear", headers=H, json={"actor": "P"}
    ).json() == {"messages": []}
    long = ask(client, p, "why " * 1000)
    assert len(client.get(f"/api/analysis/projects/{p}/chat").json()["messages"][0]["text"]) <= 500
    assert long["status"] in ("answered", "cannot")


def test_may_is_not_a_month_unless_used_like_one():
    periods = []
    assert converse.mentions_periods("it may rise", periods, "month") == ([], [], [])
