"""Portable, value-only workbook for a verified project snapshot."""
from io import BytesIO
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from analyst_engine.product.service import ApiFailure


def workbook(project, table, briefing, forecast):
    book = Workbook(write_only=True)

    def add(title, headers, rows):
        sheet = book.create_sheet(title)
        sheet.freeze_panes = "A2"
        for index in range(len(headers)):
            sheet.column_dimensions[get_column_letter(index+1)].width = 26 if title=="Data" else 34

        def append(values, header=False):
            cells = []
            for value in values:
                if isinstance(value,str) and (len(value)>32767 or ILLEGAL_CHARACTERS_RE.search(value)):
                    raise ApiFailure(422,"A cell exceeds Excel's text limits. Use the original data instead.")
                cell = WriteOnlyCell(sheet,value=value)
                if isinstance(value,str):
                    cell.data_type = "s"
                if header:
                    cell.font = Font(bold=True,color="FFFFFF")
                    cell.fill = PatternFill("solid",fgColor="15413B")
                cells.append(cell)
            sheet.append(cells)
        append(headers,True)
        for row in rows:
            append(row)

    info = project["insights"]
    add("Overview", ["Project",project["name"]], [
        ["Objective",project.get("goal")],["Source",project["filename"]],
        ["Version",project["verified_version"]],["Summary",info["summary"]],
        ["Scope","Reviewed version. See warnings for legacy exclusions."],
        *[["Warning",w] for w in info["warnings"]]])
    if info.get("audit"):
        add("Business review",["Area","Finding"],((title,line) for title,lines in info["audit"] for line in lines))
        add("Action plan",["Day","Action"],((s["day"],s["text"]) for s in info["strategy"]))
    add("KPIs",["Measure","Display value","Change","Notes"],
        ([k["label"],k["value"],k.get("change"),k.get("note")] for k in info["kpis"]))
    add("Findings",["Type","Finding","Details","Evidence reference"],
        ([f["label"],f["title"],f["detail"],f["id"]] for f in info["findings"]))
    add("Review",["Question","Answer"],([q["title"],next((o["label"] for o in q["options"]
         if o["id"]==(q.get("answer") or {}).get("option_id")),"Skipped")] for q in project["questions"]))
    if briefing.get("verification",{}).get("status")=="VERIFIED":
        add("Briefing",["Checked finding","Options"],([f["text"]," ".join(o["text"] for o in f.get("options",[]))]
                                                    for f in briefing["findings"]))
        add("Periods",["Period","Total","Complete"],([p["label"],float(p["total"]),p["complete"]]
                                                   for p in briefing["periods"]))
    if forecast:
        add("Forecast",["Model","Through","Period ahead","Projection","Test MAE","Last value MAE","Training windows","Tests","Use","Lower","Upper"],
            ([v["method"],forecast["through"],v["h"],n,v["error"],v["naive"],v["windows"],v["tested"],v["status"],*(band or [None,None])]
             for v,n,band in zip(forecast["validation"],forecast["horizon"],forecast["bands"])))
    add("Data",[c["name"] for c in table.columns],([row.get(c["id"]) for c in table.columns] for row in table.rows))
    stream=BytesIO()
    book.save(stream)
    return stream.getvalue()
