"""Download-ready versions of a briefing: one self-contained HTML page and a PDF."""

from __future__ import annotations

import io
from html import escape
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from . import charts

STATUS_TEXT = {
    "VERIFIED": "Every number was calculated twice, by independent routes, and both agree.",
    "PRELIMINARY": "Some numbers could not be double-checked. Treat them as provisional.",
    "BLOCKED": "Two independent calculations disagreed, so no findings are shown as fact.",
}


def _money(b, value):
    from .format import money, number_text

    style = b["context"].get("number_style", "international")
    places = 0 if abs(float(value)) >= 1000 else 2
    if b["measure"]["kind"] == "money":
        return money(value, b["context"].get("currency", ""), places, style)
    return number_text(value, places, style)


def _bars(b):
    periods = b["periods"]
    if not periods:
        return ""
    peak = max(float(p["total"]) for p in periods) or 1
    width = max(320, 44 * len(periods) + 20)
    parts = [
        f'<svg viewBox="0 0 {width} 150" role="img" aria-label="Total by period" width="100%">'
    ]
    for i, p in enumerate(periods):
        h = max(1, 100 * max(float(p["total"]), 0) / peak)
        x = 10 + i * 44
        fill = "#1f5f8b" if p["complete"] else "#b9c4cc"
        parts.append(f'<rect x="{x}" y="{110 - h:.1f}" width="32" height="{h:.1f}" fill="{fill}"/>')
        parts.append(
            f'<text x="{x + 16}" y="126" font-size="9" text-anchor="middle">{escape(p["label"].replace(" 20", " ’")[:12])}</text>'
        )
        parts.append(
            f'<text x="{x + 16}" y="{104 - h:.1f}" font-size="8" text-anchor="middle">{escape(p["display"])}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def html_report(b):
    e = escape
    ctx = b["context"]
    title = (
        f"{ctx['business_name']} — business briefing"
        if ctx["business_name"]
        else "Business briefing"
    )
    out = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        f"<title>{e(title)}</title><meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<style>body{font:16px/1.5 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1b1f23}"
        "h1{font-size:1.7rem;margin-bottom:.2rem}h2{margin-top:2rem;border-bottom:1px solid #d0d7de;padding-bottom:.2rem}"
        ".meta{color:#57606a;font-size:.9rem}.badge{display:inline-block;padding:.15rem .6rem;border-radius:1rem;font-size:.8rem;border:1px solid}"
        ".VERIFIED{background:#e6f4ea;border-color:#1e7e34}.PRELIMINARY{background:#fff8e1;border-color:#b78103}.BLOCKED{background:#fdecea;border-color:#b42318}"
        ".kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:.8rem}.kpi{border:1px solid #d0d7de;border-radius:8px;padding:.7rem}"
        ".kpi b{display:block;font-size:1.3rem}.kpi span{color:#57606a;font-size:.85rem}table{border-collapse:collapse;width:100%;margin:.5rem 0}"
        "th,td{border-bottom:1px solid #e5e9ee;padding:.3rem .5rem;text-align:left}td.n,th.n{text-align:right}"
        ".finding{margin:1rem 0}.option{margin:.3rem 0 0 1rem;padding:.4rem .7rem;background:#f4f7fb;border-left:3px solid #8aa4bd;font-size:.95rem}"
        ".option small{display:block;color:#57606a}@media print{body{margin:0}}</style></head><body>",
        f"<h1>{e(title)}</h1>",
        f"<p class='meta'>From {e(b['source']['file'])} · table {e(b['source']['table'])} · "
        f"{e(b['generated_at'])} · goal: {e(ctx['goal'].replace('_', ' '))}</p>",
        f"<p><span class='badge {e(b['verification']['status'])}'>{e(b['verification']['status'])}</span> "
        f"{e(STATUS_TEXT[b['verification']['status']])}</p>",
    ]
    if b["verification"]["status"] == "BLOCKED":
        out.append("<p>No findings are shown. See the checks that disagreed below.</p>")
    for f in b["findings"]:
        out.append(f"<div class='finding'><h3>{e(f['title'])}</h3><p>{e(f['text'])}</p>")
        for o in f["options"]:
            out.append(f"<div class='option'><small>{e(o['label'])}</small>{e(o['text'])}</div>")
        out.append("</div>")
    nar = b.get("narrative")
    if nar and nar.get("paragraphs"):
        out.append("<h2>Summary</h2>")
        out += [f"<p>{e(p['text'])}</p>" for p in nar["paragraphs"]]
        out.append(f"<p class='meta'>{e(nar['label'])}</p>")
    if b["kpis"]:
        out.append("<h2>Key numbers</h2><div class='kpis'>")
        for k in b["kpis"]:
            out.append(
                f"<div class='kpi'><b>{e(k['display'])}</b>{e(k['label'])}<br><span>{e(k['definition'])}</span></div>"
            )
        out.append("</div>")
    if b["periods"]:
        out.append(f"<h2>By {e(b['granularity'])}</h2>{_bars(b)}")
        out.extend(charts.svg(sp) for sp in charts.specs_for_briefing(b))
        out.append(
            "<table><tr><th>Period</th><th class='n'>Total</th><th class='n'>Records</th><th>Covered</th></tr>"
        )
        for p in b["periods"]:
            cov = (
                "complete"
                if p["complete"]
                else f"partial ({round(p['coverage'] * 100)}%), not compared"
            )
            out.append(
                f"<tr><td>{e(p['label'])}</td><td class='n'>{e(p['display'])}</td><td class='n'>{p['rows']}</td><td>{e(cov)}</td></tr>"
            )
        out.append("</table>")
    for seg in b["segments"]:
        out.append(
            f"<h2>By {e(seg['dimension'])}</h2><table><tr><th>{e(seg['dimension'])}</th><th class='n'>Total</th><th class='n'>Share</th></tr>"
        )
        for v in seg["values"]:
            share = "" if v["share_pct"] is None else f"{v['share_pct']}%"
            out.append(
                f"<tr><td>{e(v['value'])}</td><td class='n'>{e(v['display'])}</td><td class='n'>{e(share)}</td></tr>"
            )
        out.append("</table>")
    ch = b["change"]
    if ch:
        for seg in ch["by_segment"]:
            out.append(
                f"<h2>What changed by {e(seg['dimension'])}: {e(ch['previous']['label'])} → {e(ch['current']['label'])}</h2>"
                "<table><tr><th>Value</th><th class='n'>Before</th><th class='n'>After</th><th class='n'>Change</th></tr>"
            )
            for v in seg["values"]:
                out.append(
                    f"<tr><td>{e(v['value'])}</td><td class='n'>{e(_money(b, v['before']))}</td>"
                    f"<td class='n'>{e(_money(b, v['after']))}</td><td class='n'>{e(v['display'])}</td></tr>"
                )
            out.append("</table>")
    out.append("<h2>How to read this</h2><ul>")
    out += [f"<li>{e(t)}</li>" for t in b["honesty"]]
    r = b["rows"]
    out.append(
        f"<li>{r['used']} of {r['total']} records were used; {r['left_out_bad_amount']} had no readable amount and "
        f"{r['left_out_missing_date']} had no usable date.</li>"
    )
    v = b["verification"]
    out.append(
        f"<li>{e(v['method'])} Checks run: {v['checks_run']}; failed: {len(v['checks_failed'])}.</li></ul>"
    )
    out.append(
        f"<p class='meta'>Source file fingerprint (SHA-256): {e(b['source']['source_sha256'])}</p></body></html>"
    )
    return "".join(out)


