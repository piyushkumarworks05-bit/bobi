"""Shared chart geometry for inline SVG and vector PDF. Geometry is not reported as data."""

from fractions import Fraction
from html import escape
import json

from .charts import compact
from .view import lint

WIDTH = 760
INK = "#15283e"
BLUE = "#1f567d"
ORANGE = "#8d4a16"
PALE = ("#e3eff8", "#f4eadb")
ZERO = Fraction()


def numeric(fact):
    return Fraction(fact["exact"]) if fact else None


def with_sign(fact, signed=True):
    if fact is None:
        return "not available"
    value = fact["display"]
    return lint("+" + value if signed and numeric(fact) > 0 else value)


def waterfall_intervals(chart):
    values = [numeric(f) for f in chart["series"][0]["values"]]
    cursor = values[0]
    result = [(ZERO, cursor)]
    for value in values[1:-1]:
        end = cursor + value
        result.append((cursor, end))
        cursor = end
    return [*result, (ZERO, values[-1])]


def table_rows(chart):
    for i, cat in enumerate(chart["categories"]):
        marks = " · ".join(cat["markers"])
        for series in chart["series"]:
            fact = series["values"][i]
            yield {
                "label": cat["label"], "series": series["label"], "markers": marks,
                "display": fact["display"] if fact else "not available",
                "exact": fact["exact"] if fact else "not available", "ref": fact["ref"] if fact else "",
            }


class Art:
    def __init__(self, height):
        self.height = height
        self.elements = []

    def rect(self, x, y, w, h, fill, stroke=None, hatch=False):
        self.elements.append(("rect", (x, y, w, h, fill, stroke, hatch)))

    def line(self, x, y, x2, y2, stroke=INK, dash=False):
        self.elements.append(("line", (x, y, x2, y2, stroke, dash)))

    def text(self, x, y, value, *, size=13, right=False, color=INK):
        self.elements.append(("text", (x, y, lint(value), size, right, color)))


def domain(values):
    valid = [v for v in values if v is not None]
    lo, hi = min([ZERO, *valid]), max([ZERO, *valid])
    return lo, hi - lo or Fraction(1)


def bars(chart):
    height = 49 + 34 * len(chart["categories"])
    art = Art(height)
    plot_x, plot_width = 252, 389
    values = [[numeric(f) for f in s["values"]] for s in chart["series"]]
    intervals = waterfall_intervals(chart) if chart["type"] == "waterfall" else None
    lo, span = domain([v for pair in intervals for v in pair] if intervals else [
        x for column in values for x in column
    ])

    def x(value):
        return plot_x + plot_width * float((value - lo) / span)

    axis = x(ZERO)
    art.line(axis, 12, axis, height - 24)
    art.text(axis + 4, height - 6, "0", size=11)
    signed = chart["type"] in ("waterfall", "segments")
    for i, cat in enumerate(chart["categories"]):
        y = 15 + i * 34
        art.text(6, y + 15, compact(cat["short"], 25), size=10)
        for j, s in enumerate(chart["series"]):
            fact = s["values"][i]
            value = values[j][i]
            if value is None:
                continue
            start, end = intervals[i] if intervals else (ZERO, value)
            left = min(x(start), x(end))
            width = abs(x(end) - x(start))
            # A minimum-width outlined mark distinguishes a true non-zero value from zero.
            sliver = value != 0 and width < 2
            if sliver:
                width = 2
                left = x(start) - width if end < start else x(start)
            fill = ORANGE if value < 0 else BLUE
            if width:
                art.rect(left, y + 3 + j * 13, width, 10,
                         "#ffffff" if sliver or j == 1 else fill, fill,
                         hatch=value < 0 or j == 1 or sliver)
            raw_label = "Raw " if len(values) == 2 and j == 0 else ("Credit " if j == 1 and i > 1 else "")
            art.text(752, y + 12 + j * 13,
                     raw_label + with_sign(fact, signed), size=11, right=True)
    return art


