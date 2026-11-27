"""Versioned outline, speaker notes, provenance, and native editable Office charts."""

from io import BytesIO
import textwrap
import unicodedata

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from .chart_art import PALE
from .pptx_charts import add_chart
from .render import PALETTE, TITLE, appendices, field_text
from .view import lint

GRAPHIC_STAMP = {
    "STALE": "STALE DRAFT", "BLOCKED": "BLOCKED DRAFT",
}
MAX_BODY_LINES = 17


def _lines(text, limit=95):
    text = lint(text)
    wrapper = textwrap.TextWrapper(width=limit, break_on_hyphens=False, replace_whitespace=True)
    for line in wrapper.wrap(text) or [""]:
        # A reserve for wide ideographs or emoji prevents a second Office wrap.
        out, length = [], 0
        for ch in line:
            size = 2 if unicodedata.east_asian_width(ch) in "FW" else 1
            if length + size > limit:
                yield "".join(out)
                out, length = [], 0
            out.append(ch)
            length += size
        yield "".join(out)


def alt(shape, description):
    prop = shape._element.xpath(".//p:cNvPr")[0]
    prop.set("descr", lint(description))


def _configure(shape, x, y, w, h):
    shape.left, shape.top, shape.width, shape.height = map(Inches, (x, y, w, h))
    frame = shape.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = Pt(0)
    frame.margin_top = frame.margin_bottom = Pt(0)
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    return frame


