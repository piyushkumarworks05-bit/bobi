import numpy as np
import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import relationships as rel

sp = pytest.importorskip("scipy.stats")
H = {"X-Review-Intent": "local-review"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def make_data(n=600, seed=7):
    rng = np.random.default_rng(seed)
    x1 = rng.normal(50, 10, n)
    x2 = rng.normal(5, 2, n)
    region = rng.choice(["North", "South", "East"], n, p=[0.5, 0.3, 0.2])
    noise = rng.normal(0, 3, n)
    y = 3 + 2.0 * x1 - 1.5 * x2 + np.where(region == "South", 4.0, 0.0) + noise
    churn = (rng.random(n) < 1 / (1 + np.exp(-(-1.0 + 0.08 * (x1 - 50) - 0.5 * (x2 - 5))))).astype(
        int
    )
    return {
        "x1": x1,
        "x2": x2,
        "region": region,
        "y": y,
        "churn": churn,
        "x1_copy": x1 * 2 + 1,
        "const": np.ones(n),
    }


def csv_of(d):
    keys = list(d)
    n = len(d[keys[0]])
    return (
        ",".join(keys)
        + "\n"
        + "\n".join(",".join(str(d[k][i]) for k in keys) for i in range(n))
        + "\n"
    ).encode()


def setup(client, d):
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("t.csv", csv_of(d))},
        data={"options": '{"header":true}'},
    )
    ds = r.json()["datasets"][0]["dataset_id"]
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "S", "tables": {"t": ds}, "actor": "P"}
    ).json()["id"]
    s = client.get(f"/api/analysis/projects/{p}/stats/setup").json()
    return p, {c["name"]: c["id"] for c in s["tables"][0]["columns"]}, s


def run(client, p, mode, cfg, confirmed=True):
    return client.post(
        f"/api/analysis/projects/{p}/stats/run",
        headers=H,
        json={
            "actor": "P",
            "confirmed": confirmed,
            "approve_versions": True,
            "mode": mode,
            "config": cfg,
        },
    )


def text(e):
    return " ".join(
        f["text"] + " " + " ".join(o["text"] for o in f["options"]) for f in e["findings"]
    )


def test_setup_marks_categories(client):
    p, col, s = setup(client, make_data(100))
    by = {c["name"]: c for c in s["tables"][0]["columns"]}
    assert (
        by["region"]["category"]
        and by["x1"]["number"]
        and by["churn"]["binary"]
        and "drivers" in s["modes"]
    )


def test_correlation_matches_scipy(client):
    d = make_data()
    p, col, _ = setup(client, d)
    r = run(client, p, "correlations", {"table": "t", "columns": [col["x1"], col["x2"], col["y"]]})
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["verification"]["status"] == "VERIFIED"
    top = e["pairs"][0]
    assert {top["a_name"], top["b_name"]} == {"x1", "y"}
    res = sp.pearsonr(d["x1"], d["y"])
    assert top["r"] == pytest.approx(res.statistic, abs=1e-9)
    ci = res.confidence_interval()
    assert top["low"] == pytest.approx(ci.low, abs=1e-6) and top["high"] == pytest.approx(
        ci.high, abs=1e-6
    )
    assert top["clear"] and "statistically clear" in text(e) and "does not show cause" in text(e)


def test_correlation_refuses_constant_and_flags_extreme_driven(client):
    d = make_data(300)
    p, col, _ = setup(client, d)
    assert (
        run(
            client, p, "correlations", {"table": "t", "columns": [col["x1"], col["const"]]}
        ).status_code
        >= 400
    )
    rng = np.random.default_rng(1)
    a, b = rng.normal(size=300), rng.normal(size=300)
    a[:2], b[:2] = 60, 60
    p, col, _ = setup(client, {"a": a, "b": b})
    e = run(client, p, "correlations", {"table": "t", "columns": [col["a"], col["b"]]}).json()
    assert e["pairs"][0]["extreme_driven"] and "few rows drive" in text(e)


