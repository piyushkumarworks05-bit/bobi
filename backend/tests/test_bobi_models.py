from types import SimpleNamespace
from openpyxl import Workbook
from bobi_models import analyze, relationships
from bobi_sql import query


def test_models_and_hosted_size():
    rows=[dict(day=f"2025-{i%12+1:02}-01",amount=str(i%12+10),driver=str(i%12),buyer=str(i%4)) for i in range(15000)]
    table=SimpleNamespace(columns=[dict(id=k,name=k) for k in rows[0]],rows=rows)
    assert int(query(table,"SELECT COUNT(*) FROM data")["rows"][0][0])==15000
    config=dict(target="amount",date="day",drivers=["driver"])
    assert len(analyze(table,dict(config,model="forecast"))["lines"])==14
    assert "lifetime" in analyze(table,dict(config,model="retention",customer="buyer"))["lines"][-1]
    assert "15.5000" in analyze(table,dict(config,model="benchmark",reference=10,source="test"))["lines"][1]


def test_sheets(tmp_path):
    book=Workbook()
    a,b=book.active,book.create_sheet("clients")
    for sheet in (a,b):
        for value in ["id",1,2]:
            sheet.append([value])
    a.append([2])
    path=tmp_path/"book.xlsx"
    book.save(path)
    assert "100.0%" in relationships(path)["lines"][0]


def test_background_opt_in(monkeypatch):
    import bobi_scheduler
    from analyst_engine.product.service import ApiFailure
    def unavailable(*args):
        raise ApiFailure(422,"Unavailable")
    monkeypatch.setattr(bobi_scheduler,"fetch",unavailable)
    monitor=dict(due=1,source={},notice="",snapshot=None)
    project=dict(monitor=monitor,stage="ready")
    ws=SimpleNamespace(store=SimpleNamespace(list=lambda owner:[project],save=lambda p:None))
    assert bobi_scheduler.process(ws,"owner",2)==(False,[])
    monitor["background"]=True
    assert bobi_scheduler.process(ws,"owner",2)==(True,[project])
    assert monitor["due"]==86402
    assert bobi_scheduler.process(ws,"owner",3)==(False,[project])


def test_mail(monkeypatch):
    import bobi_scheduler as jobs
    from unittest.mock import MagicMock
    smtp=MagicMock()
    monkeypatch.setattr(jobs.smtplib,"SMTP",smtp)
    for k,v in dict(BOBI_SENDER="test@example.org",BOBI_SMTP_LOGIN="test",BOBI_SMTP_PASSWORD="sample").items():
        monkeypatch.setenv(k,v)
    jobs.mail("review@example.org")
    client=smtp.return_value.__enter__.return_value
    client.starttls.assert_called_once()
    assert client.send_message.call_args.args[0]["To"]=="review@example.org"


def test_sector(monkeypatch):
    import httpx
    def get(url,timeout):
        return httpx.Response(200,request=httpx.Request("GET",url),json=[{},[dict(
            countryiso3code="IND",date="2023",country={"value":"India"},value=10,
            indicator={"id":"NV.IND.MANF.KD.ZG","value":"Manufacturing"})]])
    monkeypatch.setattr(httpx,"get",get)
    table=SimpleNamespace(columns=[{"id":"growth"}],rows=[{"growth":"8"}])
    result=analyze(table,dict(target="growth",model="worldbank",country="IND",year="2023",sector="NV.IND.MANF.KD.ZG"))
    assert "-2.00 percentage points" in result["lines"][1]
