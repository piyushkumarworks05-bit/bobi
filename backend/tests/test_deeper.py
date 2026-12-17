from collections import defaultdict
from fractions import Fraction

import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import deeper

H = {"X-Review-Intent": "local-review"}


def csv_of(rows):
    return (
        "order_id,order_date,customer_id,amount\n"
        + "\n".join(f"{i},{d},{c},{a}" for i, (d, c, a) in enumerate(rows, 1))
        + "\n"
    ).encode()


def monthly(totals, customer="c1"):
    """One row on the 1st and one on the 28th of each month; month total = totals[i] exactly."""
    rows = []
    for i, t in enumerate(totals):
        m = i + 1
        rows += [(f"2026-{m:02d}-01", customer, t - 1), (f"2026-{m:02d}-28", customer, 1)]
    rows.append(
        (
            "2026-%02d-31" % (len(totals))
            if len(totals) in (1, 3, 5, 7, 8)
            else f"2026-{len(totals):02d}-28",
            customer,
            0,
        )
    )
    return rows


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def brief(client, data, **mapping):
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("o.csv", data)},
        data={"options": '{"header":true}'},
    )
    assert r.status_code == 200, r.text
    ds = r.json()["datasets"][0]["dataset_id"]
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "S", "tables": {"o": ds}, "actor": "P"}
    ).json()["id"]
    setup = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()
    m = {"table": "o", **setup["tables"][0]["suggested"], "measure_kind": "money", "dimensions": []}
    m.update(mapping)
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
    if r.status_code != 200:
        return r
    return client.post(
        f"/api/analysis/projects/{p}/briefing/run", headers=H, json={"actor": "P"}
    ).json()


def text(b):
    return " ".join(f["text"] for f in b["findings"])


def test_steady_trend_gives_an_exact_forecast_labelled_as_estimate(client):
    b = brief(client, csv_of(monthly([1000 + 200 * i for i in range(8)])), customer=None)
    t = b["deeper"]["trend"]
    assert b["verification"]["status"] == "VERIFIED"
    assert t["kind"] == "ESTIMATE" and t["steady"] and t["slope_per_period"] == "200.00"
    assert t["forecast"] == "2600.00" and t["next_period"] == "Sep 2026" and t["fit_r2"] == "1.000"
    f = next(x for x in b["findings"] if x["id"] == "trend")
    assert "rising by about" in f["text"] and "Sep 2026" in f["text"] and "an estimate" in f["text"]
    assert f["options"][0]["label"].startswith("Option to consider")


def test_no_steady_direction_means_no_forecast(client):
    b = brief(client, csv_of(monthly([1000, 3000] * 4)), customer=None)
    f = next(x for x in b["findings"] if x["id"] == "trend")
    assert "without a steady direction" in f["text"] and "forecast is given" in f["text"]
    assert b["deeper"]["trend"]["steady"] is False


def test_too_few_periods_means_no_trend_and_no_unusual_claim(client):
    b = brief(client, csv_of(monthly([1000, 1100, 1200])), customer=None)
    assert b["deeper"] == {} or "trend" not in b["deeper"]
    assert not [f for f in b["findings"] if f["id"] in ("trend", "unusual")]


def test_unusual_change_compares_exactly_with_every_earlier_change(client):
    big = brief(client, csv_of(monthly([1000, 1100, 1050, 1100, 1000, 3000])), customer=None)
    u = big["deeper"]["unusual_change"]
    assert (
        u["larger_than_any_earlier"]
        and u["latest_change"] == "2000.00"
        and u["biggest_earlier_change"] == "100.00"
    )
    assert "larger than every one of the 4 earlier" in text(big)
    calm = brief(client, csv_of(monthly([1000, 1100, 1050, 1100, 1000, 1080])), customer=None)
    assert not calm["deeper"]["unusual_change"]["larger_than_any_earlier"]
    assert "within the range" in text(calm)


