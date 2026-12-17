import http.server
import json
import threading

import pytest
from fastapi.testclient import TestClient

from analyst_engine import remote
from analyst_engine.analysis import FakeProvider
from analyst_engine.api import create_app
from analyst_engine.consult import narrative as nar
from analyst_engine.errors import EngineError

H = {"X-Review-Intent": "local-review"}
CSV = b"order_id,order_date,region,amount\n" + b"".join(
    f"{i},2026-0{1 + i % 3}-{1 + i % 27:02d},{'N' if i % 2 else 'S'},{100 + i}\n".encode()
    for i in range(1, 91)
)


class Handler(http.server.BaseHTTPRequestHandler):
    routes = {}
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Handler.seen.append((self.path, dict(self.headers)))
        status, headers, body = Handler.routes.get(self.path.split("?")[0], (404, {}, b""))
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("ANALYST_ALLOW_LOCAL_URLS", "1")
    Handler.routes = {"/data.csv": (200, {"Content-Type": "text/csv"}, CSV)}
    Handler.seen = []
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    # Not "localhost": Windows tries its IPv6 address first and this server is IPv4 only.
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def test_import_from_a_link(client, server):
    r = client.post(
        "/api/import-url",
        headers=H,
        json={"url": server + "/data.csv", "options": {"header": True}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["datasets"][0]["table"] and r.json()["source"]["remembered"] is False
    sent = Handler.seen[0][1]
    assert "Cookie" not in sent and "Authorization" not in sent


def test_unsafe_links_are_refused(monkeypatch):
    monkeypatch.delenv("ANALYST_ALLOW_LOCAL_URLS", raising=False)
    for url in (
        "http://example.com/a.csv",
        "https://localhost/a.csv",
        "https://127.0.0.1/a.csv",
        "https://10.0.0.5/a.csv",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/a.csv",
        "https://[::ffff:127.0.0.1]/a.csv",
        "https://user:pw@example.com/a.csv",
        "ftp://example.com/a",
        "https://example.com:8443/a.csv",
        "",
        "https://" + "a" * 2100 + ".com",
    ):
        with pytest.raises(EngineError):
            remote.check_url(url)


def test_redirects_to_private_addresses_are_refused(client, server, monkeypatch):
    Handler.routes["/go"] = (302, {"Location": "https://169.254.169.254/x"}, b"")
    r = client.post(
        "/api/import-url", headers=H, json={"url": server + "/go", "options": {"header": True}}
    )
    assert r.status_code >= 400 and "private or internal" in r.text
    Handler.routes["/loop"] = (302, {"Location": server + "/loop"}, b"")
    r = client.post("/api/import-url", headers=H, json={"url": server + "/loop"})
    assert "too many times" in r.text


def test_web_pages_private_links_and_big_files_get_plain_reasons(client, server, monkeypatch):
    Handler.routes["/page"] = (200, {"Content-Type": "text/html"}, b"<html>sign in</html>")
    Handler.routes["/priv"] = (403, {}, b"")
    for path, words in (
        ("/page", "web page"),
        ("/priv", "anyone with the link"),
        ("/missing", "may be private"),
    ):
        r = client.post("/api/import-url", headers=H, json={"url": server + path})
        assert r.status_code >= 400 and words in r.text
    monkeypatch.setenv("ANALYST_MAX_BYTES", "1000")
    Handler.routes["/big.csv"] = (200, {"Content-Type": "text/csv"}, b"a,b\n" + b"1,2\n" * 1000)
    r = client.post("/api/import-url", headers=H, json={"url": server + "/big.csv"})
    assert r.status_code >= 400 and "larger than" in r.text


def test_google_sheets_links_become_csv_exports():
    sheet = "1" + "a" * 43
    assert remote.normalise(f"https://docs.google.com/spreadsheets/d/{sheet}/edit#gid=123") == (
        f"https://docs.google.com/spreadsheets/d/{sheet}/export?format=csv&gid=123"
    )
    assert remote.normalise("https://example.com/x.csv") == "https://example.com/x.csv"
    assert (
        remote.shown("https://example.com/p/a.csv?token=SECRET#x") == "https://example.com/p/a.csv"
    )


def test_refresh_creates_a_new_dataset_and_swap_needs_confirmation(client, server):
    url = server + "/data.csv"
    first = client.post(
        "/api/import-url",
        headers=H,
        json={"url": url, "options": {"header": True}, "remember": True},
    ).json()
    old = first["datasets"][0]["dataset_id"]
    project = client.post(
        "/api/analysis/projects",
        headers=H,
        json={"name": "S", "tables": {"sales": old}, "actor": "P"},
    ).json()["id"]
    assert client.post(f"/api/datasets/{old}/refresh", headers=H).json()["unchanged_file"] is True
    Handler.routes["/data.csv"] = (
        200,
        {"Content-Type": "text/csv"},
        CSV + b"999,2026-03-30,N,500\n",
    )
    r = client.post(f"/api/datasets/{old}/refresh", headers=H).json()
    assert (
        r["same_columns"] and r["rows_after"] == r["rows_before"] + 1 and r["new_dataset_id"] != old
    )
    new = r["new_dataset_id"]
    url_swap = f"/api/analysis/projects/{project}/tables/sales/replace"
    assert (
        client.post(url_swap, headers=H, json={"dataset_id": new, "actor": "P"}).status_code >= 400
    )
    ok = client.post(url_swap, headers=H, json={"dataset_id": new, "actor": "P", "confirmed": True})
    assert ok.status_code == 200, ok.text
    assert client.get("/api/analysis/projects").json()[0]["tables"]["sales"] == new
    # not remembered -> nothing to refresh
    plain = client.post(
        "/api/import-url", headers=H, json={"url": url, "options": {"header": True}}
    ).json()
    assert (
        "nothing to refresh"
        in client.post(
            f"/api/datasets/{plain['datasets'][0]['dataset_id']}/refresh", headers=H
        ).text
    )


def test_swap_refuses_a_table_with_different_columns(client, server):
    url = server + "/data.csv"
    old = client.post(
        "/api/import-url",
        headers=H,
        json={"url": url, "options": {"header": True}, "remember": True},
    ).json()["datasets"][0]["dataset_id"]
    project = client.post(
        "/api/analysis/projects",
        headers=H,
        json={"name": "S", "tables": {"sales": old}, "actor": "P"},
    ).json()["id"]
    Handler.routes["/data.csv"] = (
        200,
        {"Content-Type": "text/csv"},
        CSV.replace(b"region", b"zone"),
    )
    r = client.post(f"/api/datasets/{old}/refresh", headers=H).json()
    assert (
        r["same_columns"] is False
        and r["columns_added"] == ["zone"]
        and r["columns_removed"] == ["region"]
    )
    bad = client.post(
        f"/api/analysis/projects/{project}/tables/sales/replace",
        headers=H,
        json={"dataset_id": r["new_dataset_id"], "actor": "P", "confirmed": True},
    )
    assert bad.status_code >= 400 and "same columns" in bad.text


# ---------------- narrative ----------------


def briefing_fixture():
    return {
        "verification": {"status": "VERIFIED"},
        "context": {"business_name": "Zari", "goal": "grow_revenue"},
        "findings": [
            {
                "id": "latest",
                "title": "Latest",
                "text": "x",
                "options": [],
                "facts": {"cur": "₹12,600", "delta": "₹4,200", "pct": "25.0%", "label": "Mar 2026"},
            },
            {
                "id": "range",
                "title": "Range",
                "text": "y",
                "options": [],
                "facts": {"best": "Jan 2026", "best_total": "₹16,800"},
            },
        ],
    }


def reply(*paragraphs):
    return json.dumps({"paragraphs": [{"text": t, "cites": c} for t, c in paragraphs]})


def test_narrative_keeps_only_paragraphs_whose_numbers_are_in_the_cited_facts():
    good = ("In Mar 2026 sales were ₹12,600, down ₹4,200 (25.0%).", ["latest"])
    invented = ("Sales fell 40% in Mar 2026.", ["latest"])
    wrong_cite = (
        "The best month was Jan 2026 at ₹16,800.",
        ["latest"],
    )  # numbers not in the cited facts
    advice = ("You should cut prices in Mar 2026 (₹12,600).", ["latest"])
    cause = ("Sales were ₹12,600 because of the festival.", ["latest"])
    ghost = ("Sales were ₹12,600.", ["nope"])
    out = nar.write(briefing_fixture(), FakeProvider([reply(good, invented, wrong_cite, advice)]))
    assert [p["text"] for p in out["paragraphs"]] == [good[0]]
    assert len(out["withheld"]) == 3
    out = nar.write(briefing_fixture(), FakeProvider([reply(cause, ghost)]))
    assert out["paragraphs"] == [] and len(out["withheld"]) == 2
    with pytest.raises(
        EngineError, match="expected form"
    ):  # more than 4 paragraphs is refused outright
        nar.write(briefing_fixture(), FakeProvider([reply(*[good] * 5)]))


def test_narrative_withholds_each_bad_kind_with_a_reason():
    b = briefing_fixture()
    cases = {
        "contains a number that is not in the cited facts": (
            "Sales fell 40% in Mar 2026.",
            ["latest"],
        ),
        "contains advice, cause or prediction wording": ("Sales will rise to ₹12,600.", ["latest"]),
        "cites a finding that does not exist": ("Sales were ₹12,600.", ["nope"]),
    }
    for reason, p in cases.items():
        out = nar.write(b, FakeProvider([reply(p)]))
        assert out["paragraphs"] == [] and out["withheld"][0]["reason"] == reason


def test_narrative_refuses_non_verified_and_malformed_replies():
    b = briefing_fixture()
    b["verification"]["status"] = "PRELIMINARY"
    with pytest.raises(EngineError, match="VERIFIED"):
        nar.write(b, FakeProvider([reply(("a", ["latest"]))]))
    b["verification"]["status"] = "VERIFIED"
    for bad in (
        "not json",
        json.dumps({"paragraphs": []}),
        json.dumps({"paragraphs": [{"text": "x", "cites": ["latest"], "extra": 1}]}),
        "[1,2]",
    ):
        with pytest.raises(EngineError, match="expected form"):
            nar.write(b, FakeProvider([bad]))


def test_narrative_sends_only_findings_never_rows_or_customers():
    b = briefing_fixture()
    fake = FakeProvider([reply(("Sales were ₹12,600.", ["latest"]))])
    nar.write(b, fake)
    data = json.loads(fake.sent[0]["messages"][1]["content"])["DATA"]
    assert set(data) == {"business", "goal", "findings"}
    assert all(set(f) == {"id", "title", "text", "facts"} for f in data["findings"])
    assert data["findings"][0]["facts"]["cur"] == "₹12,600"


def test_narrative_end_to_end_is_stored_and_shown_in_the_report(client):
    import sys

    sys.path.insert(0, "tests")
    import test_links as tl

    p = tl.project(client)
    r, _ = tl.confirm(client, p)
    b = tl.run(client, p).json()
    wholesale = next(f for f in b["findings"] if "Wholesale" in f["text"])
    text = wholesale["text"]
    client.app.state.analysis_provider_factory = lambda: FakeProvider(
        [reply((text, [wholesale["id"]]))]
    )
    r = client.post(
        f"/api/analysis/projects/{p}/briefing/narrative", headers=H, json={"actor": "P"}
    )
    assert r.status_code == 200, r.text
    n = r.json()["narrative"]
    assert n["paragraphs"][0]["text"] == text and "not verified" in n["label"]
    assert client.get(f"/api/analysis/projects/{p}/briefing").json()["narrative"]["paragraphs"]
    html = client.get(f"/api/analysis/projects/{p}/briefing/report.html").text
    assert "Summary" in html and "wording itself is not verified" in html
    assert client.get(f"/api/analysis/projects/{p}/briefing/report.pdf").content[:4] == b"%PDF"
    # re-running the briefing drops the old summary
    again = tl.run(client, p).json()
    assert "narrative" not in again
