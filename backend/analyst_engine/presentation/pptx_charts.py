"""Editable Office charts with a lossless companion worksheet and chart extension."""

from io import BytesIO
import itertools

from lxml import etree
from openpyxl import load_workbook
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_MARK, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_PATTERN_TYPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from .chart_art import BLUE, ORANGE, chart_json, domain, numeric, table_rows, waterfall_intervals, with_sign
from .charts import compact
from .view import lint

EXACT_NS = "urn:review-first-analyst-engine:chart-spec:1"


class ExactChartData(CategoryChartData):
    def __init__(self, chart):
        super().__init__()
        self.spec = chart

    @property
    def xlsx_blob(self):
        wb = load_workbook(BytesIO(super().xlsx_blob))
        sheet = wb.create_sheet("Exact values")
        headers = ("Category", "Series", "Display", "Exact", "Reference", "Markers")
        sheet.append(headers)
        for row_index, row in enumerate(table_rows(self.spec), 2):
            for col, key in enumerate(("label", "series", "display", "exact", "ref", "markers"), 1):
                cell = sheet.cell(row_index, col, row[key])
                # User-controlled labels and exact negative/rational amounts must stay literal.
                cell.data_type = "s"
        sheet.freeze_panes = "C2"
        for col, width in zip("ABCDEF", (48, 44, 20, 32, 16, 70)):
            sheet.column_dimensions[col].width = width
        output = BytesIO()
        wb.save(output)
        return output.getvalue()


def _waterfall(chart):
    intervals = waterfall_intervals(chart)
    values = [numeric(f) for f in chart["series"][0]["values"]]
    positive_base, negative_base, gains, losses, positive_losses, negative_gains = ([] for _ in range(6))
    for (a, b), delta in zip(intervals, values):
        low, high = sorted((a, b))
        left, right = min(high, 0), max(low, 0)
        positive_base.append(right)
        negative_base.append(left)
        positive = max(high, 0) - right
        negative = min(low, 0) - left
        gains.append(positive if delta >= 0 else 0)
        losses.append(negative if delta < 0 else 0)
        positive_losses.append(positive if delta < 0 else 0)
        negative_gains.append(negative if delta >= 0 else 0)
    return [
        ("Positive position", positive_base), ("Negative position", negative_base),
        ("Increase", gains), ("Decrease", losses), ("Decrease above zero", positive_losses),
        ("Increase below zero", negative_gains),
    ], [level for pair in intervals for level in pair]


def chart_numbers(chart):
    """Office floats are visual proxies. Lossless decimal/rational values are separate."""
    if chart["type"] == "waterfall":
        return _waterfall(chart)
    columns = [(s["label"], [numeric(f) for f in s["values"]]) for s in chart["series"]]
    return columns, list(itertools.chain.from_iterable(values for _, values in columns))


def _short_categories(chart):
    values = [numeric(f) for s in chart["series"] for f in s["values"] if f]
    _, span = domain(values)
    signed = chart["type"] in {"segments", "waterfall"}
    result = []
    for i, cat in enumerate(chart["categories"]):
        label = compact(cat["short"], 24)
        if chart["type"] == "timeline":
            flags = "".join(code for term, code in (
                ("Partial", "P"), ("Zero-filled", "Z"), ("Missing", "M"), ("event", "E"))
                if any(term in m for m in cat["markers"]))
            result.append(lint(label + (" " + flags if flags else "")))
            continue
        amounts = []
        for series in chart["series"]:
            f = series["values"][i]
            if f:
                exact = numeric(f)
                prefix = "│" if exact and abs(exact) * 180 < span else ""
                amounts.append(prefix + with_sign(f, signed))
        result.append(lint(label + (" · " + " / ".join(amounts) if amounts else "")))
    return result


