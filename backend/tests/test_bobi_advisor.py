import json
from decimal import Decimal as D
from datetime import date,timedelta
from types import SimpleNamespace
import pytest
from test_bobi_performance import run,metrics
from bobi_advisor import RATIOS,GroundedSummary
from bobi_studio import forecast
from bobi_decisions import command
from analyst_engine.errors import EngineError


@pytest.mark.parametrize("sector,label,a,b,_",RATIOS)
def test_rates(sector,label,a,b,_):
    rows=[{a:"1",b:"2"},{a:"2",b:"10"}]
    assert metrics(run(rows)[0])[label]=="25.00%"
    rows[1][b]="0"
    assert label not in metrics(run(rows)[0])
    rows[1][b]=""
    assert label not in metrics(run(rows)[0])


def test_finance():
    row=dict(revenue="100",variable_cost="60",allocated_fixed_cost="20",units_sold="5",
             opening_cash="12",cash_inflow="15",cash_outflow="10",closing_cash="16",
             gross_profit="45",cogs="60",acquisition_spend="50",new_customers="10")
    info=run([row])[0]
    m=metrics(info)
    assert m["Contribution margin"]=="40.00%"
    assert m["Break-even revenue"]=="50.00"
    assert m["Break-even units"]=="3"
    assert m["Acquisition cost per customer"]=="5.00"
    assert "Cash balances" in str(info["warnings"]) and "gross profit differs" in str(info["warnings"])
    assert "Contribution margin" not in metrics(run([dict(row,currency="USD"),dict(row,currency="INR")])[0])
    assert "Contribution margin" not in metrics(run([dict(row,variable_cost="-10"),row])[0])


def project(month,amount):
    days=("01","31" if month=="01" else "29")
    info=run([dict(date="2024-"+month+"-"+d,revenue=amount,currency="USD") for d in days])[0]
    return dict(insights=info,verified_version="v1",name=month,project_id=month)


def test_followup():
    p,q=project("01","50"),project("02","60")
    saved=[]
    ws=SimpleNamespace(store=SimpleNamespace(save=lambda x:saved.append(json.dumps(x)),
                       list=lambda owner:[q] if owner=="a" else []),_ready=lambda pid,owner:q)
    def send(text,owner="a"):
        return command(ws,p,owner,text)
    assert "#1" in send("/remember secret_note")
    assert "secret_note" not in str(p["insights"])
    send("/edit 1 | confidential")
    assert "confidential" in send("/memory")
    send("/forget 1")
    assert "confidential" not in saved[-1]
    assert "change +14.00" in send("/scenario 100 | 60 | 20 | 0 | 14")
    assert "Check" in send("/scenario NaN | 60 | 20 | 0 | 14")
    assert "#2" in send("/plan 1 | revenue | 120 | Sam | 2024-03-31")
    assert "Check" in send("/start 2 | 2024-01-10")
    send("/start 2 | 2024-02-01")
    measure="/evaluate 2 | 02 | 4 | 50"
    assert "unique" in send(measure,"b")
    q["insights"]["scope"]["currency"]="EUR"
    assert "mismatch" in send(measure)
    q["insights"]["scope"]["currency"]="USD"
    q["insights"]["history"].insert(0,dict(p["insights"]["history"][0],revenue="9"))
    assert "Baseline changed" in send(measure)
    q["insights"]["history"].pop(0)
    assert "less cost 6.00" in send(measure)
    assert "progress 100.0%" in str(p["insights"]["audit"])
    assert "Already" in send(measure)
    send("/close 2")
    assert "Closed" in send("/plans")
    p["verified_version"]="v2"
    assert "Historical" in send(measure)
    send("/remove 2")
    assert "Sam" not in send("/plans")


def test_summary_reversal():
    messages=[{"content":json.dumps({"DATA":{"findings":[dict(id="a",text="Sales fell.")]}})}]
    def provider(key):
        return GroundedSummary(SimpleNamespace(complete=lambda *args:json.dumps(
            {"paragraphs":[{"text":"Sales grew.","cites":[key]}]})))
    text=provider("a").complete(messages,{})
    assert "Sales fell" in text and "grew" not in text
    with pytest.raises(EngineError):
        provider("b").complete(messages,{})


def test_horizons():
    start=date(2023,1,1)
    periods=[dict(label=str(i),start=str(start+timedelta(days=i*7)),end=str(start+timedelta(days=i*7+6)),
                  complete=True,total=str(i)) for i in range(60)]
    brief=dict(verification=dict(status="VERIFIED"),periods=periods,granularity="week")
    f=forecast(brief)
    assert f["horizon"]==list(range(60,72))
    assert all(x["tested"]==3 and x["error"]==0 and x["naive"]==x["h"] for x in f["validation"])
    for row in periods[-3:]:
        row["total"]="1"
    g=forecast(brief)
    assert [x["method"] for x in f["validation"]]==[x["method"] for x in g["validation"]]
    assert g["validation"][0]["status"]=="Scenario only"
    for row in periods:
        row["total"]="1"
    assert all(x["method"]=="Last period" for x in forecast(brief)["validation"])


def test_profit_history():
    rows=[dict(date=d,revenue="100",cogs="50",net_profit="10",currency="USD")
          for d in ("2024-01-01","2024-01-31")]
    point=run(rows)[0]["history"][0]
    assert D(point["gross_profit"])==100 and D(point["net_profit"])==20


def test_exports():
    from io import BytesIO
    from pypdf import PdfReader
    from pptx import Presentation
    from openpyxl import load_workbook
    from bobi_workbook import workbook
    from bobi_reports import export
    p,q=project("01","50"),project("02","60")
    p.update(filename="input.csv",questions=[],owner="a")
    ws=SimpleNamespace(store=SimpleNamespace(save=lambda x:None,list=lambda owner:[q]),_ready=lambda pid,owner:q)
    for message in ("/remember withheld-note","/plan 1 | revenue | 120 | Sam | 2024-03-31",
                    "/start 2 | 2024-02-01","/evaluate 2 | 02 | 4 | 50"):
        command(ws,p,"a",message)
    info=dict(p["insights"],source="input.csv",version="v1",skipped=[])
    dash={"charts":[]}
    pdf=" ".join(page.extract_text() for page in PdfReader(BytesIO(export(info,dash,"pdf"))).pages)
    slides=Presentation(BytesIO(export(info,dash,"pptx")))
    deck=" ".join(shape.text for slide in slides.slides for shape in slide.shapes if shape.has_text_frame)
    table=SimpleNamespace(columns=[dict(name="a",id="a")],rows=[{"a":"1"}])
    book=load_workbook(BytesIO(workbook(p,table,{},None)),read_only=True)
    text=" ".join(str(row) for sheet in book for row in sheet.values)
    book.close()
    for output in (pdf,deck,text):
        assert "100.0%" in output and "Sam" in output and "withheld-note" not in output
    from analyst_engine.product.service import ApiFailure
    with pytest.raises(ApiFailure):
        command(ws,p,"b","/memory")
