from decimal import Decimal

from analyst_engine.product import formatting as fmt
from analyst_engine.product.columns import readable


def test_axis_ticks_money_are_round_and_cover_values():
    ticks = fmt.axis_ticks([Decimal("612000"), Decimal("857000")], lambda v: fmt.money(v, "INR"))
    assert [t["label"] for t in ticks] == ["₹0", "₹2.5 L", "₹5 L", "₹7.5 L", "₹10 L"]
    assert ticks[-1]["value"] >= 857000


def test_axis_ticks_counts_use_whole_steps():
    ticks = fmt.axis_ticks([1, 2], lambda v: fmt.count(v), whole=True)
    assert all(float(t["value"]).is_integer() for t in ticks)
    assert ticks[-1]["value"] >= 2


def test_axis_ticks_all_zero_and_negative():
    assert fmt.axis_ticks([0, 0], fmt.count) == [{"value": 0.0, "label": "0"}]
    ticks = fmt.axis_ticks([-30, 50], fmt.count, whole=True)
    assert ticks[0]["value"] <= -30 and ticks[-1]["value"] >= 50


def test_readable_column_names():
    assert readable("product_name") == "product name"
    assert readable("orderDate") == "order date"
    assert readable("Region") == "Region"
