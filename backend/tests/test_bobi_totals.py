from analyst_engine.hosted import AnalysisEngine,ProjectStore
from bobi_consulting import Consulting
from bobi_totals import total_provider


def test_live_totals(tmp_path):
    engine=AnalysisEngine(tmp_path)
    try:
        ws=Consulting(engine,ProjectStore(tmp_path))
        ws.header=True
        owner="test"
        pid=ws.create(owner,"Test","ecommerce","Revenue decline")["project_id"]
        import calendar
        rows=["order_id,date,customer_id,region,revenue,cogs,currency"]
        for m in range(1,13):
            for i,d in enumerate([1,10,20,calendar.monthrange(2025,m)[1]]):
                region="West" if i%2 else "East"
                value=50 if m==8 and i%2 else 100
                rows.append(f"O{m:02}{i},2025-{m:02}-{d:02},C{i+1},{region},{value},40,USD")
        ws.upload(pid,owner,"\n".join(rows).encode(),"orders.csv")
        for q in ws.questions(pid,owner)["questions"]:
            options={o["label"]:o["id"] for o in q["options"]}
            value="USD" if q["id"]=="q_currency" else options["revenue" if q["id"]=="business_revenue" else "customer_id"]
            ws.answer(pid,owner,q["id"],value,False)
        ws.confirm(pid,owner)
        def offline():
            raise AssertionError("Unexpected provider call")
        def run(message):
            plan=ws.chat(pid,owner,message,offline)
            assert "plan_id" in plan,plan
            return ws.decide_plan(pid,owner,plan["plan_id"],True,offline)
        answer=run("What is total revenue by region?")
        assert "2,400" in str(answer) and "2,300" in str(answer),answer
        assert answer["evidence_url"]
        result=run("What is total revenue by region in August 2025?")
        assert "too few rows" in result["text"],result
        assert "4,700" in str(run("What is the total revenue?"))
        assert total_provider(ws._ready(pid,owner),"Calculate total revenue by region in August 2025 excluding West") is None
    finally:
        engine.close()
