import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import links as linking
from analyst_engine.errors import EngineError

H = {"X-Review-Intent": "local-review"}
SEGMENT = {1: "Retail", 2: "Retail", 3: "Retail", 4: "Wholesale", 5: "Wholesale", 6: "Wholesale"}


def orders(extra=(), months=(1, 2, 3)):
    rows = ["order_id,order_date,customer_id,qty,amount"]
    n = 0
    for m in months:
        for d in range(1, 29):
            for cust in range(1, 7):
                n += 1
                amount = 100 * (0.5 if (m == 3 and SEGMENT[cust] == "Wholesale") else 1)
                rows.append(f"{n},2026-{m:02d}-{d:02d},{cust},{1 + n % 3},{amount}")
    rows += list(extra)
    return ("\n".join(rows) + "\n").encode()


def customers(dup=False):
    rows = ["customer_id,customer_name,segment"]
    rows += [f"{c},Cust {c},{s}" for c, s in SEGMENT.items()]
    if dup:
        rows.append("2,Cust 2 again,Retail")
    return ("\n".join(rows) + "\n").encode()


def upload(c, name, data):
    r = c.post(
        "/api/import", headers=H, files={"file": (name, data)}, data={"options": '{"header":true}'}
    )
    assert r.status_code == 200, r.text
    return r.json()["datasets"][0]["dataset_id"]


def project(c, o=None, cu=None):
    o = o or orders()
    ds = {
        "orders": upload(c, "orders.csv", o),
        "customers": upload(c, "customers.csv", cu or customers()),
    }
    return c.post(
        "/api/analysis/projects", headers=H, json={"name": "S", "tables": ds, "actor": "P"}
    ).json()["id"]


def confirm(c, p, accept=False):
    setup = c.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    t = next(t for t in setup["tables"] if t["table"] == "orders")
    sug = next(s for s in setup["link_suggestions"] if s["table"] == "orders")
    seg = next(d for d in sug["dimensions"] if d["name"] == "segment")
    mapping = {
        "table": "orders",
        **{k: v for k, v in t["suggested"].items() if k != "dimensions"},
        "dimensions": [seg["id"]],
        "measure_kind": "money",
        "links": [
            {
                "right_table": "customers",
                "left_key": sug["left_key"],
                "right_key": sug["right_key"],
                "columns": [seg["column"]],
                "accept_orphans": accept,
            }
        ],
    }
    return c.post(
        f"/api/analysis/projects/{p}/briefing/confirm",
        headers=H,
        json={
            "actor": "P",
            "confirmed": True,
            "approve_versions": True,
            "context": {"currency": "₹"},
            "mapping": mapping,
        },
    ), setup


def run(c, p):
    return c.post(f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "P"})


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def test_setup_suggests_the_lookup_with_its_counts(client):
    p = project(client)
    s = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    sug = next(x for x in s["link_suggestions"] if x["table"] == "orders")
    assert sug["right_table"] == "customers"
    assert (
        sug["report"]["orphans"] == 0 and sug["report"]["rows_after"] == sug["report"]["left_rows"]
    )
    assert any(d["name"] == "segment" for d in sug["dimensions"])


def test_briefing_groups_by_a_linked_column_and_finds_the_planted_cause(client):
    p = project(client)
    r, _ = confirm(client, p)
    assert r.status_code == 200, r.text
    b = run(client, p).json()
    assert b["verification"]["status"] == "VERIFIED"
    assert b["rows"]["total"] == b["rows"]["used"] == 3 * 28 * 6
    assert b["source"]["links"][0]["orphans"] == 0
    text = " ".join(
        f["text"] if isinstance(f, dict) and "text" in f else str(f) for f in b["findings"]
    )
    assert "Wholesale" in text
    values = {v["value"]: v for v in b["change"]["by_segment"][0]["values"]}
    assert values["Wholesale"]["delta"] == "-4200.00" and values["Retail"]["delta"] == "0.00"
    assert any("looked up by key" in h for h in b["honesty"])