class Deck:
    def __init__(self, view, import_layout):
        self.view = view
        self.deck = Presentation()
        self.deck.slide_width, self.deck.slide_height = Inches(13.333), Inches(7.5)
        self.deck.core_properties.title = TITLE
        self.deck.core_properties.subject = "Stored investigation and verification"
        self.face = "Arial" if import_layout else "Aptos"
        self.background = "FFFFFF" if import_layout else "F5F8FC"
        self.stamp = lint(GRAPHIC_STAMP.get(view["status"], view["status"]))
        self.color = PALETTE[view["status"]][0]
        self.versions = ", ".join(view["provenance"]["data_versions"])
        self.query = view["comparison_query_id"]
        self.method = " · ".join(dict.fromkeys(
            f["value"] for section in view["sections"] if section["title"] in {
                "Driver decomposition", "Segment contributions", "Change and daily variation",
            }
            for card in section["cards"][:2] for f in card["fields"] if f["label"] == "Method"
        )) or "not available"
        self.findings = ", ".join(view["provenance"]["open_findings"]) or "none recorded"

    def line(self, frame, value, *, first=False, size=16, bold=False, ink="14243B"):
        p = frame.paragraphs[0] if first else frame.add_paragraph()
        p.level = 0
        p.space_after = Pt(3)
        p.line_spacing = Pt(size + 3)
        ppr = p._p.get_or_add_pPr()
        ppr.append(OxmlElement("a:buNone"))
        run = p.add_run()
        run.text = lint(value)
        run.font.name, run.font.size = self.face, Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(ink)
        complex_font = OxmlElement("a:cs")
        complex_font.set("typeface", "Nirmala UI")
        run._r.get_or_add_rPr().append(complex_font)

    def new(self, heading, body, *, compact=False):
        slide = self.deck.slides.add_slide(self.deck.slide_layouts[1])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(self.background)
        title = slide.shapes.title
        title_frame = _configure(title, .65, .3, 12.05, .64)
        self.line(title_frame, heading, first=True, size=25, bold=True, ink="1E4C79")
        alt(title, heading)
        content = slide.placeholders[1]
        frame = _configure(content, .65, 1.03, 12.02, .94 if compact else 5.55)
        self.line(frame, self.stamp, first=True, size=12, bold=True, ink=self.color)
        for line in body:
            self.line(frame, line, size=11.5 if compact else 15)
        alt(content, "Slide content and verification status")
        return slide

    def finish(self, slide, method, evidence):
        footer = slide.shapes.add_textbox(Inches(.65), Inches(6.82), Inches(12.02), Inches(.57))
        frame = footer.text_frame
        frame.margin_top = frame.margin_bottom = Pt(0)
        frame.word_wrap = True
        self.line(frame, "Comparison query " + self.query, first=True, size=8.5, ink="334c65")
        self.line(frame, "Data versions " + self.versions, size=8.5, ink="334c65")
        alt(footer, "Comparison query and data versions")
        notes = [
            "Status · " + self.stamp, "Comparison query · " + self.query,
            "Replay query · " + (self.view["provenance"]["replay_id"] or "not available"),
            "Data versions · " + self.versions, "Open findings · " + self.findings,
            "Method · " + (method or self.method),
            "Evidence · " + ("\n".join(evidence) if evidence else "not available"),
        ]
        slide.notes_slide.notes_text_frame.text = lint("\n".join(notes))

    def cards(self, section):
        if section["title"] == "Ranked hypotheses and unexplained share":
            note = "Possible explanation. Evidence and uncertainty are shown together."
        else:
            note = section.get("note")
        prefix = [note] if note else []
        body, continuation = [], False

        def flush():
            nonlocal body, continuation
            heading = section["title"] + (" · continued" if continuation else "")
            slide = self.new(heading, body)
            self.finish(slide, None, body)
            body, continuation = [], True

        body.extend(line for text in prefix for line in _lines(text))
        for card in section["cards"]:
            title = list(_lines(card["title"]))
            content = [line for field in card["fields"] for line in _lines(field_text(field))]
            size = len(title) + len(content)
            if body and (len(body) + min(size, MAX_BODY_LINES) > MAX_BODY_LINES):
                flush()
            body.extend(title)
            for line in content:
                if len(body) == MAX_BODY_LINES:
                    flush()
                    body.extend(title)
                body.append(line)
        if body:
            flush()

    def figure(self, spec):
        if spec["unavailable"]:
            body = list(_lines(spec["unavailable"]))
            self.finish(self.new(spec["title"], body), None, body)
            return
        caption = "Units " + spec["units"]
        if spec["type"] == "comparison":
            caption += " · " + " · ".join(e["label"] + " " + e["value"] for e in spec["extras"])
        body = list(_lines(caption, 135))[:2]
        if spec["method"] and spec["type"] in ("waterfall", "segments"):
            body += list(_lines(spec["method"], 135))[:1]
        slide = self.new(spec["title"], body, compact=True)
        add_chart(slide, spec, alt)
        if spec["type"] == "timeline":
            width = 11.15 / len(spec["categories"])
            for i, category in enumerate(spec["categories"]):
                if not category["periods"]:
                    continue
                period = category["periods"][0]
                band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.05 + i * width),
                                              Inches(6.35), Inches(width), Inches(.29))
                band.fill.solid()
                band.fill.fore_color.rgb = RGBColor.from_string(PALE[period][1:])
                band.line.color.rgb = RGBColor.from_string("334c65")
                frame = band.text_frame
                frame.margin_top = Pt(0)
                label = "A" if period == 0 else "B"
                self.line(frame, label, first=True, size=8)
                alt(band, "Period " + label + " · " + spec["periods"][period]["label"])
        evidence = [spec["alt"]]
        evidence.extend(e["label"] + " · " + e["value"] for e in spec["extras"])
        self.finish(slide, spec["method"], evidence)


def powerpoint(view, *, import_layout=False):
    deck = Deck(view, import_layout)
    overview = view["sections"][0]["cards"][0]["fields"]
    change = next(s for s in view["sections"] if s["title"] == "Change and daily variation")
    summary = [overview[0], overview[1]]
    summary.extend(f for f in change["cards"][0]["fields"] if f["label"] == "Absolute change")
    summary.extend(
        field for section in view["sections"] if section["title"] == "Ranked hypotheses and unexplained share"
        for field in section["cards"][0]["fields"] if field["label"] == "Unexplained share"
    )
    cover = [line for field in summary for line in _lines(field_text(field))]
    deck.finish(deck.new(TITLE, cover), None, cover)
    for section in [*view["sections"], *appendices(view)]:
        deck.cards(section)
        for chart in view.get("charts", ()):
            if chart["section"] == section["title"]:
                deck.figure(chart)
    output = BytesIO()
    deck.deck.save(output)
    return output.getvalue()
