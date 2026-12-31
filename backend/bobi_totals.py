"""Resolve explicit revenue totals to the reviewed column before plan approval."""
import calendar
import json
import re
from datetime import date

from analyst_engine.errors import EngineError

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
TOTAL = re.compile(
    r"(?:(?:what is|show(?: me)?|calculate) (?:the )?)?(?:total revenue|sum of revenue)"
    r"(?: by ([a-z][a-z_0-9]*))?(?: (?:in|for) ([a-z]+) ([12][0-9]{3}))?[?.]?"
)


class ReviewedTotal:
    name = "reviewed"
    model = "confirmed-revenue"

    def __init__(self, mapping, group, month, year):
        self.mapping = mapping
        self.group = group
        self.month = month
        self.year = year

    def plan(self, ctx):
        fields = ctx["tables"]["data"]["schema"]
        revenue = self.mapping["revenue"]
        ids = {c["id"] for c in fields}
        metrics = []
        for k, rec in ctx["confirmed_metrics"].items():
            spec = rec["spec"]
            if (spec.get("table") == "data" and spec.get("column") == revenue
                    and spec.get("aggregate") == "sum" and not spec.get("filters")
                    and not spec.get("conversion")):
                metrics.append(k)
        if revenue not in ids or len(metrics) != 1:
            raise EngineError("No unique confirmed revenue total.")
        result = dict(status="ready",metric_id=metrics[0],tables=["data"])
        reading = "Total revenue on reviewed rows"
        if self.group:
            matches = [c["id"] for c in fields if c["name"].lower() == self.group]
            if len(matches) != 1:
                raise EngineError("Missing or ambiguous grouping.")
            result["group_by"] = ["data."+matches[0]]
            reading += " by "+self.group
        if self.month:
            column = self.mapping["date"]
            if column not in ids or self.mapping["period_data"]:
                raise EngineError("No confirmed transaction date.")
            start = date(self.year,self.month,1)
            end = start.replace(day=calendar.monthrange(self.year,self.month)[1])
            result["filters"] = [
                dict(column="data."+column,kind="date",op=op,value=str(day))
                for op,day in (("ge",start),("le",end))]
            reading += f" from {start} through {end}"
        result["interpretation"] = reading+"."
        return result

    def complete(self, messages, schema):
        request = json.loads(messages[-1]["content"])
        phase, data = request["phase"],request["DATA"]
        if phase == "interpret":
            return json.dumps(self.plan(data["context"]))
        if phase == "generate":
            return json.dumps({"language":"sql","code":data["canonical_sql"]})
        if phase == "explain":
            refs = ["result.0.value"]
            text = "Total {{result.0.value}}."
            if self.group:
                refs.insert(0,"result.0.g0")
                text = "{{result.0.g0}}: {{result.0.value}}."
            return json.dumps({"claims":[{"label":"FACT","text":text,"references":refs}]})
        raise EngineError("Unsupported analysis phase.")


def total_provider(project, message):
    match = TOTAL.fullmatch(" ".join(message.lower().split()))
    if not match:
        return None
    group,month,year = match.groups()
    if month and month not in MONTHS:
        return None
    mapping = project["insights"].get("mapping",{})
    if not mapping.get("revenue") or (month and not mapping.get("date")):
        raise EngineError("Confirm revenue and period definitions first.")
    if not project.get("uniform_scope") and any(q["id"]=="q_status" and
            (q.get("answer") or {}).get("option_id")=="exclude" for q in project["questions"]):
        raise EngineError("Reimport legacy exclusions first.")
    return ReviewedTotal(mapping,group,MONTHS.get(month),int(year) if year else None)
