import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import links as linking

H = {"X-Review-Intent": "local-review"}
CAT = {1: "Food", 2: "Food", 3: "Tools", 4: "Tools", 5: "Toys"}  # product -> category id name


def csv(rows):
    return ("\n".join(rows) + "\n").encode()


def upload(c, name, data):
    r = c.post(
        "/api/import", headers=H, files={"file": (name, data)}, data={"options": '{"header":true}'}
    )
    assert r.status_code == 200, r.text
    return r.json()["datasets"][0]["dataset_id"]


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def build(c, drop_product=False):
    rows = ["order_id,order_date,product_id,amount"]
    n = 0
    for m in (1, 2, 3):
        for d in range(1, 29):
            for prod in range(1, 6):
                n += 1
                rows.append(f"{n},2026-{m:02d}-{d:02d},{prod},{10 * prod + m}")
    products = ["product_id,product_name,cat_id"] + [
        f"{p},P{p},{'A' if CAT[p] == 'Food' else 'B' if CAT[p] == 'Tools' else 'C'}"
        for p in range(1, 6)
        if not (drop_product and p == 5)
    ]
    cats = ["cat_id,category", "A,Food", "B,Tools", "C,Toys"]
    ds = {
        "orders": upload(c, "o.csv", csv(rows)),
        "products": upload(c, "p.csv", csv(products)),
        "cats": upload(c, "c.csv", csv(cats)),
    }
    p = c.post(
        "/api/analysis/projects", headers=H, json={"name": "S", "tables": ds, "actor": "P"}
    ).json()["id"]
    return p, rows


def cols(c, p, alias):
    setup = c.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    return setup, {
        x["name"]: x["id"]
        for t in setup["tables"]
        if t["table"] == alias
        for x in t.get("columns", [])
    }


def run(c, p, links, accept=True):
    setup = c.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    t = next(t for t in setup["tables"] if t["table"] == "orders")
    ids = {}
    for tbl in ("orders", "products", "cats"):
        info = c.get(f"/api/analysis/projects/{p}/experiment/setup").json()
        for x in info["tables"]:
            if x["table"] == tbl:
                ids[tbl] = {col["name"]: col["id"] for col in x["columns"]}
    L = [
        {
            "right_table": "products",
            "left_key": ids["orders"]["product_id"],
            "right_key": ids["products"]["product_id"],
            "columns": [ids["products"]["product_name"]],
            "accept_orphans": accept,
        },
        {
            "right_table": "cats",
            "via": "products",
            "left_key": ids["products"]["cat_id"],
            "right_key": ids["cats"]["cat_id"],
            "columns": [ids["cats"]["category"]],
            "accept_orphans": accept,
        },
    ][:links]
    dim = (
        f"cats.{ids['cats']['category']}"
        if links == 2
        else f"products.{ids['products']['product_name']}"
    )
    mapping = {
        "table": "orders",
        **{k: v for k, v in t["suggested"].items() if k not in ("dimensions", "customer")},
        "customer": None,
        "dimensions": [dim],
        "measure_kind": "money",
        "links": L,
    }
    r = c.post(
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
    if r.status_code != 200:
        return r
    return c.post(f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "P"})


def test_two_hop_link_gives_the_right_totals(client):
    p, rows = build(client)
    r = run(client, p, 2)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["verification"]["status"] == "VERIFIED"
    truth = {}
    for line in rows[1:]:
        _, _, prod, amount = line.split(",")
        truth[CAT[int(prod)]] = truth.get(CAT[int(prod)], 0) + float(amount)
    seg = b["segments"][0]
    got = {x["value"]: float(x["total"]) for x in seg["values"]}
    assert got == truth
    assert [x["via"] for x in b["source"]["links"]] == [None, "products"]


def test_chain_must_follow_order_and_is_not_repeated(client):
    p, _ = build(client)
    info = client.get(f"/api/analysis/projects/{p}/experiment/setup").json()
    ids = {x["table"]: {c["name"]: c["id"] for c in x["columns"]} for x in info["tables"]}
    setup = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    t = next(t for t in setup["tables"] if t["table"] == "orders")
    link = {
        "right_table": "cats",
        "via": "products",
        "left_key": ids["products"]["cat_id"],
        "right_key": ids["cats"]["cat_id"],
        "columns": [ids["cats"]["category"]],
        "accept_orphans": True,
    }
    base = {
        "table": "orders",
        **{k: v for k, v in t["suggested"].items() if k not in ("dimensions", "customer")},
        "customer": None,
        "dimensions": [],
        "measure_kind": "money",
    }
    r = client.post(
        f"/api/analysis/projects/{p}/briefing/confirm",
        headers=H,
        json={
            "actor": "P",
            "confirmed": True,
            "approve_versions": True,
            "context": {"currency": "₹"},
            "mapping": {**base, "links": [link]},
        },
    )
    assert r.status_code >= 400 and "earlier" in r.text


def test_missing_middle_row_shows_no_match_only_when_accepted(client):
    p, _ = build(client, drop_product=True)
    assert run(client, p, 2, accept=False).status_code >= 400
    r = run(client, p, 2, accept=True)
    assert r.status_code == 200, r.text
    assert r.json()["verification"]["status"] == "VERIFIED"
    values = {x["value"] for x in r.json()["segments"][0]["values"]}
    assert linking.NO_MATCH in values


def test_unit_apply_and_verify_agree():
    class T:
        def __init__(self, rows, columns):
            self.rows, self.columns = rows, [{"id": c, "name": c} for c in columns]

    main = [{"k": "1"}, {"k": "2"}, {"k": "9"}]
    a = T([{"id": "1", "nm": "x", "c": "A"}, {"id": "2", "nm": "y", "c": "Z"}], ["id", "nm", "c"])
    b = T([{"cid": "A", "label": "Alpha"}], ["cid", "label"])
    links = [
        {
            "right_table": "a",
            "left_key": "k",
            "right_key": "id",
            "columns": ["nm"],
            "accept_orphans": True,
        },
        {
            "right_table": "b",
            "via": "a",
            "left_key": "c",
            "right_key": "cid",
            "columns": ["label"],
            "accept_orphans": True,
        },
    ]
    out, rep = linking.apply_links(main, {"a": a, "b": b}, links)
    assert [r["b.label"] for r in out] == ["Alpha", linking.NO_MATCH, linking.NO_MATCH]
    assert all(c["ok"] for c in linking.verify_links(main, out, {"a": a, "b": b}, links))
    out[0]["b.label"] = "tampered"
    assert not all(c["ok"] for c in linking.verify_links(main, out, {"a": a, "b": b}, links))
