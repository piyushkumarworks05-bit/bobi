"""Recompute a project view on demand, preserving the reviewed source."""
from datetime import date
from decimal import Decimal
from collections import defaultdict

from analyst_engine.product.columns import as_date, as_number
from analyst_engine.product.service import ApiFailure


def view(service, project, config):
    table = service.engine.read_table(project["dataset_id"],project["verified_version"])
    names = {c["id"]:c["name"] for c in table.columns}
    group = config.get("group")
    measure = config.get("measure")
    when = config.get("date")
    operation = config.get("operation","count")
    if (operation not in ("count","sum","average") or group not in names
            or (operation!="count" and measure not in names) or (when and when not in names)):
        raise ApiFailure(422,"Choose valid columns and an aggregation.")
    start = config.get("start")
    end = config.get("end")
    try:
        start = date.fromisoformat(start) if start else None
        end = date.fromisoformat(end) if end else None
    except (TypeError,ValueError) as exc:
        raise ApiFailure(422,"Choose valid dates.") from exc
    if (start or end) and not when:
        raise ApiFailure(422,"Choose the date column for the range.")
    if start and end and start>end:
        raise ApiFailure(422,"End date must follow start date.")
    groups = defaultdict(list)
    omitted = matched = 0
    for row in table.rows:
        if start or end:
            d = as_date(row[when])
            if d is None:
                omitted += 1
                continue
            if (start and d<start) or (end and d>end):
                continue
        value = Decimal(1) if operation=="count" else as_number(row[measure])
        if value is None:
            omitted += 1
            continue
        matched += 1
        groups[row[group]].append((value,row))
    def amount(records):
        total=sum(x for x,_ in records)
        return total/len(records) if operation=="average" else total
    ranked=sorted(groups,key=lambda k:amount(groups[k]),reverse=True)
    top=ranked[:20]
    if not top:
        raise ApiFailure(422,"No readable rows match this selection.")
    drill=config.get("drill",0)
    if type(drill) is not int or not 0<=drill<len(top):
        raise ApiFailure(422,"Choose an available group.")
    records=groups[top[drill]]
    title=("Rows" if operation=="count" else operation.title()+" of "+names[measure])+" by "+names[group]
    values=[amount(groups[key]) for key in top]
    if any(abs(v)>Decimal("1e100") for v in values):
        raise ApiFailure(422,"These amounts exceed the chart range.")
    preview=[]
    size=0
    for _,row in records[:50]:
        cells=["" if row[c] is None else str(row[c]) for c in names]
        size+=sum(len(cell) for cell in cells)
        if size>250000:
            break
        preview.append(cells)
    return {"chart":{"id":"custom","type":"bar","title":title,
                     "x":["(missing)" if k is None else str(k) for k in top],
                     "series":[{"name":title,"values":[float(v) for v in values],
                                "labels":[format(v,".2f" if operation!="count" else ".0f") for v in values]}]},
            "matched":matched,"omitted":omitted,"groups":len(groups),"count":len(records),
            "columns":list(names.values()),"rows":preview}
