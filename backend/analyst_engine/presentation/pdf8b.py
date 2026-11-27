"""Offline PDF charts and report pages using embedded local fonts."""

from io import BytesIO
import re

from pypdf import PdfWriter
from pypdf.generic import NameObject, DecodedStreamObject
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from .chart_art import WIDTH, INK, geometry, table_rows
from .pdf_fonts import draw, fonts, width, wrap
from .render import PALETTE, TITLE, appendices, field_text
from .view import lint


class Report:
    def __init__(self, view, buffer):
        fonts()
        self.view = view
        self.c = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1, initialFontName="EngineMath")
        self.c.setTitle(TITLE)
        self.c.setAuthor("Data Analysis Engine")
        self.w, self.h = A4
        self.left = 42
        self.content = self.w - 2 * self.left
        self.y = 0
        self.new_page(first=True)

    def new_page(self, first=False):
        if not first:
            self.c.showPage()
        fg, bg = PALETTE[self.view["status"]]
        top = self.h - 37
        self.c.setFillColor(colors.HexColor("#" + bg))
        self.c.rect(self.left, top - 6, self.content, 16, fill=1, stroke=0)
        status = self.view["status"]
        banner = status + " DRAFT" if status in {"STALE", "BLOCKED"} else status
        self.text(banner, self.left + 7, top, 10, "#" + fg)
        self.y = top - 24
        versions = ", ".join(self.view["provenance"]["data_versions"])
        self.paragraph("Comparison query " + self.view["comparison_query_id"], 8)
        self.paragraph("Data versions " + versions, 8, after=8)

    def text(self, text, x, y, size, color=INK):
        self.c.setFillColor(colors.HexColor(color))
        draw(self.c, lint(text), x, y, size)

    def room(self, height):
        if self.y - height < 36:
            self.new_page()

    def paragraph(self, text, size=10, *, after=3, color=INK, indent=0):
        for line in wrap(lint(text), size, self.content - indent):
            self.room(size + 3)
            self.text(line, self.left + indent, self.y, size, color)
            self.y -= size + 3
        self.y -= after

    def art(self, art):
        ratio = self.content / WIDTH
        anchor = self.y
        for kind, args in art.elements:
            if kind == "rect":
                x, y, w, h, fill, stroke, hatch = args
                x, y, w, h = self.left + x * ratio, anchor - (y + h) * ratio, w * ratio, h * ratio
                self.c.setFillColor(colors.HexColor(fill))
                self.c.setStrokeColor(colors.HexColor(stroke or fill))
                self.c.setLineWidth(0.6)
                self.c.rect(x, y, w, h, fill=1, stroke=bool(stroke))
                if hatch:
                    self.c.saveState()
                    mask = self.c.beginPath()
                    mask.rect(x, y, w, h)
                    self.c.clipPath(mask, stroke=0, fill=0)
                    self.c.setStrokeColor(colors.HexColor("#65482c"))
                    for i in range(-int(h), int(w) + 1, 4):
                        self.c.line(x + i, y, x + i + h, y + h)
                    self.c.restoreState()
            elif kind == "line":
                x1, y1, x2, y2, color, dashed = args
                self.c.setStrokeColor(colors.HexColor(color))
                self.c.setDash([2, 1] if dashed else [])
                self.c.setLineWidth(0.7)
                self.c.line(self.left + x1 * ratio, anchor - y1 * ratio,
                            self.left + x2 * ratio, anchor - y2 * ratio)
                self.c.setDash([])
            else:
                x, y, value, size, right, color = args
                size *= ratio
                x = self.left + x * ratio - (width(value, size) if right else 0)
                self.text(value, max(self.left, x), anchor - y * ratio, size, color)
        self.y -= art.height * ratio + 5

    def chart(self, chart):
        if chart["unavailable"]:
            self.paragraph(chart["title"] + " · " + chart["unavailable"])
            return
        art = geometry(chart)
        head = [chart["caption"], chart["method"]] if chart["method"] else [chart["caption"]]
        self.room(art.height * self.content / WIDTH + 55 + sum(
            len(wrap(text, 10, self.content)) * 13 for text in head
        ))
        self.paragraph(chart["status"] + (" DRAFT" if chart["status"] in {"STALE", "BLOCKED"} else ""), 10)
        for text in head:
            self.paragraph(text, 10)
        self.art(art)
        self.paragraph("Data", 11, after=3)
        for row in table_rows(chart):
            identity = row["label"] + " · " + row["series"]
            if row["markers"]:
                identity += " · " + row["markers"]
            data = (
                f'Chart data {row["ref"]} · Display {row["display"]} · Exact {row["exact"]}'
                if row["ref"] else "Chart data · not available"
            )
            self.room((len(wrap(identity, 8.5, self.content)) + len(wrap(data, 8.5, self.content))) * 12)
            self.paragraph(identity, 8.5, after=0)
            self.paragraph(data, 8.5, after=4)
        for item in chart["extras"]:
            self.paragraph(item["label"] + " · " + item["value"], 9)

    def section(self, section):
        self.room(49)
        self.paragraph(section["title"], 14, after=5, color="#214e72")
        if section.get("note"):
            self.paragraph(section["note"], 9)
        for chart in self.view.get("charts", ()):
            if chart["section"] == section["title"]:
                self.chart(chart)
        for card in section["cards"]:
            self.room(32)
            self.paragraph(card["title"], 11, after=1, color="#214e72")
            for field in card["fields"]:
                self.paragraph(field_text(field), 9.25, after=0)
            self.y -= 7


def _unicode_pdf(contents):
    """Encode supplementary ToUnicode entries as UTF-16BE surrogate pairs."""
    writer = PdfWriter(clone_from=BytesIO(contents))
    seen = set()
    for page in writer.pages:
        for ref in page["/Resources"]["/Font"].get_object().values():
            font = ref.get_object()
            if not font.indirect_reference or font.indirect_reference.idnum in seen or "/ToUnicode" not in font:
                continue
            seen.add(font.indirect_reference.idnum)
            original = font["/ToUnicode"].get_data()
            repaired = re.sub(
                rb"(?m)^(<[0-9A-F]{2}> )<([0-9A-F]{5,6})>$",
                lambda m: m[1] + b"<" + chr(int(m[2], 16)).encode("utf-16be").hex().upper().encode() + b">",
                original,
            )
            if repaired != original:
                cmap = DecodedStreamObject()
                cmap.set_data(repaired)
                font[NameObject("/ToUnicode")] = cmap
    verified = BytesIO()
    writer.write(verified)
    return verified.getvalue()


def pdf_report(view):
    output = BytesIO()
    doc = Report(view, output)
    doc.paragraph(TITLE, 24, after=9)
    doc.paragraph(view["status_detail"], 10, after=8)
    for section in [*view["sections"], *appendices(view)]:
        doc.section(section)
    doc.c.save()
    return _unicode_pdf(output.getvalue())
