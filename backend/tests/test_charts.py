import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import charts
from test_deeper import brief, csv_of, monthly

H = {"X-Review-Intent": "local-review"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def test_line_chart_scales_without_recalculating_and_labels_the_estimate():
    spec = {
        "type": "line",
        "title": "T",
        "labels": ["A", "B", "C"],
        "values": [100.0, 200.0, 300.0],
        "displays": ["100", "200", "300"],
        "forecast": {"label": "D", "value": 400.0, "low": 350.0, "high": 450.0},
    }
    svg = charts.svg(spec)
    assert (
        'role="img"' in svg
        and "aria-label" in svg
        and "not a verified fact" in svg
        and "<polyline" in svg
    )
    assert svg.count("<circle") == 4  # three points and the estimate
    assert "<script" not in svg


def test_labels_are_escaped():
    spec = {
        "type": "hbars",
        "title": "<b>x</b>",
        "labels": ["<img src=x onerror=1>"],
        "values": [5.0],
        "displays": ["5"],
    }
    svg = charts.svg(spec)
    assert "<img" not in svg and "&lt;img" in svg and "<b>x" not in svg


def test_negative_bars_extend_left_and_use_a_different_colour():
    spec = {
        "type": "hbars",
        "title": "t",
        "labels": ["up", "down"],
        "values": [50.0, -30.0],
        "displays": ["+50", "-30"],
    }
    svg = charts.svg(spec)
    assert charts.GREEN in svg and charts.RED in svg


def test_briefing_html_and_pdf_include_the_charts(client):
    b = brief(
        client, csv_of(monthly([1000, 1200, 1100, 1500, 1400, 1700, 1650, 1900])), customer=None
    )
    assert b["verification"]["status"] == "VERIFIED"
    p = client.get("/api/analysis/projects").json()[-1]["id"]
    html = client.get(f"/api/analysis/projects/{p}/briefing/report.html").text
    assert "<polyline" in html and "Dashed: estimate" in html
    pdf = client.get(f"/api/analysis/projects/{p}/briefing/report.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and len(pdf.content) > 3000


def test_funnel_report_page(client):
    rows = "user_id,a,b\n" + "\n".join(f"u{i},1,{int(i % 2 == 0)}" for i in range(100)) + "\n"
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("f.csv", rows.encode())},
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
    assert client.get(f"/api/analysis/projects/{p}/funnel/report.html").status_code >= 400
    run = client.post(
        f"/api/analysis/projects/{p}/funnel/run",
        headers=H,
        json={
            "actor": "P",
            "confirmed": True,
            "approve_versions": True,
            "config": {"table": "f", "steps": [cols["a"], cols["b"]], "user": cols["user_id"]},
        },
    )
    assert run.status_code == 200, run.text
    html = client.get(f"/api/analysis/projects/{p}/funnel/report.html").text
    assert "<svg" in html and "Biggest drop-off" in html
