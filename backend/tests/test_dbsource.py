import os

import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine import dbsource

psycopg2 = pytest.importorskip("psycopg2")
URL = os.environ.get("TEST_PG_URL", "postgresql://reader:rpw@127.0.0.1:5544/shop")
H = {"X-Review-Intent": "local-review"}


def _alive():
    try:
        psycopg2.connect(URL, connect_timeout=3).close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _alive(), reason="no test PostgreSQL (set TEST_PG_URL)")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_DB_SHOP", URL)
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def truth():
    con = psycopg2.connect(URL)
    cur = con.cursor()
    cur.execute("select count(*), sum(amount), count(note) from orders")
    out = cur.fetchone()
    con.close()
    return out


def test_connections_show_names_only(client):
    r = client.get("/api/db/connections").json()
    assert r == {"connections": ["SHOP"]}
    assert "rpw" not in str(r)


def test_tables_lists_only_readable(client):
    t = client.get("/api/db/SHOP/tables").json()["tables"]
    assert {"schema": "public", "table": "orders"} in t
    assert not any(x["table"] == "secrets" for x in t)


def test_import_matches_the_database_exactly(client):
    r = client.post(
        "/api/db/import",
        headers=H,
        json={"connection": "SHOP", "schema": "public", "table": "orders"},
    )
    assert r.status_code == 200, r.text
    ds = r.json()["datasets"][0]["dataset_id"]
    n, total, notes = truth()
    table, _ = client.app.state.engine._load(ds)
    id_of = {c["name"]: c["id"] for c in table.columns}
    assert len(table.rows) == n
    from decimal import Decimal

    assert sum(Decimal(str(row[id_of["amount"]])) for row in table.rows) == total
    assert sum(1 for row in table.rows if str(row[id_of["note"]] or "").strip()) == notes
    assert "rpw" not in r.text


def test_refused_table_and_injection(client):
    for table in ["secrets", 'orders"; drop table orders; --', "nope"]:
        r = client.post(
            "/api/db/import",
            headers=H,
            json={"connection": "SHOP", "schema": "public", "table": table},
        )
        assert r.status_code >= 400, table
    assert truth()[0] == 3000


def test_unknown_connection_refused(client):
    r = client.post(
        "/api/db/import",
        headers=H,
        json={"connection": "OTHER", "schema": "public", "table": "orders"},
    )
    assert r.status_code >= 400 and "not set up" in r.text


def test_session_is_read_only(monkeypatch):
    monkeypatch.setenv("ANALYST_DB_SHOP", URL)
    con = dbsource._connect("SHOP")
    cur = con.cursor()
    with pytest.raises(psycopg2.Error):
        cur.execute("create table should_not_exist(a int)")
    con.rollback()
    con.close()


def test_row_cap_is_reported(client, monkeypatch):
    monkeypatch.setenv("ANALYST_DB_MAX_ROWS", "100")
    r = client.post(
        "/api/db/import",
        headers=H,
        json={"connection": "SHOP", "schema": "public", "table": "orders"},
    ).json()
    assert r["source"]["row_cap_reached"] is True and "100" in r["source"]["note"]


def test_failed_connection_does_not_leak_the_password(client, monkeypatch):
    monkeypatch.setenv("ANALYST_DB_SHOP", "postgresql://reader:supersecretpw@127.0.0.1:1/shop")
    r = client.get("/api/db/SHOP/tables")
    assert r.status_code >= 400 and "supersecretpw" not in r.text and "127.0.0.1" not in r.text


def test_refresh_rereads_the_database(client):
    r = client.post(
        "/api/db/import",
        headers=H,
        json={"connection": "SHOP", "schema": "public", "table": "orders", "remember": True},
    ).json()
    ds = r["datasets"][0]["dataset_id"]
    out = client.post(f"/api/datasets/{ds}/refresh", headers=H)
    assert out.status_code == 200, out.text
    assert (
        out.json()["same_columns"] is True
        and out.json()["rows_before"] == out.json()["rows_after"] == 3000
    )
