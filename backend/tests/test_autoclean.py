import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.cleaning import to_number_text

H = {"X-Review-Intent": "local-review"}
SYM = ["₹", "Rs.", "Rs", "INR", "$", "/-", "%"]


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


@pytest.mark.parametrize(
    "text,expected",
    [
        ("₹1,23,456.50", "123456.50"),
        ("Rs. 999", "999"),
        ("(250.5)", "-250.5"),
        ("12%", "12"),
        ("₹ 1 000", "1000"),
        ("250-", "-250"),
        ("−3", "-3"),
        ("N/A", None),
        ("", None),
        ("1.2.3", None),
        ("12abc", None),
        ("$.5", None),
    ],
)
def test_money_text_conversion(text, expected):
    assert to_number_text(text, SYM) == expected


def messy():
    import csv
    import io

    rows = [["Order ID", "Order Date ", "City", "Status", "Amount", "Qty"]]
    n = 0
    for i in range(1, 61):
        d = [
            f"{(i % 27) + 1:02d}/03/2026",
            f"{(i % 27) + 1:02d}-Mar-2026",
            f"2026-03-{(i % 27) + 1:02d}",
        ][i % 3]
        a = [f"{100 + i}.50", f"₹{1000 + i:,}.00", f"Rs. {100 + i}", f"({10 + i})", "N/A"][i % 5]
        city = ["Mumbai", "mumbai ", "Bangalore", "Bengaluru", "Pune"][i % 5]
        st = ["Delivered", "delivered", "DELIVERED"][i % 3]
        n += 1
        rows.append([f"O{i:03d}", d, city, st, a, str(i % 4 + 1)])
    rows.append(list(rows[5]))  # an exact repeat
    rows.append(["Total", "", "", "", "999999", ""])
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue().encode()


def load(client, data=None):
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("m.csv", data or messy())},
        data={"options": '{"header":true}'},
    )
    assert r.status_code == 200, r.text
    return r.json()["datasets"][0]["dataset_id"]


def apply(client, ds, ids, day_first=True):
    st = client.post(
        f"/api/datasets/{ds}/autoclean/steps",
        headers=H,
        json={"item_ids": ids, "day_first": day_first},
    )
    assert st.status_code == 200, st.text
    pv = client.post(
        f"/api/datasets/{ds}/proposals",
        headers=H,
        json={"base_version": st.json()["base_version"], "steps": st.json()["steps"]},
    )
    assert pv.status_code == 200, pv.text
    d = client.post(
        f"/api/proposals/{pv.json()['proposal_id']}/decision",
        headers=H,
        json={"decision": "apply", "actor": "P", "confirmed": True},
    )
    assert d.status_code == 200, d.text
    return pv.json()


def test_plan_finds_each_kind_of_mess_and_nothing_changes_until_approved(client):
    ds = load(client)
    before = client.get(f"/api/datasets/{ds}/rows").json()
    plan = client.get(f"/api/datasets/{ds}/autoclean").json()
    kinds = {i["kind"] for i in plan["items"]}
    assert {"rename", "totals", "missing", "money", "date", "text", "similar", "dedupe"} <= kinds
    assert plan["questions"][0]["id"] == "day_first" and plan["questions"][0]["default"] is True
    assert client.get(f"/api/datasets/{ds}/rows").json() == before  # planning never changes data
    sim = next(i for i in plan["items"] if i["kind"] == "similar")
    assert sim["default_selected"] is False and sim["risk"] == "check"
    assert any(e["before"] == "Bangalore" and e["after"] == "Bengaluru" for e in sim["examples"])