def test_linear_drivers_match_a_direct_calculation_and_scipy(client):
    d = make_data()
    p, col, _ = setup(client, d)
    cfg = {
        "table": "t",
        "target": col["y"],
        "target_kind": "number",
        "predictors": [
            {"column": col["x1"], "kind": "number"},
            {"column": col["x2"], "kind": "number"},
            {"column": col["region"], "kind": "category"},
        ],
    }
    r = run(client, p, "drivers", cfg)
    assert r.status_code == 200, r.text
    e = r.json()
    assert (
        e["verification"]["status"] == "VERIFIED"
        and e["warnings"] == []
        or e["verification"]["status"] == "VERIFIED"
    )
    n = len(d["y"])
    X = np.column_stack(
        [
            np.ones(n),
            d["x1"],
            d["x2"],
            (d["region"] == "North") * 1.0 * 0 + (d["region"] == "South"),
            d["region"] == "West",
        ][:4]
    )
    # baseline is the most common level (North); dummies are East and South in that order
    X = np.column_stack(
        [
            np.ones(n),
            d["x1"],
            d["x2"],
            (d["region"] == "East") * 1.0,
            (d["region"] == "South") * 1.0,
        ]
    )
    beta = np.linalg.solve(X.T @ X, X.T @ d["y"])
    resid = d["y"] - X @ beta
    s2 = resid @ resid / (n - 5)
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * s2)
    got = {c["name"]: c for c in e["coefs"]}
    for name, j in (("x1", 1), ("x2", 2), ("region = East", 3), ("region = South", 4)):
        assert got[name]["coef"] == pytest.approx(beta[j], rel=1e-8, abs=1e-8)
        assert got[name]["se"] == pytest.approx(se[j], rel=1e-8)
        assert got[name]["p"] == pytest.approx(
            2 * sp.t.sf(abs(beta[j] / se[j]), n - 5), rel=1e-6, abs=1e-12
        )
    assert e["intercept"] == pytest.approx(beta[0], rel=1e-8)
    assert e["r2"] == pytest.approx(
        1 - resid @ resid / ((d["y"] - d["y"].mean()) ** 2).sum(), abs=1e-10
    )
    assert got["x1"]["coef"] == pytest.approx(2.0, abs=0.1) and got["region = South"][
        "coef"
    ] == pytest.approx(4.0, abs=1.0)
    assert e["out_r2"] > 0.9
    t = text(e)
    assert "held the same" in t and "most common group (North)" in t
    for bad in (" because ", " due to ", " leads to ", " causes "):
        assert bad not in t.lower()


def test_logistic_matches_an_independent_optimiser(client):
    d = make_data(1500, seed=3)
    p, col, _ = setup(client, d)
    cfg = {
        "table": "t",
        "target": col["churn"],
        "target_kind": "binary",
        "predictors": [
            {"column": col["x1"], "kind": "number"},
            {"column": col["x2"], "kind": "number"},
        ],
    }
    r = run(client, p, "drivers", cfg)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["verification"]["status"] == "VERIFIED"
    from scipy.optimize import minimize

    X = np.column_stack([np.ones(len(d["y"])), d["x1"], d["x2"]])
    y = d["churn"].astype(float)
    f = lambda b: float(np.sum(np.logaddexp(0, X @ b) - y * (X @ b)))  # noqa: E731
    g = lambda b: X.T @ (1 / (1 + np.exp(-(X @ b))) - y)  # noqa: E731
    best = minimize(f, np.zeros(3), jac=g, method="BFGS", options={"gtol": 1e-9})
    assert e["intercept"] == pytest.approx(best.x[0], abs=1e-4)
    got = {c["name"]: c for c in e["coefs"]}
    assert got["x1"]["coef"] == pytest.approx(best.x[1], abs=1e-5) and got["x2"][
        "coef"
    ] == pytest.approx(best.x[2], abs=1e-4)
    assert -e["ll"] == pytest.approx(best.fun, rel=1e-8)
    assert e["auc"] is not None and e["auc"] > 0.6
    assert "odds" in text(e) and "coin flip" in text(e)