def add_chart(slide, spec, alt):
    line = spec["type"] == "timeline"
    waterfall = spec["type"] == "waterfall"
    chart_type = XL_CHART_TYPE.LINE_MARKERS if line else (
        XL_CHART_TYPE.BAR_STACKED if waterfall else XL_CHART_TYPE.BAR_CLUSTERED
    )
    data = ExactChartData(spec)
    data.categories = _short_categories(spec)
    columns, extent = chart_numbers(spec)
    for name, values in columns:
        data.add_series(lint(name), [float(v) if v is not None else None for v in values])
    frame = slide.shapes.add_chart(chart_type, Inches(.65), Inches(2.02), Inches(12.03),
                                   Inches(4.62 if not line else 4.22), data)
    alt(frame, spec["alt"])
    chart = frame.chart
    chart.has_title = False
    chart.font.name = "Arial"
    chart.font.size = Pt(11)
    chart.has_legend = spec["type"] == "hypotheses"
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
    chart.category_axis.tick_labels.font.size = Pt(10)
    chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    chart.category_axis.major_tick_mark = XL_TICK_MARK.NONE
    chart.value_axis.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    chart.value_axis.major_tick_mark = XL_TICK_MARK.NONE
    chart.value_axis.has_major_gridlines = False
    chart.value_axis.reverse_order = False
    lo, span = domain(extent)
    chart.value_axis.minimum_scale = float(lo)
    chart.value_axis.maximum_scale = float(lo + span)
    if line:
        chart.series[0].format.line.color.rgb = RGBColor.from_string(BLUE[1:])
        chart.series[0].smooth = False
        _point_labels(chart.series[0], spec)
        blanks = chart._chartSpace.find(".//" + qn("c:dispBlanksAs"))
        if blanks is not None:
            blanks.set("val", "gap")
    else:
        chart.category_axis.reverse_order = True
        for plotted in chart.series:
            plotted.invert_if_negative = False
        chart.plots[0].gap_width = 63
        if waterfall:
            chart.plots[0].overlap = 100
            for series in list(chart.series)[:2]:
                series.format.fill.background()
                series.format.line.fill.background()
        for i, series in enumerate(list(chart.series)[2:] if waterfall else chart.series):
            patterned = (i in (1, 2)) if waterfall else i == 1
            color = ORANGE if ((i in (1, 2)) if waterfall else i == 1) else BLUE
            _paint(series, color, patterned)
            if spec["type"] == "segments":
                for j, fact in enumerate(spec["series"][0]["values"]):
                    if numeric(fact) is not None and numeric(fact) < 0:
                        _paint(series.points[j], ORANGE, True)
                        point = series._element.get_or_add_dPt_for_point(j)
                        point.find(qn("c:idx")).addnext(
                            etree.Element(qn("c:invertIfNegative"), val="0")
                        )
    ext_lst = etree.SubElement(chart._chartSpace, qn("c:extLst"))
    ext = etree.SubElement(ext_lst, qn("c:ext"), uri=EXACT_NS)
    etree.SubElement(ext, f"{{{EXACT_NS}}}spec").text = chart_json(spec)
    return frame


def _paint(item, color, patterned):
    fill = item.format.fill
    if patterned:
        fill.patterned()
        fill.pattern = MSO_PATTERN_TYPE.LIGHT_DOWNWARD_DIAGONAL
        fill.fore_color.rgb = RGBColor.from_string(color[1:])
        fill.back_color.rgb = RGBColor(255, 255, 255)
    else:
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(color[1:])
    item.format.line.color.rgb = RGBColor.from_string(color[1:])


def _point_labels(series, spec):
    """Use the shared display strings, including signs and digit grouping."""
    ser = series._element
    tag = qn("c:dLbls")
    labels = etree.Element(tag)
    marker = ser.find(qn("c:cat"))
    ser.insert(list(ser).index(marker), labels)
    for i, fact in enumerate(spec["series"][0]["values"]):
        if fact is None:
            continue
        label = etree.SubElement(labels, qn("c:dLbl"))
        etree.SubElement(label, qn("c:idx"), val=str(i))
        tx = etree.SubElement(label, qn("c:tx"))
        rich = etree.SubElement(tx, qn("c:rich"))
        etree.SubElement(rich, qn("a:bodyPr"))
        etree.SubElement(rich, qn("a:lstStyle"))
        para = etree.SubElement(rich, qn("a:p"))
        run = etree.SubElement(para, qn("a:r"))
        etree.SubElement(run, qn("a:rPr"), sz="950")
        etree.SubElement(run, qn("a:t")).text = lint(fact["display"])
        etree.SubElement(label, qn("c:dLblPos"), val="t")
        etree.SubElement(label, qn("c:showLegendKey"), val="0")
        etree.SubElement(label, qn("c:showVal"), val="0")
        etree.SubElement(label, qn("c:showCatName"), val="0")
        etree.SubElement(label, qn("c:showSerName"), val="0")
        etree.SubElement(label, qn("c:showPercent"), val="0")
        etree.SubElement(label, qn("c:showBubbleSize"), val="0")
