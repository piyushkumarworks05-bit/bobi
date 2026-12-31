"""200 deterministic business questions with a separately computed answer key."""
import calendar
from datetime import date
from itertools import combinations

from test_converse import client, ask as engine_ask, setup, alltext
from bobi_performance import business_question
import test_converse
import pytest


def ask(client, project, message):
    return engine_ask(client,project,business_question(message))


def test_may():
    assert business_question("May I compare June and July?")=="May I compare June and July?"
    assert business_question("Compare May and July")=="Compare from May and July"


@pytest.fixture(autouse=True)
def monthly_fixture(monkeypatch):
    # Sparse transactions on the opening and closing date of every month.
    # Keep all four region/product combinations on each trading day.
    make=test_converse.make_rows
    def sample(start,end):
        data,truth=make(start,end)
        lines=data.splitlines()
        indices=[i for i,(d,*_) in enumerate(truth) if d.day in (1,calendar.monthrange(d.year,d.month)[1])]
        return b"\n".join([lines[0]]+[lines[i+1] for i in indices])+b"\n",[truth[i] for i in indices]
    monkeypatch.setattr(test_converse,"make_rows",sample)


def test_business_question_bank(client):
    project,truth=setup(client,start=date(2025,1,1),end=date(2025,12,31))
    months=range(1,13)
    def amount(month):
        return sum(a for d,r,p,a in truth if d.month==month)
    count=0
    for a,b in combinations(months,2):
        for i,field in enumerate(("region","product")):
            q=f"Compare {calendar.month_name[a]} and {calendar.month_name[b]} by {field}"
            reply=ask(client,project,q)
            assert reply["status"]=="answered", (q,reply["message"])
            assert reply["verification"]["status"]=="VERIFIED"
            text=alltext(reply)
            assert all(f"\u20b9{amount(m):,.2f} in {calendar.month_abbr[m]} 2025" in text for m in (a,b)),(q,text)
            assert any(f["id"]==f"movers-{i}" for f in reply["findings"])
            count+=1
    assert count==132

def test_business_rankings(client):
    project,truth=setup(client,start=date(2025,1,1),end=date(2025,12,31))
    count=0
    for month in range(1,13):
        for field,idx in (("region",1),("product",2)):
            sums={}
            for row in truth:
                if row[0].month==month:
                    sums[row[idx]]=sums.get(row[idx],0)+row[-1]
            for direction,fn in (("highest",max),("lowest",min)):
                q=f"Which {field} was {direction} in {calendar.month_name[month]}?"
                reply=ask(client,project,q)
                assert reply["status"]=="answered" and reply["verification"]["status"]=="VERIFIED",q
                answer=reply["findings"][0]["text"]
                best=fn(sums,key=sums.get)
                assert f" for {best} (\u20b9{sums[best]:,.2f}," in answer,(q,answer)
                count+=1
    assert count==48


def test_unavailable_periods(client):
    project,_=setup(client,start=date(2025,1,1),end=date(2025,12,31))
    count=0
    for i in range(20):
        q=f"Why did revenue change in {calendar.month_name[1+i%12]} {2022+i//12}?"
        result=ask(client,project,q)
        assert result["status"]=="cannot" and not result["findings"],q
        count+=1
    assert count==20