def test_refusals(client):
    d = make_data(600)
    p, col, _ = setup(client, d)
    num = lambda c: {"column": col[c], "kind": "number"}  # noqa: E731
    base = {"table": "t", "target": col["y"], "target_kind": "number"}
    r = run(client, p, "drivers", {**base, "predictors": [num("x1"), num("x1_copy")]})
    assert r.status_code >= 400 and "repeat each other" in r.text
    assert (
        run(client, p, "drivers", {**base, "predictors": [num("x1")]}, confirmed=False).status_code
        >= 400
    )
    r = run(client, p, "drivers", {**base, "predictors": [num("const")]})
    assert r.status_code >= 400 and "same value" in r.text
    r = run(
        client, p, "drivers", {**base, "predictors": [{"column": col["x1"], "kind": "category"}]}
    )
    assert r.status_code >= 400 and "categories" in r.text
    # a column that IS the outcome in disguise
    d2 = make_data(800)
    d2["leak"] = d2["churn"] * 5.0 + 1
    p2, col2, _ = setup(client, d2)
    r = run(
        client,
        p2,
        "drivers",
        {
            "table": "t",
            "target": col2["churn"],
            "target_kind": "binary",
            "predictors": [{"column": col2["leak"], "kind": "number"}],
        },
    )
    assert r.status_code >= 400 and ("almost perfectly" in r.text or "repeat" in r.text)
    # too few rows
    p3, col3, _ = setup(client, make_data(40))
    r = run(
        client,
        p3,
        "drivers",
        {
            "table": "t",
            "target": col3["y"],
            "target_kind": "number",
            "predictors": [
                {"column": col3["x1"], "kind": "number"},
                {"column": col3["x2"], "kind": "number"},
                {"column": col3["region"], "kind": "category"},
                {"column": col3["churn"], "kind": "number"},
            ],
        },
    )
    assert r.status_code >= 400 and "usable rows" in r.text
    # unreadable text in a number column
    d4 = make_data(200)
    d4["x1"] = np.where(np.arange(200) % 3 == 0, "n/a", d4["x1"].astype(str))
    p4, col4, _ = setup(client, d4)
    r = run(
        client,
        p4,
        "drivers",
        {
            "table": "t",
            "target": col4["y"],
            "target_kind": "number",
            "predictors": [num_c(col4, "x1")],
        },
    )
    assert r.status_code >= 400 and "90%" in r.text


def num_c(col, name):
    return {"column": col[name], "kind": "number"}


def test_overfitting_is_flagged_for_many_noise_columns(client):
    rng = np.random.default_rng(11)
    n = 125
    d = {f"n{i}": rng.normal(size=n) for i in range(8)}
    d["y"] = rng.normal(size=n)
    p, col, _ = setup(client, d)
    cfg = {
        "table": "t",
        "target": col["y"],
        "target_kind": "number",
        "predictors": [{"column": col[f"n{i}"], "kind": "number"} for i in range(8)],
    }
    r = run(client, p, "drivers", cfg)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["out_r2"] is not None and e["out_r2"] < e["r2"]
    assert "may_be_overfit" in e["warnings"] and "Possible overfitting" in text(e) + " ".join(
        f["title"] for f in e["findings"]
    )


def test_overlapping_columns_are_flagged(client):
    rng = np.random.default_rng(5)
    a = rng.normal(size=400)
    d = {"a": a, "b": a + rng.normal(scale=0.02, size=400), "y": a + rng.normal(size=400)}
    p, col, _ = setup(client, d)
    e = run(
        client,
        p,
        "drivers",
        {
            "table": "t",
            "target": col["y"],
            "target_kind": "number",
            "predictors": [num_c(col, "a"), num_c(col, "b")],
        },
    ).json()
    assert "overlapping_columns" in e["warnings"] and "overlaps heavily" in text(e)


def test_two_group_comparison_matches_scipy(client):
    rng = np.random.default_rng(2)
    n = 300
    g = rng.choice(["A", "B"], n)
    v = rng.normal(100, 15, n) + np.where(g == "B", 6, 0)
    p, col, _ = setup(client, {"v": v, "g": g})
    e = run(
        client,
        p,
        "compare",
        {"table": "t", "value": col["v"], "value_kind": "number", "group": col["g"]},
    ).json()
    assert e["verification"]["status"] == "VERIFIED" and e["test"] == "Welch t-test"
    res = sp.ttest_ind(v[g == "B"], v[g == "A"], equal_var=False)
    assert e["t"] == pytest.approx(res.statistic, rel=1e-9) and e["p"] == pytest.approx(
        res.pvalue, rel=1e-6
    )
    ci = res.confidence_interval()
    assert e["low"] == pytest.approx(ci.low, abs=1e-6) and e["high"] == pytest.approx(
        ci.high, abs=1e-6
    )
    assert "averages" in text(e) and "higher than A" in text(e)


