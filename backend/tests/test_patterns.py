import random
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from test_deeper import H, brief, csv_of

from analyst_engine.api import create_app
from analyst_engine.consult import patterns


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def seasonal_rows(years=3, seed=1):
    rnd = random.Random(seed)
    rows, n = [], 0
    base = {12: 3.0, 11: 2.0, 1: 0.6, 2: 0.7}
    d = date(2023, 1, 1)
    while d < date(2023 + years, 1, 1):
        for _ in range(3):
            n += 1
            c = f"c{rnd.randint(1, 80)}"
            rows.append(
                (
                    d.isoformat(),
                    c,
                    round(
                        100 * base.get(d.month, 1.0) + (d.weekday() >= 5) * 40 + rnd.randint(0, 5),
                        2,
                    ),
                )
            )
        d += timedelta(days=1)
    return rows


def run(client, rows):
    b = brief(client, csv_of(rows))
    assert b["verification"]["status"] == "VERIFIED"
    p = client.get("/api/analysis/projects").json()[-1]["id"]
    r = client.post(f"/api/analysis/projects/{p}/briefing/patterns", headers=H, json={"actor": "P"})
    assert r.status_code == 200, r.text
    return p, r.json()


def test_patterns_verified_and_findings_make_sense(client):
    p, r = run(client, seasonal_rows())
    assert r["verification"]["status"] == "VERIFIED", [
        c for c in r["verification"]["checks"] if not c["ok"]
    ]
    assert r["seasonal"]["enough"] and r["weekday"]["enough"]
    ids = {f["id"] for f in r["findings"]}
    assert {"seasonal", "weekday", "cohort", "rfm"} <= ids
    s = next(f for f in r["findings"] if f["id"] == "seasonal")
    assert "December" in s["text"] and "not a forecast" in s["text"]
    assert float(r["seasonal"]["index"]["December"]) > float(r["seasonal"]["index"]["January"])
    assert (
        client.get(f"/api/analysis/projects/{p}/briefing/patterns").json()["verification"]["status"]
        == "VERIFIED"
    )


def test_customers_are_never_named(client):
    _, r = run(client, seasonal_rows())
    assert "c17" not in str(r)


def test_short_history_says_not_enough(client):
    rows = seasonal_rows(years=1)
    _, r = run(client, rows)
    assert r["seasonal"]["enough"] is False
    assert not any(f["id"] == "seasonal" for f in r["findings"])


def test_seasonal_index_matches_a_direct_calculation():
    rows = seasonal_rows(seed=3)
    parsed = [
        (date.fromisoformat(d), __import__("decimal").Decimal(str(a)), None, ()) for d, c, a in rows
    ]
    s = patterns.seasonality(parsed)
    import numpy as np
    import pandas as pd

    df = pd.DataFrame({"d": [p[0] for p in parsed], "a": [float(p[1]) for p in parsed]})
    m = df.groupby(pd.to_datetime(df.d).dt.to_period("M")).a.sum()
    y = m.values
    ratios = {}
    for i in range(6, len(y) - 6):
        ma = (y[i - 6] / 2 + y[i - 5 : i + 6].sum() + y[i + 6] / 2) / 12
        ratios.setdefault(m.index[i].month, []).append(y[i] / ma)
    raw = {k: np.mean(v) for k, v in ratios.items()}
    mean = np.mean(list(raw.values()))
    for k, v in raw.items():
        assert abs(float(s["index"][k]) - v / mean) < 1e-9


def test_tampering_blocks(client, monkeypatch):
    orig = patterns.analyse

    def bad(parsed, keys):
        r = orig(parsed, keys)
        r["rfm"]["segments"][0]["customers"] += 1
        return r

    monkeypatch.setattr(patterns, "analyse", bad)
    _, r = run(client, seasonal_rows())
    assert r["verification"]["status"] == "BLOCKED" and r["findings"] == []