def timeline(chart):
    art = Art(224)
    data = chart["series"][0]["values"]
    values = [numeric(f) for f in data]
    lo, span = domain(values)
    step = 704 / len(values)
    previous = None

    def y(v):
        return 172 - 132 * float((v - lo) / span)

    for i, cat in enumerate(chart["categories"]):
        start = 43 + i * step
        matches = cat["periods"]
        if matches:
            art.rect(start, 33, step, 146, PALE[matches[0]], None, len(matches) > 1)
    art.line(43, y(ZERO), 748, y(ZERO), INK, True)
    art.text(37, y(ZERO) + 4, "0", size=11, right=True)
    for i, (cat, fact, v) in enumerate(zip(chart["categories"], data, values)):
        x = 43 + (i + .5) * step
        if v is not None:
            here = (x, y(v))
            if previous is not None:
                art.line(*previous, *here, BLUE)
            art.rect(x - 2.5, here[1] - 2.5, 5, 5, BLUE, INK)
            art.text(x + min(step / 2 - 3, 27), here[1] - 8, with_sign(fact, False),
                     size=10, right=True)
            previous = here
        else:
            previous = None
            art.text(x + 10, 76, "Gap", size=10, right=True)
        if len(values) <= 10 or i % 2 == 0:
            art.text(x + min(step / 2 - 1, 29), 195, cat["short"], size=9, right=True)
        markers = cat["markers"]
        mark = "".join(code for term, code in (
            ("Partial", "P"), ("Zero-filled", "Z"), ("Missing", "M"), ("event", "E"))
            if any(term in m for m in markers))
        flags = "".join("A" if group == 0 else "B" for group in cat["periods"])
        if mark or flags:
            art.text(x + 16, 209, (flags + " " + mark).strip(), size=9, right=True)
    return art


def geometry(chart):
    return timeline(chart) if chart["type"] == "timeline" else bars(chart)


def svg(chart, key):
    art = geometry(chart)
    items = [
        f'<svg class="export-chart" viewBox="0 0 {WIDTH} {art.height}" role="img" '
        f'tabindex="0" aria-labelledby="{key}-title {key}-desc" xmlns="http://www.w3.org/2000/svg">',
        f'<title id="{key}-title">{escape(chart["title"])}</title>',
        f'<desc id="{key}-desc">{escape(chart["alt"])}</desc>',
        f'<defs><pattern id="{key}-hatch" width="5" height="5" patternUnits="userSpaceOnUse">'
        '<path d="M-1 1 L1 -1 M0 5 L5 0 M4 6 L6 4" stroke="#65482c" stroke-width="0.8"/>'
        '</pattern></defs>',
    ]
    for kind, args in art.elements:
        if kind == "rect":
            x, y, w, h, fill, stroke, hatch = args
            box = f'x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}"'
            edge = f' stroke="{stroke}"' if stroke else ""
            items.append(f'<rect {box} fill="{fill}"{edge}/>')
            if hatch:
                items.append(f'<rect {box} fill="url(#{key}-hatch)"/>')
        elif kind == "line":
            x, y, x2, y2, color, dash = args
            ls = ' stroke-dasharray="3 2"' if dash else ""
            items.append(f'<line x1="{x:.3f}" y1="{y:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="{color}"{ls}/>')
        else:
            x, y, value, size, right, color = args
            anchor = ' text-anchor="end"' if right else ""
            items.append(
                f'<text x="{x:.3f}" y="{y:.3f}" font-size="{size}"{anchor} fill="{color}">{escape(value)}</text>'
            )
    for row in table_rows(chart):
        items.append(
            '<g data-label="' + escape(row["label"], quote=True)
            + '" data-series="' + escape(row["series"], quote=True)
            + '" data-exact="' + escape(row["exact"], quote=True)
            + '" data-ref="' + escape(row["ref"], quote=True) + '"/>'
        )
    items.append("</svg>")
    return "".join(items)


def chart_json(chart):
    return json.dumps(chart, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