def test_linking_never_changes_the_total(client):
    p = project(client)
    confirm(client, p)
    with_link = run(client, p).json()
    plain_total = sum(
        100 * (0.5 if (m == 3 and SEGMENT[c] == "Wholesale") else 1)
        for m in (1, 2, 3)
        for _ in range(28)
        for c in range(1, 7)
    )
    assert float(next(k for k in with_link["kpis"] if k["id"] == "total")["value"]) == plain_total


def test_non_unique_key_is_refused_with_a_plain_reason(client):
    p = project(client, cu=customers(dup=True))
    s = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    assert not [x for x in s["link_suggestions"] if x["table"] == "orders"]  # never suggested
    with pytest.raises(EngineError, match="not unique"):
        linking.check_link(
            [{"k": "2"}], [{"k": "2"}, {"k": "2"}], "k", "k", right_name="customer_id"
        )


def test_orphans_need_explicit_acceptance_and_show_as_no_match(client):
    extra = [f"{9000 + i},2026-03-05,99,1,100" for i in range(4)]
    p = project(client, o=orders(extra=extra))
    r, _ = confirm(client, p, accept=False)
    assert r.status_code >= 400 and "no match" in r.text.lower()
    r, _ = confirm(client, p, accept=True)
    assert r.status_code == 200, r.text
    b = run(client, p).json()
    assert b["source"]["links"][0]["orphans"] == 4
    assert b["rows"]["used"] == 3 * 28 * 6 + 4
    names = {v["value"] for v in b["segments"][0]["values"]}
    assert linking.NO_MATCH in names


def test_other_validation_errors(client):
    p = project(client)
    r, s = confirm(client, p)
    sug = s["link_suggestions"][0]
    base = {
        "right_table": "orders",
        "left_key": sug["left_key"],
        "right_key": sug["right_key"],
        "columns": [sug["right_key"]],
    }
    for bad in (base, {**base, "right_table": "nope"}):
        r = client.post(
            f"/api/analysis/projects/{p}/briefing/confirm",
            headers=H,
            json={
                "actor": "P",
                "confirmed": True,
                "approve_versions": True,
                "context": {},
                "mapping": {
                    "table": "orders",
                    "measure": s["tables"][0]["suggested"]["measure"],
                    "links": [bad],
                },
            },
        )
        assert r.status_code >= 400


def test_key_matching_is_exact_but_ignores_surrounding_spaces():
    left = [{"k": " 1 "}, {"k": "1"}, {"k": "01"}, {"k": ""}, {"k": None}]
    right = [{"k": "1", "v": "A"}]
    rep = linking.check_link(left, right, "k", "k")
    assert rep["matched"] == 2 and rep["orphans"] == 3 and rep["left_without_key"] == 2
    assert rep["rows_after"] == 5 and rep["right_unused"] == 0


class _T:
    def __init__(self, rows, cols):
        self.rows, self.columns = rows, [{"id": c, "name": c} for c in cols]


def test_independent_join_check_catches_a_wrong_lookup():
    rows = [{"k": "1"}, {"k": "2"}, {"k": "9"}]
    right = _T([{"k": "1", "s": "A"}, {"k": "2", "s": "B"}], ["k", "s"])
    link = {
        "right_table": "c",
        "left_key": "k",
        "right_key": "k",
        "columns": ["s"],
        "accept_orphans": True,
    }
    out, _ = linking.apply_links(rows, {"c": right}, [link])
    assert [r["c.s"] for r in out] == ["A", "B", linking.NO_MATCH]
    assert all(c["ok"] for c in linking.verify_links(rows, out, {"c": right}, [link]))
    out[1]["c.s"] = "A"  # tamper
    assert not all(c["ok"] for c in linking.verify_links(rows, out, {"c": right}, [link]))
    assert not linking.verify_links(rows, out[:-1], {"c": right}, [link])[0]["ok"]
