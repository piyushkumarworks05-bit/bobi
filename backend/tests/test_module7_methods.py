"""Independently derived examples for the default investigation methods."""

from datetime import date
from fractions import Fraction as F
from math import log

import pytest

from analyst_engine.analysis import investigation_compute as calc
from analyst_engine.analysis.investigation_contracts import InvestigationPlan
from test_module7 import CASES, start, step
from test_module7 import engine as method_engine  # noqa: F401


def entry(key, amount, quantity, product, region="East"):
    return calc.Entry(
        key, date(2025, 3, 1), (region,), {"target": F(amount), "units": F(quantity)}, {}, product
    )


def test_product_formulas_with_price_volume_mix_new_and_lost():
    before = [
        entry("a-x", 100, 10, "X"),
        entry("a-y", 100, 5, "Y", "West"),
        entry("a-lost", 30, 3, "Lost", "West"),
    ]
    after = [
        entry("b-x", 144, 12, "X", "West"),
        entry("b-y", 160, 8, "Y"),
        entry("b-new", 50, 5, "New"),
    ]
    plan = InvestigationPlan(
        dimensions=["t.c_region"], quantity_metric="units", product_dimension="t.c_product"
    )
    result = calc.decompose((before, after), plan)
    drivers = {r["id"]: F(r["contribution"]) for r in result["drivers"]}
    assert drivers == {
        "price": F(24),
        "volume": F(200, 3),
        "mix": F(40, 3),
        "new": F(50),
        "lost": F(-30),
    }
    assert sum(drivers.values()) == F(124)
    assert result["residual"] == "0"
    assert result["method"] == calc.PVM_METHOD
    for product in result["product_attribution"]:
        assert sum(F(v) for v in product["components"].values()) == F(product["change"])
    assert {r["key"][0]: F(r["change"]) for r in result["segments"]} == {
        "East": F(110),
        "West": F(14),
    }


@pytest.mark.parametrize(("after", "orders"), [(220, 11), (100, 20)])
def test_orders_aov_uses_lmdi_including_equal_revenue_limit(after, orders):
    pair = ([entry("a1", 90, 1, "X"), entry("a2", 10, 9, "X")], [entry("b", after, orders, "X")])
    result = calc.decompose(pair, InvestigationPlan(orders_metric="units"))
    expected_mean = 100 if after == 100 else (after - 100) / log(after / 100)
    assert float(result["lmdi"]["log_mean"]) == pytest.approx(expected_mean)
    assert result["lmdi"]["aov"] == ["10", calc.exact(F(after, orders))]
    contributions = {r["id"]: F(r["contribution"]) for r in result["drivers"]}
    assert float(contributions["orders"]) == pytest.approx(expected_mean * log(orders / 10))
    assert float(contributions["aov"]) == pytest.approx(expected_mean * log(after / orders / 10))
    assert sum(contributions.values()) + F(result["residual"]) == after - 100
    assert result["method"] == calc.LMDI_METHOD


def test_zero_revenue_lmdi_is_unavailable_without_shapley_fallback():
    pair = ([entry("a", 0, 3, "X")], [entry("b", 4, 4, "X")])
    result = calc.decompose(pair, InvestigationPlan(orders_metric="units"))
    assert not result["drivers"]
    assert result["residual"] == "4"
    assert result["lmdi"]["unavailable"]
    assert result["method"] == calc.LMDI_METHOD


def test_existing_order_factor_definition_selects_lmdi():
    plan = InvestigationPlan(
        factors=[
            {"label": "AOV", "numerator": "target", "denominator": "metric-order"},
            {"label": "Orders", "numerator": "metric-order"},
        ]
    )
    assert plan.order_measure == "metric-order"


def test_welch_unequal_variances_and_sample_sizes():
    result = calc.welch([[F(1), F(2), F(3)], [F(2), F(4), F(6), F(8)]])
    # Means 2 and 5, sample variances 1 and 20/3, standard error sqrt(2).
    assert float(result["statistic"]) == pytest.approx(3 / 2**0.5)
    assert F(result["degrees_of_freedom"]) == F(216, 53)
    assert 0.05 < float(result["p_value_two_sided"]) < 0.15
    assert result["verdict"] == "within_normal_variation"


def test_welch_reports_constant_and_insufficient_series():
    assert calc.welch([[F(1)], [F(2), F(3)]])["verdict"] == "insufficient"
    stable = calc.welch([[F(2)] * 3, [F(2)] * 4])
    shifted = calc.welch([[F(2)] * 3, [F(3)] * 4])
    assert stable["statistic"] is shifted["statistic"] is None
    assert stable["verdict"] == "within_normal_variation"
    assert shifted["verdict"] == "outside_normal_variation"


def test_orders_method_through_approved_investigation(method_engine):  # noqa: F811
    engine = method_engine
    # For this fixture there are exactly ten orders per day in both periods.
    case = {
        **CASES["price_cut"],
        "metrics": [
            CASES["price_cut"]["metrics"][0],
            {
                **CASES["price_cut"]["metrics"][1],
                "name": "Orders",
                "definition": "Confirmed order totals.",
            },
        ],
    }
    initial, _ = start(engine, case)
    plan = {
        **initial["plan"],
        "orders_metric": initial["plan"]["quantity_metric"],
        "quantity_metric": None,
    }
    record = engine.start_investigation(initial["source_query_id"], plan, "Reviewer")
    record = step(engine, record)
    assert record["step_results"]["define"]["noise"]["method"] == calc.WELCH_METHOD
    record = step(engine, record)
    result = record["step_results"]["decompose"]
    assert result["method"] == calc.LMDI_METHOD
    assert {row["id"]: F(row["contribution"]) for row in result["drivers"]} == {
        "orders": 0,
        "aov": -140,
    }
