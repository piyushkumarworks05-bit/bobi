from datetime import date
from types import SimpleNamespace
import pytest
from bobi_performance import review


def run(rows, questions=None):
    table=SimpleNamespace(columns=[dict(id=k,name=k) for k in rows[0]],rows=[
        {**r,"_row_id":str(i)} for i,r in enumerate(rows)])
    return review(table,{"project_id":"test","questions":questions or []},date(2026,1,1))


def metrics(info):
    return {k["label"]:k["value"] for k in info["kpis"]}


def test_bad_identity_partial_month():
    rows=[dict(customer_type="new",date=d,revenue=str(v)) for d,v in
          [("2024-01-01",100),("2024-01-31",100),("2024-02-01",500),("2024-02-29",100),("2024-03-02",1)]]
    info,dash,evidence=run(rows)
    assert "Active customers" not in metrics(info)
    assert "2024-03" not in info["summary"]
    assert "2024-01" in info["summary"]
    assert "2024-02" in info["summary"]
    assert all("2024-03" not in c["x"] for c in dash["charts"])
    assert all(f["id"] in evidence for f in info["findings"])


@pytest.mark.parametrize("seed",range(1,51))
def test_business_totals(seed):
    rows=[]
    for month in range(1,13):
        for day in (1,28):
            rows.append(dict(date=f"2024-{month:02}-{day:02}",order_id=f"{month}/{day}",
                             customer_id=str(day),region="West" if day==1 else "East",
                             revenue=str(seed*month),cogs=str(seed),row_revenue_target=str(seed*8)))
    rows[-1]["date"]="2024-12-31"
    info,dash,_=run(rows)
    k=metrics(info)
    assert k["Total revenue"]==f"{156*seed:,.2f}"
    assert k["Gross profit"]==f"{132*seed:,.2f}"
    assert k["Revenue vs target"]==f"{-36*seed:,.2f}"
    assert k["Active customers"]=="2"
    assert k["Repeat customers"]=="100.0%"
    assert k["Distinct orders"]=="24"
    assert "2024-01" in info["summary"] and "2024-12" in info["summary"]
    revenue=next(c for c in dash["charts"] if c["title"]=="Revenue by month")
    assert sum(revenue["series"][0]["values"])==156*seed


def test_conflicting_grain_and_currency():
    data=[dict(customer_id="A",order_id="z",revenue="50",currency=c) for c in ("USD","INR")]
    k=metrics(run(data)[0])
    assert "Total revenue" not in k and k["Repeat customers"]=="0.0%"
    data[0]["currency"]="INR"
    assert "Total revenue" not in metrics(run(data)[0])


def test_diagnostic_evidence():
    rows=[dict(date=d,region=s,revenue=str(n),order_id=str(i)) for i,(d,s,n) in enumerate([
        ("2024-01-01","A",100),("2024-01-31","B",50),
        ("2024-02-01","A",20),("2024-02-29","B",60)])]
    info,_,evidence=run(rows)
    f=next(f for f in info["findings"] if "segment decline" in f["title"])
    assert "-80.00"==f["impact"] and len(evidence[f["id"]]["rows"])==2
    assert "region = A" in info["priorities"][0]
    assert "8.00" in str(info["audit"])


def test_missing_month():
    info,_,_=run([dict(date=d,revenue="10") for d in ("2024-01-01","2024-03-31")])
    assert "Missing months" in str(info["warnings"])
    assert "movement" not in info["summary"]


def test_financial_statement():
    info=run([dict(revenue="200",net_profit="40",cash_received="220",cash_paid="175",
                   operating_expense="65",discount_amount="10")])[0]
    k=metrics(info)
    assert k["Reported net margin"]=="20.00%"
    assert k["Net cash movement"]=="45.00"
    assert k["Operating expenses"]=="65.00"
    assert k["Discounts"]=="10.00"
    assert "Gross profit" not in k


def test_confirmed_columns():
    qs=[dict(id="business_customer",answer={"option_id":"withhold"}),
        dict(id="business_revenue",answer={"option_id":"amount"})]
    rows=[dict(revenue="1000",amount="100",customer_id="U")]
    info=run(rows,qs)[0]
    assert "Active customers" not in metrics(info)
    assert metrics(info)["Total revenue"]=="100.00"


def test_recovery_and_concentration():
    rows=[dict(date=d,revenue=v,customer_id=c,region=r) for d,v,c,r in [
        ("2024-01-01","200","a","west"),("2024-02-12","70","b","west"),
        ("2024-03-31","220","b","east")]]
    audit=str(run(rows)[0]["audit"])
    assert "recovered to its previous level in 1" in audit
    assert "1 retained" in audit
    assert "Concentration" in audit


def test_no_amount_assumptions():
    info=run([dict(amount="25",customer_type="New")])[0]
    assert metrics(info)=={"Reviewed rows":"1"}


def test_legacy_scope():
    rows=[dict(revenue="5"),dict(revenue="10")]
    info=run(rows,[dict(id="q_status",answer={"option_id":"exclude"},row_ids=["0"])])[0]
    assert metrics(info)["Total revenue"]=="10.00"
    assert "Legacy project" in str(info["warnings"])


def test_hosted_limit_review():
    data=[dict(date=f"2024-{i%12+1:02d}-01",revenue=str(i%9+1),order_id=str(i),
               customer_id=str(i%500),region=str(i%10),cogs="1") for i in range(15000)]
    info,charts,_=run(data)
    assert metrics(info)["Distinct orders"]=="15000"
    assert metrics(info)["Active customers"]=="500"
    assert charts["charts"]


def test_order_across_categories():
    rows=[dict(order_id=order,date=d,product=product,revenue="10") for order,d,product in [
        ("A","2024-01-01","Food"),("A","2024-01-01","Hardware"),("B","2024-02-29","Food")]]
    info=run(rows)[0]
    assert metrics(info)["Distinct orders"]=="2"
    assert "Total revenue" not in metrics(info)
    assert "Rows by product" in str(info["findings"])


@pytest.mark.parametrize("scenario",range(20))
def test_planted_decline(scenario):
    # Two comparable months. One region falls, another offsets a portion.
    region=f"Region {scenario}"
    before=500+10*scenario
    drop=100+3*scenario
    data=[dict(region=r,revenue=str(v),date=d) for r,v,d in [
        (region,before,"2024-01-01"),("Other",100,"2024-01-30"),
        (region,before-drop,"2024-02-02"),("Other",130,"2024-02-29")]]
    info,_,_=run(data)
    f=next(f for f in info["findings"] if "segment decline" in f["title"])
    assert f["impact"]==f"-{drop}.00"
    assert region in f["detail"]
    assert "does not establish cause" in f["detail"]
    assert f"-{drop-30}.00" in info["summary"]
