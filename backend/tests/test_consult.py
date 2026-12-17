from decimal import Decimal
from fractions import Fraction

import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import compute, format as fmt, report, service, verify, words

H = {"X-Review-Intent": "local-review"}


def orders_csv(days=28, months=(1, 2, 3), north_march=0.5, extra=()):
    rows = ["order_id,order_date,region,category,qty,amount"]
    i = 0
    for m in months:
        for d in range(1, days + 1):
            for region, mult in (("North", 2), ("South", 1), ("West", 1)):
                i += 1
                amount = 100 * mult * (north_march if (m == 3 and region == "North") else 1)
                rows.append(
                    f"{i},2026-{m:02d}-{d:02d},{region},{'Gold' if i % 2 else 'Silver'},{1 + i % 3},{amount}"
                )
    rows += list(extra)
    return ("\n".join(rows) + "\n").encode()


def start(client, data, name="orders.csv"):
    r = client.post(
        "/api/import", headers=H, files={"file": (name, data)}, data={"options": '{"header":true}'}
    )
    assert r.status_code == 200, r.text
    ds = r.json()["datasets"][0]
    p = client.post(
        "/api/analysis/projects",
        headers=H,
        json={"name": "Shop", "tables": {"orders": ds["dataset_id"]}, "actor": "P"},
    ).json()
    return p["id"]


def go(client, project, **over):
    setup = client.get(f"/api/analysis/projects/{project}/briefing/setup").json()
    mapping = {"table": "orders", **setup["tables"][0]["suggested"], "measure_kind": "money"}
    mapping.update(over.pop("mapping", {}))
    body = {
        "actor": "P",
        "confirmed": True,
        "approve_versions": True,
        "context": {"business_name": "Zari Jewels", "currency": "₹", **over.pop("context", {})},
        "mapping": mapping,
    }
    body.update(over)
    return client.post(f"/api/analysis/projects/{project}/briefing/confirm", headers=H, json=body)