def test_approved_cleaning_gives_exact_numbers(client):
    ds = load(client)
    plan = client.get(f"/api/datasets/{ds}/autoclean").json()
    apply(client, ds, [i["id"] for i in plan["items"] if i["default_selected"]])
    rows = client.get(f"/api/datasets/{ds}/rows", params={"limit": 500}).json()
    rows = rows["rows"] if isinstance(rows, dict) and "rows" in rows else rows
    cols = {c["name"]: c["id"] for c in client.get(f"/api/datasets/{ds}/profile").json()["columns"]}
    amounts = [r[cols["Amount"]] for r in rows]
    assert all(a is None or a.replace(".", "", 1).lstrip("-").isdigit() for a in amounts)
    assert not any(str(r[cols["Order ID"]]) == "Total" for r in rows)  # total row removed
    assert len(rows) == 60  # 60 records remain after the repeat and the total row are removed
    dates = [r[cols["Order Date"]] for r in rows]
    assert all(len(d) == 10 and d[4] == "-" for d in dates if d)  # one layout
    assert {r[cols["Status"]] for r in rows} == {"Delivered"}
    flags = {
        f.get("code") or f.get("type")
        for f in client.get(f"/api/datasets/{ds}/profile").json()["flags"]
    }
    assert "mixed_numeric_text" not in flags and "mixed_date_formats" not in flags


def test_day_first_question_changes_the_result(client):
    data = (
        b"id,when\n"
        + b"\n".join(f"{i},0{(i % 8) + 1}/0{((i + 3) % 8) + 1}/2026".encode() for i in range(10))
        + b"\n"
    )
    ds = load(client, data)
    p1 = client.get(f"/api/datasets/{ds}/autoclean", params={"day_first": "true"}).json()
    p2 = client.get(f"/api/datasets/{ds}/autoclean", params={"day_first": "false"}).json()
    e1 = next(i for i in p1["items"] if i["kind"] == "date")["examples"][0]
    e2 = next(i for i in p2["items"] if i["kind"] == "date")["examples"][0]
    assert e1["before"] == e2["before"] and e1["after"] != e2["after"]
    assert p1["questions"][0]["detected"] == "unclear"


def test_steps_refuse_unknown_or_empty_choices_and_stale_data(client):
    ds = load(client)
    base = client.get(f"/api/datasets/{ds}/autoclean").json()["base_version"]
    assert (
        client.post(
            f"/api/datasets/{ds}/autoclean/steps", headers=H, json={"item_ids": ["money:c9999"]}
        ).status_code
        >= 400
    )
    assert (
        client.post(
            f"/api/datasets/{ds}/autoclean/steps", headers=H, json={"item_ids": []}
        ).status_code
        >= 400
    )
    assert (
        client.post(
            f"/api/datasets/{ds}/autoclean/steps",
            headers=H,
            json={"item_ids": ["dedupe"], "base_version": "old"},
        ).status_code
        >= 400
    )
    assert base


def test_clean_data_gets_no_suggestions(client):
    ds = load(client, b"a,b\n" + b"\n".join(f"{i},x{i}".encode() for i in range(30)) + b"\n")
    assert client.get(f"/api/datasets/{ds}/autoclean").json()["items"] == []


def test_the_whole_way_to_a_verified_briefing_matches_independent_numbers(client):
    import datetime as dt

    ds = load(client)
    plan = client.get(f"/api/datasets/{ds}/autoclean").json()
    apply(client, ds, [i["id"] for i in plan["items"] if i["default_selected"]])
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "m", "tables": {"t": ds}, "actor": "P"}
    ).json()["id"]
    sug = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()["tables"][0]["suggested"]
    assert sug["measure"] and sug["date"]
    m = {"table": "t", **sug, "measure_kind": "money", "dimensions": []}
    r = client.post(
        f"/api/analysis/projects/{p}/briefing/confirm",
        headers=H,
        json={
            "actor": "P",
            "confirmed": True,
            "approve_versions": True,
            "context": {"currency": "₹"},
            "mapping": m,
        },
    )
    assert r.status_code == 200, r.text
    b = client.post(
        f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "P"}
    ).json()
    assert b["verification"]["status"] == "VERIFIED"
    expected = 0.0
    for i in range(1, 61):
        a = [f"{100 + i}.50", f"{1000 + i}.00", f"{100 + i}", f"-{10 + i}", None][i % 5]
        if a is not None:
            expected += float(a)
    assert b["rows"]["left_out_bad_amount"] == 12
    assert float(next(k for k in b["kpis"] if k["id"] == "total")["value"]) == pytest.approx(
        expected, abs=0.005
    )
    _ = dt
