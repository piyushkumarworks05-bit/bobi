"""Project summaries from saved results. Native investigation exports stay separate."""
from io import BytesIO
from textwrap import wrap

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.dml.color import RGBColor
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from analyst_engine.presentation import pdf_fonts


def recommendations(data):
    items = []
    if data.get("skipped"):
        items.append("Review skipped decisions before acting on the totals: " + ", ".join(data["skipped"]))
    for f in data["findings"][:3]:
        action = {"fact": "Check the contributing rows and compare with the previous period",
                  "correlation": "Check for differences in customer mix and time period before assuming a cause",
                  "hypothesis": "Test this explanation on an independent sample before changing strategy"}
        items.append(f'{f["title"]} — {action[f["label"]]}.')
    return items or ["Confirm the time period and target metric before comparing performance."]


def sections(data, dashboard):
    yield "Executive summary", [data.get("objective") or "Business overview", data["summary"]]
    yield "Performance", [f'{k["label"]}   {k["value"]}   {k.get("change") or ""}  {k.get("note") or ""}'
                          for k in data["kpis"]]
    yield "Review notes", data["warnings"] + ["Skipped: " + s for s in data["skipped"]]
    for f in data["findings"]:
        yield f["label"].capitalize(), [f["title"], f["detail"], f["impact"], "Evidence reference: " + f["id"]]
    yield "Suggested next steps", recommendations(data)
    for chart in dashboard["charts"]:
        for series in chart["series"]:
            pairs = list(zip(chart["x"], series.get("labels") or series["values"]))
            yield "Dashboard detail", [chart["title"], series["name"],
                                      *[f"{x}    {y}" for x,y in pairs[:12]],
                                      f"First 12 of {len(pairs)} categories shown." if len(pairs)>12 else ""]
    if data.get("strategy"):
        yield "90-day action plan", [f'Day {x["day"]}  {x["text"]}' for x in data["strategy"]]
    if data.get("projection"):
        f=data["projection"]
        yield "Forecast assumptions", [f'{f["method"]} using the confirmed briefing through {f["through"]}.',
             f'Mean absolute error across three held-out predictions: {f["mae"]}.',
             "Before using projections, check the briefing measure and exclusions. Forecasts are estimates."]
        yield "Forecast by period", [f'{f["unit"]} +{i}: {n}' for i,n in enumerate(f["horizon"],1)]
    yield "Source and definitions", [data["source"], "Data version " + str(data["version"]),
                                     *[f"{k.replace('_',' ')}: {v}" for k,v in data["definitions"].items() if v],
                                     "Open the finding in BOBI to inspect the supporting rows."]


def export(data, dashboard, kind):
    output = BytesIO()
    pdf = kind == "pdf"
    if pdf:
        pdf_fonts.fonts()
        doc = Canvas(output, pagesize=(595,842))
        doc.setTitle("BOBI business review")
    else:
        doc = Presentation()
        doc.slide_width, doc.slide_height = Inches(13.33), Inches(7.5)
    brand=data.get("brand") or "BOBI"
    color=data.get("accent","11695E")
    number = 0
    for title, entries in sections(data, dashboard):
        lines = []
        for entry in entries:
            if not entry:
                continue
            for part in str(entry).splitlines():
                lines.extend(pdf_fonts.wrap(part,12,495) if pdf else wrap(part,width=62))
            lines.append("")
        while lines and not lines[-1]:
            lines.pop()
        while lines:
            number += 1
            count = 32 if pdf else 12
            chunk, lines = lines[:count], lines[count:]
            stamp = f"{brand}   /   BUSINESS REVIEW       {number:02}"
            if pdf:
                doc.setFillColor(HexColor("#"+color))
                pdf_fonts.draw(doc, stamp, 48, 783, 11)
                doc.setFillColor(HexColor("#153034"))
                pdf_fonts.draw(doc, title, 48, 725, 25)
                for i, line in enumerate(chunk):
                    pdf_fonts.draw(doc, line, 48, 677-i*19, 12)
                doc.showPage()
            else:
                slide = doc.slides.add_slide(doc.slide_layouts[6])
                for top, size, value in [(0.45,14,stamp), (1.05,32,title), (2.1,18,"\n".join(chunk))]:
                    frame = slide.shapes.add_textbox(Inches(.8), Inches(top), Inches(11.7), Inches(5 if top>2 else .8)).text_frame
                    frame.text = value
                    for paragraph in frame.paragraphs:
                        paragraph.font.size = Pt(size)
                        paragraph.font.bold = size != 18
                        paragraph.font.color.rgb = RGBColor.from_string(color if size==14 else "153034")
    if pdf:
        doc.save()
    else:
        for item in dashboard["charts"]:
            if not item["x"] or not item["series"]:
                continue
            sheet=CategoryChartData()
            sheet.categories=[str(label) for label in item["x"]]
            for series in item["series"]:
                sheet.add_series(series["name"],series["values"])
            slide=doc.slides.add_slide(doc.slide_layouts[6])
            headline=slide.shapes.add_textbox(Inches(.7), Inches(.4), Inches(12), Inches(1)).text_frame
            headline.text=brand+"   /   "+item["title"]
            headline.paragraphs[0].font.size=Pt(23)
            headline.paragraphs[0].font.bold=True
            chart=slide.shapes.add_chart(XL_CHART_TYPE.LINE if item["type"]=="line" else XL_CHART_TYPE.COLUMN_CLUSTERED,
                        Inches(.8),Inches(1.6),Inches(11.6),Inches(5.1),sheet).chart
            chart.has_legend=len(item["series"])>1
            primary=chart.series[0].format
            primary.fill.solid()
            primary.fill.fore_color.rgb=RGBColor.from_string(color)
            primary.line.color.rgb=RGBColor.from_string(color)
        doc.save(output)
    return output.getvalue()