def run(client, project):
    r = client.post(
        f"/api/analysis/projects/{project}/briefing/run", headers=H, json={"actor": "P"}
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


# ---------- end to end ----------------------------------------------------------------------


def test_briefing_finds_the_planted_cause(client):
    project = start(client, orders_csv())
    assert go(client, project).status_code == 200
    b = run(client, project)
    assert b["verification"]["status"] == "VERIFIED" and b["verification"]["checks_run"] > 10
    text = " ".join(f["text"] for f in b["findings"])
    assert "North fell by ₹2,800" in text and "100.0% of the total change" in text
    assert b["change"]["delta"] == "-2800.00"
    assert b["change"]["pct"] == "-25.0"
    assert any(f["options"] for f in b["findings"])
    assert all(o["label"].startswith("Option") for f in b["findings"] for o in f["options"])
    assert all(f["checked"] for f in b["findings"])


def test_every_number_in_every_sentence_is_in_its_evidence(client):
    project = start(client, orders_csv(extra=["9999,2026-03-30,North,Gold,1,"]))
    go(client, project)
    for f in run(client, project)["findings"]:
        assert words.check_claim(f["text"], f["facts"])
        for o in f["options"]:
            assert words.check_claim(o["text"], f["facts"])


def test_claim_checker_rejects_an_invented_number():
    facts = {"a": "₹1,200", "p": "25.0%"}
    assert words.check_claim("Sales were ₹1,200, down 25.0%.", facts)
    assert not words.check_claim("Sales were ₹1,200, down 26.0%.", facts)
    assert not words.check_claim("Sales were ₹1,300.", facts)


def test_reports_are_produced_and_escape_untrusted_text(client):
    data = orders_csv().replace(b"North", b"<script>alert(1)</script>")
    project = start(client, data)
    go(client, project, context={"business_name": "A&B <b>Shop</b>"})
    run(client, project)
    page = client.get(f"/api/analysis/projects/{project}/briefing/report.html")
    assert page.status_code == 200
    assert "<script>alert(1)</script>" not in page.text and "&lt;script&gt;" in page.text
    assert "<b>Shop</b>" not in page.text
    pdf = client.get(f"/api/analysis/projects/{project}/briefing/report.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_latest_briefing_before_any_run_is_a_clean_answer(client):
    project = start(client, orders_csv())
    assert client.get(f"/api/analysis/projects/{project}/briefing").json() == {"exists": False}
    assert client.get(f"/api/analysis/projects/{project}/briefing/report.html").status_code == 422


def test_confirmation_is_required_and_validated(client):
    project = start(client, orders_csv())
    assert go(client, project, confirmed=False).status_code == 422
    assert go(client, project, approve_versions=False).status_code == 422  # version not approved
    assert go(client, project, mapping={"measure": "c0003"}).status_code == 422  # a text column
    assert (
        go(client, project, mapping={"dimensions": ["c0003", "c0004", "c0003"]}).status_code == 422
    )
    assert go(client, project, context={"currency": "R5"}).status_code == 422
    assert go(client, project, mapping={"date_format": None}).status_code == 422
    assert (
        go(client, project, mapping={"date_format": "dmy"}).status_code == 422
    )  # does not fit the data
    assert go(client, project).status_code == 200


def test_run_before_confirm_and_after_table_change(client):
    project = start(client, orders_csv())
    r = client.post(
        f"/api/analysis/projects/{project}/briefing/run", headers=H, json={"actor": "P"}
    )
    assert r.status_code == 422 and "Confirm" in r.json()["error"]


def test_ambiguous_dates_are_not_guessed(client):
    data = b"id,order_date,amount\n" + b"".join(
        f"{i},0{i % 9 + 1}/0{(i + 1) % 9 + 1}/2026,{i}0\n".encode() for i in range(1, 30)
    )
    project = start(client, data)
    setup = client.get(f"/api/analysis/projects/{project}/briefing/setup").json()
    assert setup["tables"][0]["suggested"]["date_format"] is None
    r = go(client, project, mapping={"date_format": None, "dimensions": []})
    assert r.status_code == 422 and "not guessed" in r.json()["error"]


def test_no_date_column_still_gives_totals_and_segments(client):
    project = start(client, orders_csv())
    assert go(client, project, mapping={"date": None, "date_format": None}).status_code == 200
    b = run(client, project)
    assert b["change"] is None and b["periods"] == [] and b["segments"]
    assert b["verification"]["status"] == "VERIFIED"


def test_partial_latest_month_is_not_compared(client):
    data = orders_csv(months=(1, 2)) + b"9001,2026-03-02,North,Gold,1,100\n"
    project = start(client, data)
    go(client, project)
    b = run(client, project)
    assert b["change"]["current"]["label"] == "Feb 2026"
    assert any(not p["complete"] for p in b["periods"])


def test_one_complete_period_means_no_comparison_and_says_so(client):
    project = start(client, orders_csv(months=(1,)))
    go(client, project, context={"period": "month"})
    b = run(client, project)
    assert b["change"] is None
    assert any(f["id"] == "no_change" for f in b["findings"])


def test_unchanged_totals_read_naturally(client):
    project = start(client, orders_csv(north_march=1))
    go(client, project)
    texts = " ".join(f["text"] for f in run(client, project)["findings"])
    assert "the same as in" in texts and "up ₹0" not in texts


def test_left_out_rows_are_counted_not_hidden(client):
    extra = [
        "9001,2026-02-03,North,Gold,1,abc",
        "9002,not a date,North,Gold,1,50",
        "9003,2026-02-03,North,Gold,1,",
    ]
    project = start(client, orders_csv(extra=extra))
    go(client, project)
    b = run(client, project)
    assert b["rows"]["left_out_bad_amount"] == 2 and b["rows"]["left_out_missing_date"] == 1
    assert b["rows"]["amount_left_out"] == "50.00"
    assert any(f["id"] == "data_notes" for f in b["findings"])


def test_concurrent_gate_pattern_includes_briefing_run():
    from analyst_engine.gate import is_heavy

    assert is_heavy("POST", "/api/analysis/projects/x/briefing/run")
    assert not is_heavy("GET", "/api/analysis/projects/x/briefing")


# ---------- calculation and verification ------------------------------------------------------


def rows_for(amounts):
    return [
        {"d": f"2026-0{m}-1{i}", "a": str(a), "q": "2", "r": r}
        for i, (m, a, r) in enumerate(amounts, 1)
    ]


def test_sums_are_exact_not_floating_point():
    rows = [{"d": "2026-01-05", "a": "0.1", "r": "x"} for _ in range(10)] + [
        {"d": "2026-01-06", "a": "0.2", "r": "x"}
    ]
    res = compute.analyse(
        rows, {"measure": "a", "date": "d", "date_format": "iso", "dimensions": ["r"]}, ["R"]
    )
    assert res["total"] == Decimal("1.2")


def test_price_volume_effects_add_up_exactly():
    rows = []
    for month, (qty, amount) in {"01": (10, "100"), "02": (7, "133.33")}.items():
        for day in range(1, 29):
            rows.append({"d": f"2026-{month}-{day:02d}", "a": amount, "q": str(qty), "r": "x"})
    res = compute.analyse(
        rows,
        {"measure": "a", "date": "d", "date_format": "iso", "quantity": "q", "dimensions": ["r"]},
        ["R"],
    )
    pv = res["price_volume"]
    assert (
        pv["volume_effect"] + pv["price_effect"] == pv["change"] == Fraction(res["change"]["delta"])
    )


def test_verifier_catches_a_wrong_number():
    rows = [{"d": f"2026-0{m}-0{d}", "a": "10", "r": "x"} for m in (1, 2) for d in range(1, 9)]
    res = compute.analyse(
        rows, {"measure": "a", "date": "d", "date_format": "iso", "dimensions": ["r"]}, ["R"]
    )
    assert verify.verify(res, ["R"])["status"] == "VERIFIED"
    res["periods"][0]["total"] += 1
    assert verify.verify(res, ["R"])["status"] == "BLOCKED"


def test_blocked_briefing_shows_no_findings(monkeypatch, client):
    project = start(client, orders_csv())
    go(client, project)
    monkeypatch.setattr(
        service.verification,
        "verify",
        lambda r, d: {
            "status": "BLOCKED",
            "checks": [{"name": "x", "ok": False, "expected": "1", "got": "2"}],
            "reason": "disagreed",
        },
    )
    b = run(client, project)
    assert b["findings"] == [] and b["kpis"] == [] and b["verification"]["status"] == "BLOCKED"
    assert report.html_report(b)  # still renders, with the warning


def test_dates_use_only_clear_formats():
    assert compute.parse_date("2026-03-31", "iso").isoformat() == "2026-03-31"
    assert compute.parse_date("2026-03-31T10:00:00+05:30", "iso").isoformat() == "2026-03-31"
    assert compute.parse_date("31/03/2026", "dmy").isoformat() == "2026-03-31"
    assert compute.parse_date("31/03/2026", "mdy") is None
    assert compute.parse_date("31/03/2026", "iso") is None
    assert compute.parse_date("", "iso") is None and compute.parse_date(None, "iso") is None


# ---------- wording helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,style,expected",
    [
        (1234567.891, "indian", "12,34,568"),
        (1234567.891, "international", "1,234,568"),
        (-5000, "indian", "-5,000"),
        (999, "indian", "999"),
    ],
)
def test_number_grouping(value, style, expected):
    assert fmt.number_text(value, 0, style) == expected


def test_currency_and_style_defaults():
    assert fmt.default_style("₹") == "indian" and fmt.default_style("USD") == "international"
    assert (
        fmt.money(1500, "₹", 0, "indian") == "₹1,500" and fmt.money(1500, "INR", 0) == "INR 1,500"
    )


def test_week_and_month_boundaries():
    d = fmt.period_start(__import__("datetime").date(2026, 3, 4), "week")
    assert d.isoformat() == "2026-03-02"
    assert (
        fmt.period_end(__import__("datetime").date(2026, 12, 1), "month").isoformat()
        == "2026-12-31"
    )
