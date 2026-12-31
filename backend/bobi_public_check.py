"""Local validation on D. Chen, Online Retail, UCI (2015), CC BY 4.0, DOI 10.24432/C5BW33.
Use the original public zip. No transaction-level records are saved or sent to services.
Aggregate positive-priced sales to invoices, omit cancellations and missing customer IDs.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile
import openpyxl
import pandas as pd
from bobi_performance import review


def check(path):
    with ZipFile(path) as source:
        book=openpyxl.load_workbook(BytesIO(source.read("Online Retail.xlsx")),read_only=True,data_only=True)
    rows=book.active.iter_rows(values_only=True)
    assert tuple(next(rows))[:8]==("InvoiceNo","StockCode","Description","Quantity","InvoiceDate","UnitPrice","CustomerID","Country")
    sales=defaultdict(Decimal)
    reference=[]
    for row in rows:
        order,_,_,qty,stamp,price,customer,country=row[:8]
        if not customer or not qty or not price or qty<=0 or price<=0 or str(order).startswith("C"):
            continue
        when=stamp.date()
        if when>=date(2011,7,1):
            continue
        sales[str(order),str(customer),when,country]+=Decimal(str(price))*qty
        reference.append((str(order),str(customer),when.isoformat()[:7],round(price*10000)*qty))
    book.close()
    assert 0<len(sales)<=15000
    data=[dict(order_id=o,customer_id=c,order_date=d.isoformat(),country=k,revenue=str(v),_row_id=str(i))
          for i,((o,c,d,k),v) in enumerate(sales.items())]
    table=SimpleNamespace(columns=[dict(id=k,name=k) for k in data[0] if k!="_row_id"],rows=data)
    info,dash,_=review(table,dict(project_id="uci",questions=[]))
    kpis={v["label"]:v["value"] for v in info["kpis"]}
    ref=pd.DataFrame(reference,columns=["id","customer","month","amount"])
    print("Lines",len(ref),"invoices",len(data),"coverage",min(r["order_date"] for r in data),max(r["order_date"] for r in data),flush=True)
    assert int(kpis["Distinct orders"])==ref.id.nunique()
    assert int(kpis["Active customers"])==ref.customer.nunique()
    expected=ref.amount.sum()/10000
    assert kpis["Total revenue"]==f"{expected:,.2f}",(expected,kpis)
    series=next(s for s in dash["charts"] if s["title"]=="Revenue by month")
    by_month=ref.groupby("month").amount.sum()/10000
    assert len(series["x"])>=5
    for month,value in zip(series["x"],series["series"][0]["values"]):
        assert abs(value-by_month.loc[month])<.005,(month,value,by_month.loc[month])
    print("PASS. Eligible gross sales",kpis["Total revenue"],"distinct buyers",kpis["Active customers"],"monthly comparisons",len(series["x"]))


if __name__=="__main__":
    check(Path(sys.argv[1]))