def test_anova_and_chi_square_match_scipy(client):
    rng = np.random.default_rng(4)
    n = 450
    g = rng.choice(["A", "B", "C"], n)
    v = rng.normal(10, 3, n) + np.where(g == "C", 2, 0)
    other = rng.choice(["x", "y", "z"], n)
    other = np.where((g == "A") & (rng.random(n) < 0.4), "x", other)
    p, col, _ = setup(client, {"v": v, "g": g, "o": other})
    e = run(
        client,
        p,
        "compare",
        {"table": "t", "value": col["v"], "value_kind": "number", "group": col["g"]},
    ).json()
    res = sp.f_oneway(*[v[g == k] for k in "ABC"])
    assert (
        e["test"] == "One-way ANOVA"
        and e["f"] == pytest.approx(res.statistic, rel=1e-9)
        and e["p"] == pytest.approx(res.pvalue, rel=1e-6)
    )
    assert "does not say which groups differ" in text(e)
    c = run(
        client,
        p,
        "compare",
        {"table": "t", "value": col["g"], "value_kind": "category", "group": col["o"]},
    ).json()
    assert c["verification"]["status"] == "VERIFIED"
    table = [[int(((g == a) & (other == b)).sum()) for b in "xyz"] for a in "ABC"]
    chi = sp.chi2_contingency(table, correction=False)
    assert c["chi2"] == pytest.approx(chi.statistic, rel=1e-9) and c["p"] == pytest.approx(
        chi.pvalue, rel=1e-6
    )
    assert c["cramers_v"] == pytest.approx(
        sp.contingency.association(table, method="cramer", correction=False), rel=1e-9
    )


def test_outliers_match_numpy(client):
    rng = np.random.default_rng(9)
    v = rng.normal(100, 10, 500)
    v[:4] = [900, 1000, -300, 800]
    p, col, _ = setup(client, {"v": v, "w": rng.normal(size=500)})
    e = run(client, p, "outliers", {"table": "t", "columns": [col["v"], col["w"]]}).json()
    assert e["verification"]["status"] == "VERIFIED"
    q1, q3 = np.percentile(v, [25, 75])
    lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    c = next(x for x in e["columns"] if x["name"] == "v")
    assert (
        c["below"] == int((v < lo).sum()) and c["above"] == int((v > hi).sum()) and c["above"] >= 3
    )
    assert "Check whether the unusual values are real" in text(e)


def test_tampering_is_caught_by_the_independent_checks():
    rng = np.random.default_rng(1)
    rows = [
        {"a": str(x), "b": str(2 * x + rng.normal()), "y": str(x + rng.normal())}
        for x in rng.normal(size=200)
    ]
    names = {"a": "a", "b": "b", "y": "y"}
    r = rel.drivers_linear(rows, names, "y", [{"column": "a", "kind": "number"}])
    assert all(c["ok"] for c in rel.verify_drivers(r))
    r["_beta"] = r["_beta"].copy()
    r["_beta"][1] += 0.05
    assert not all(c["ok"] for c in rel.verify_drivers(r))
    cr = rel.correlations(rows, names, ["a", "b"])
    cr["pairs"][0]["r"] -= 0.01
    assert not all(c["ok"] for c in rel.verify_correlations(cr))


def test_latest_and_report(client):
    d = make_data(200)
    p, col, _ = setup(client, d)
    assert client.get(f"/api/analysis/projects/{p}/stats/outliers").json() == {"exists": False}
    run(client, p, "outliers", {"table": "t", "columns": [col["x1"]]})
    assert client.get(f"/api/analysis/projects/{p}/stats/outliers").json()["mode"] == "outliers"
    assert (
        "Relationships" in client.get(f"/api/analysis/projects/{p}/stats/outliers/report.html").text
    )
    assert client.get(f"/api/analysis/projects/{p}/stats/nope").status_code >= 400