_FONT = "BriefSans"


def _font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if _FONT not in pdfmetrics.getRegisteredFontNames():
        path = Path(__file__).parents[1] / "presentation" / "fonts" / "NotoSans-Regular.ttf"
        pdfmetrics.registerFont(TTFont(_FONT, str(path)))
    return _FONT


def pdf_report(b):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    f = _font()
    x = xml_escape
    base = ParagraphStyle("b", fontName=f, fontSize=10, leading=14)
    h1 = ParagraphStyle("h1", parent=base, fontSize=18, leading=22, spaceAfter=4)
    h2 = ParagraphStyle(
        "h2",
        parent=base,
        fontSize=13,
        leading=16,
        spaceBefore=12,
        spaceAfter=4,
        textColor=colors.HexColor("#1f5f8b"),
    )
    small = ParagraphStyle(
        "s", parent=base, fontSize=8.5, leading=11, textColor=colors.HexColor("#57606a")
    )
    option = ParagraphStyle(
        "o",
        parent=base,
        fontSize=9.5,
        leftIndent=12,
        backColor=colors.HexColor("#f4f7fb"),
        borderPadding=3,
        spaceBefore=2,
    )
    ctx = b["context"]
    title = (
        f"{ctx['business_name']} — business briefing"
        if ctx["business_name"]
        else "Business briefing"
    )
    story = [
        Paragraph(x(title), h1),
        Paragraph(
            x(f"From {b['source']['file']} · table {b['source']['table']} · {b['generated_at']}"),
            small,
        ),
        Spacer(1, 4),
        Paragraph(
            x(f"{b['verification']['status']}: {STATUS_TEXT[b['verification']['status']]}"), base
        ),
    ]
    for item in b["findings"]:
        story.append(Paragraph(x(item["title"]), h2))
        story.append(Paragraph(x(item["text"]), base))
        for o in item["options"]:
            story.append(Paragraph(x(f"{o['label']}: {o['text']}"), option))

    nar = b.get("narrative")
    if nar and nar.get("paragraphs"):
        story.append(Paragraph("Summary", h2))
        for para in nar["paragraphs"]:
            story.append(Paragraph(x(para["text"]), base))
        story.append(Paragraph(x(nar["label"]), small))

    def table(rows, widths):
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), f),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef4")),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8d1d9")),
                    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ]
            )
        )
        return t

    if b["kpis"]:
        story.append(Paragraph("Key numbers", h2))
        story.append(
            table(
                [["Number", "Value"]]
                + [[Paragraph(x(k["label"]), small), k["display"]] for k in b["kpis"]],
                [110 * mm, 55 * mm],
            )
        )
    if b["periods"]:
        story.append(Paragraph(x(f"By {b['granularity']}"), h2))
        story.append(
            table(
                [["Period", "Total", "Records", "Covered"]]
                + [
                    [
                        p["label"],
                        p["display"],
                        str(p["rows"]),
                        "complete" if p["complete"] else "partial",
                    ]
                    for p in b["periods"]
                ],
                [55 * mm, 45 * mm, 25 * mm, 35 * mm],
            )
        )
        for sp in charts.specs_for_briefing(b):
            story.append(Spacer(1, 4 * mm))
            story.append(charts.drawing(sp, f))
    for seg in b["segments"]:
        story.append(Paragraph(x(f"By {seg['dimension']}"), h2))
        story.append(
            table(
                [[seg["dimension"], "Total", "Share"]]
                + [
                    [
                        Paragraph(x(v["value"]), small),
                        v["display"],
                        "" if v["share_pct"] is None else f"{v['share_pct']}%",
                    ]
                    for v in seg["values"]
                ],
                [80 * mm, 50 * mm, 30 * mm],
            )
        )
    ch = b["change"]
    if ch:
        for seg in ch["by_segment"]:
            story.append(
                Paragraph(
                    x(
                        f"What changed by {seg['dimension']}: {ch['previous']['label']} to {ch['current']['label']}"
                    ),
                    h2,
                )
            )
            story.append(
                table(
                    [["Value", "Before", "After", "Change"]]
                    + [
                        [
                            Paragraph(x(v["value"]), small),
                            _money(b, v["before"]),
                            _money(b, v["after"]),
                            v["display"],
                        ]
                        for v in seg["values"]
                    ],
                    [55 * mm, 38 * mm, 38 * mm, 38 * mm],
                )
            )
    story.append(Paragraph("How to read this", h2))
    for t in b["honesty"]:
        story.append(Paragraph(x("• " + t), base))
    r = b["rows"]
    story.append(
        Paragraph(
            x(
                f"• {r['used']} of {r['total']} records used; {r['left_out_bad_amount']} without a readable amount; {r['left_out_missing_date']} without a usable date."
            ),
            base,
        )
    )
    story.append(Paragraph(x("• " + b["verification"]["method"]), base))
    story.append(
        Paragraph(x(f"Source file fingerprint (SHA-256): {b['source']['source_sha256']}"), small)
    )
    buffer = io.BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=title,
    ).build(story)
    return buffer.getvalue()
