"""Regression checks for annual statement imports through BOBI."""
import pytest
from analyst_engine.product.service import ApiFailure
from test_bobi_performance import run, metrics

def record(start,end,sales,profit,currency="USD"):
    return dict(period_start=start,period_end=end,revenue=str(sales),net_profit=str(profit),currency=currency)

FIRST=record("2022-01-01","2022-12-31",100,-5)
SECOND=record("2023-01-01","2023-12-31",120,6)
LEAP=record("2024-01-01","2024-12-31",90,9)


def test_unsorted_leap_year():
    info,dash,ev=run([LEAP,FIRST,SECOND])
    assert metrics(info)["Latest fiscal revenue"]=="90.00"
    assert metrics(info)["Revenue change vs prior fiscal year"]=="-30.00"
    assert metrics(info)["Net margin change"]=="+5.00 pp"
    assert "2024-12-31" in info["summary"] and "2023-12-31" in info["summary"]
    assert all("month" not in c["title"] for c in dash["charts"])
    assert all(ev[f["id"]]["rows"] for f in info["findings"])
    assert any("decline" in x for x in info["priorities"])


def test_gap():
    info=run([FIRST,LEAP])[0]
    assert not any("change" in key.lower() for key in metrics(info))
    assert "Missing fiscal periods" in str(info["warnings"])


@pytest.mark.parametrize("bad",[FIRST,record("2022-12-31","2023-12-30",1,1),
    record("2025-12-31","2025-01-01",1,1),record("2026-01-01","2026-12-31",1,1)])
def test_ambiguous_periods(bad):
    with pytest.raises(ApiFailure):
        run([FIRST,bad])


def test_mixed_units():
    info,dash,_=run([FIRST,dict(SECOND,currency="GBP")])
    assert "Latest fiscal revenue" not in metrics(info)
    assert "Reported net profit" not in metrics(info)
    assert dash["charts"]==[]


def test_calendar_and_53_week_year():
    info=run([record("2022-01-02","2022-12-31",100,5),record("2023-01-01","2024-01-06",150,4)])[0]
    assert metrics(info)["Revenue change vs prior fiscal year"]=="50.00"
    assert "371 days" in str(info["audit"])
    assert "length" in str(info["warnings"])


def test_sparse_annual_and_zero_base():
    info,dash,_=run([dict(date=f"{year}-12-31",revenue="2") for year in (2022,2023,2024)])
    assert not dash["charts"] and info["mapping"]["period_data"]
    info=run([dict(FIRST,revenue="0"),SECOND])[0]
    assert "Net margin change" not in metrics(info)
    assert "Infinity" not in str(info)