def test_forecast_range_is_a_proper_prediction_interval():
    import datetime as dt
    from decimal import Decimal

    from analyst_engine.consult import deeper

    totals = [1000, 1210, 1150, 1390, 1420, 1610, 1580, 1800]
    periods = [
        {
            "complete": True,
            "total": Decimal(t),
            "label": f"M{i}",
            "start": dt.date(2026, i + 1, 1),
            "end": dt.date(2026, i + 1, 28),
        }
        for i, t in enumerate(totals)
    ]
    t = deeper.trend(periods, "month")
    x = np.arange(len(totals), dtype=float)
    y = np.array(totals, dtype=float)
    res = sp.linregress(x, y)
    n = len(x)
    s = np.sqrt(np.sum((y - (res.intercept + res.slope * x)) ** 2) / (n - 2))
    x0 = n
    half = (
        sp.t.ppf(0.975, n - 2)
        * s
        * np.sqrt(1 + 1 / n + (x0 - x.mean()) ** 2 / np.sum((x - x.mean()) ** 2))
    )
    assert float(t["forecast"]) == pytest.approx(res.intercept + res.slope * x0, rel=1e-9)
    assert float(t["high"] - t["forecast"]) == pytest.approx(half, rel=1e-5)


def _inter_data(n=400, seed=11):
    rng = np.random.default_rng(seed)
    a = rng.normal(10, 2, n)
    b = rng.normal(5, 1.5, n)
    y = 1 + 0.5 * a + 0.8 * b + 0.6 * (a - a.mean()) * (b - b.mean()) + rng.normal(0, 1, n)
    hit = (rng.random(n) < 1 / (1 + np.exp(-(0.2 + 0.3 * (a - 10) * (b - 5) / 3)))).astype(int)
    return {"a": a, "b": b, "y": y, "hit": hit}


def test_interaction_term_is_found_verified_and_matches_numpy(client):
    d = _inter_data()
    p, col, _ = setup(client, d)
    cfg = {
        "table": "t",
        "target": col["y"],
        "target_kind": "number",
        "predictors": [{"column": col["a"], "kind": "number"}, {"column": col["b"], "kind": "number"}],
        "interactions": [[col["a"], col["b"]]],
    }
    r = run(client, p, "drivers", cfg)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["verification"]["status"] == "VERIFIED", [c for c in e["verification"]["checks"] if not c["ok"]]
    assert any("product of centred columns" in c["name"] for c in e["verification"]["checks"])
    term = next(c for c in e["coefs"] if c["kind"] == "interaction")
    prod = (d["a"] - d["a"].mean()) * (d["b"] - d["b"].mean())
    X = np.column_stack([np.ones(len(d["y"])), d["a"], d["b"], prod])
    beta = np.linalg.lstsq(X, d["y"], rcond=None)[0]
    assert abs(term["coef"] - beta[3]) < 1e-8 and term["p"] < 1e-6
    assert "depend on" in text(e) and "stronger where" in text(e)
    # without the interaction the same columns do not capture it
    base = {**cfg, "interactions": []}
    e0 = run(client, p, "drivers", base).json()
    assert e0["r2"] < e["r2"]


def test_interaction_in_logistic_and_refusals(client):
    d = _inter_data()
    p, col, _ = setup(client, d)
    cfg = {
        "table": "t",
        "target": col["hit"],
        "target_kind": "binary",
        "predictors": [{"column": col["a"], "kind": "number"}, {"column": col["b"], "kind": "number"}],
        "interactions": [[col["a"], col["b"]]],
    }
    r = run(client, p, "drivers", cfg)
    assert r.status_code == 200, r.text
    assert r.json()["verification"]["status"] == "VERIFIED"
    assert any(c["kind"] == "interaction" for c in r.json()["coefs"])
    for bad in ([[col["a"], col["a"]]], [[col["a"], col["y"]]], [[col["a"]]]):
        assert run(client, p, "drivers", {**cfg, "interactions": bad}).status_code >= 400


def test_tampered_interaction_column_is_caught():
    from analyst_engine.consult import relationships

    d = _inter_data()
    rows = [{"a": str(a), "b": str(b), "y": str(y)} for a, b, y in zip(d["a"], d["b"], d["y"])]
    r = relationships.drivers_linear(rows, {"a": "A", "b": "B", "y": "Y"}, "y", [{"column": "a", "kind": "number"}, {"column": "b", "kind": "number"}], [("a", "b")])
    r["_inter"][0]["a"] = r["_inter"][0]["a"] + 1.0 * (np.arange(len(r["_inter"][0]["a"])) % 2)
    assert not all(c["ok"] for c in relationships.verify_drivers(r))