def cohort_rows():
    rows, orders = [], defaultdict(set)
    for month in range(1, 7):
        for k in range(1, 4 + month * 2):  # customers join over time
            if (k + month) % 3 != 0 or month == k:  # some skip months
                orders[k].add(month)
    for k, months in orders.items():
        for m in sorted(months):
            rows.append((f"2026-{m:02d}-{(k % 27) + 1:02d}", f"cust{k:03d}", 100 + k))
    rows += [("2026-01-01", "cust001", 1), ("2026-06-30", "cust001", 1)]  # spans full months
    return rows


def brute(rows):
    months = defaultdict(set)
    for d, c, _ in rows:
        months[c].add(int(d[5:7]))
    complete = set(range(1, 7))
    cohorts = defaultdict(lambda: [0, 0])
    for c, ms in months.items():
        first = min(ms)
        if first in complete and first + 1 in complete:
            cohorts[first][0] += 1
            cohorts[first][1] += (first + 1) in ms
    repeat = sum(1 for c in months if sum(1 for d, cc, _ in rows if cc == c) >= 2)
    total = defaultdict(Fraction)
    for _, c, a in rows:
        total[c] += a
    ranked = sorted(total.values(), reverse=True)
    return cohorts, repeat, len(months), ranked


def test_customer_cohorts_match_a_brute_force_calculation_and_are_verified(client):
    rows = cohort_rows()
    b = (
        brief(client, csv_of(rows), customer="customer_id")
        if False
        else brief(client, csv_of(rows))
    )
    cohorts, repeat, n, ranked = brute(rows)
    c = b["deeper"]["customers"]
    assert b["verification"]["status"] == "VERIFIED" and c["enough"]
    assert c["customers"] == n and c["repeat_customers"] == repeat
    got = {k["period"]: (k["customers"], k["ordered_again_next_period"]) for k in c["cohorts"]}
    month = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    assert got == {f"{month[m - 1]} 2026": tuple(v) for m, v in cohorts.items()}
    assert Fraction(c["top_customer_share_pct"]) == pytest.approx(
        float(ranked[0] / sum(ranked) * 100), abs=0.06
    )
    assert any(x["name"].startswith("cohort") for x in b["verification"]["checks"])
    # customers are never named anywhere in the findings or the structured output
    assert "cust0" not in text(b) and "cust0" not in str(c)


def test_report_does_not_name_customers(client):
    from analyst_engine.consult import report

    b = brief(client, csv_of(cohort_rows()))
    assert "cust0" not in report.html_report(b)


def test_few_customers_gives_a_plain_message(client):
    rows = [(f"2026-{m:02d}-{d}", f"c{m % 3}", 10) for m in range(1, 7) for d in ("01", "28")]
    b = brief(client, csv_of(rows))
    assert "fewer than 5" in text(b)


def test_customer_analysis_needs_a_date_column(client):
    r = brief(client, csv_of(cohort_rows()), date=None, date_format=None)
    assert r.status_code >= 400 and "date" in r.text.lower()


def test_independent_check_catches_a_wrong_trend_or_cohort(client):
    from analyst_engine.consult import compute

    rows = [{"d": d, "c": c, "a": str(a)} for d, c, a in cohort_rows()]
    mapping = {"measure": "a", "date": "d", "date_format": "iso", "dimensions": [], "customer": "c"}
    result = compute.analyse(rows, mapping, [], "month")
    keys = result["_keys"]
    assert all(c["ok"] for c in deeper.verify_deeper(result, keys, "month"))
    result["deeper"]["customers"]["cohorts"][0]["kept"] += 1
    assert not all(c["ok"] for c in deeper.verify_deeper(result, keys, "month"))
    result = compute.analyse(rows, mapping, [], "month")
    if result["deeper"]["trend"]:
        result["deeper"]["trend"]["slope"] += 1
        assert not all(c["ok"] for c in deeper.verify_deeper(result, keys, "month"))


def test_customer_column_is_suggested_by_name(client):
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("o.csv", csv_of(cohort_rows()))},
        data={"options": '{"header":true}'},
    )
    ds = r.json()["datasets"][0]["dataset_id"]
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "S", "tables": {"o": ds}, "actor": "P"}
    ).json()["id"]
    s = client.get(f"/api/analysis/projects/{p}/briefing/setup").json()["tables"][0]
    assert s["suggested"]["customer"] == next(
        c["id"] for c in s["customers"] if c["name"] == "customer_id"
    )
