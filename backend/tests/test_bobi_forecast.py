from datetime import date,timedelta
from bobi_studio import forecast


def test_forecast():
    start = date(2025,1,1)
    periods = [{"start":str(start + timedelta(days=i*7)),
                "end":str(start+timedelta(days=i*7+6)), "complete":True,
                "label":str(i), "total":str(i*10)} for i in range(12)]
    brief = {"verification":{"status":"VERIFIED"},"periods":periods}
    assert forecast(brief)["baseline"] == [120,130,140]
    assert forecast(brief)["mae"] == 0
    assert len(forecast(brief)["horizon"])==12
    assert forecast(brief)["bands"]==[None]*12
    brief["verification"]["status"]="BLOCKED"
    assert forecast(brief) is None
    brief["verification"]["status"]="VERIFIED"
    periods[3]["complete"]=False
    assert forecast(brief) is None
    periods[3]["complete"]=True
    periods[3]["start"]="2025-01-26"
    assert forecast(brief) is None
