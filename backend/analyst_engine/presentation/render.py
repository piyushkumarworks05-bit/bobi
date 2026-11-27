"""Offline renderers. Content and numeric formatting come exclusively from the view."""

from html import escape

from .view import lint
from .chart_art import svg, table_rows

TITLE = "Investigation briefing"
PALETTE = {
    "VERIFIED": ("17604F", "E1F3EE"),
    "PRELIMINARY": ("694508", "FFF2CB"),
    "BLOCKED": ("8F3030", "FCE7E6"),
    "STALE": ("574088", "EEE8FA"),
}
CSS = """
:root{background:#eff3f7;color:#14243b;font:16px/1.55 system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0}main{max-width:1170px;margin:auto;padding:30px 26px 64px}
h1{font-size:clamp(2rem,5vw,3.1rem);line-height:1.1;margin:.35em 0}
h2{font-size:1.35rem;margin:0 0 .8rem}h3{font-size:1rem;margin:0 0 .6rem}
a{color:#19457c}header a{font-size:.9rem}header p{margin:.75em 0}
.banner{padding:14px 18px;border-radius:10px;border:1px solid currentColor;margin:20px 0;
display:flex;gap:12px;flex-wrap:wrap;align-items:baseline}
.banner strong{letter-spacing:.06em}.verified{color:#17604f;background:#e1f3ee}
.preliminary{color:#694508;background:#fff2cb}.blocked{color:#8f3030;background:#fce7e6}
.stale{color:#574088;background:#eee8fa}
form,nav{background:white;border:1px solid #d4deea;padding:14px 16px;border-radius:10px;margin:12px 0}
form label,form button,form select,nav a{margin:4px 10px 4px 0}form label{display:inline-block}
select,button{font:inherit;border-radius:6px;border:1px solid #8ba3bf;padding:4px 9px}
button{background:#e9f0f8;color:#163c6a;cursor:pointer}button:hover{background:#dce8f6}
section{margin-top:22px;background:#fff;border:1px solid #d4deea;padding:18px;border-radius:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}
.card{background:#f7f9fc;border:1px solid #e1e8f1;border-radius:8px;padding:14px;min-width:0}
dl,dd{margin:0}.field{padding:6px 0;border-top:1px solid #dbe5ef}
dt{font-size:.83rem;color:#405676}dd{font-variant-numeric:tabular-nums}
h3,dd,code{overflow-wrap:anywhere}p{margin:.35em 0 .8em}
.base,.ref{display:block;font-size:.82rem;color:#455c79}.ref{margin-top:.12em}
.note{color:#405676}.appendix summary{cursor:pointer;font-weight:650}
.appendix details[open] summary{margin-bottom:12px}.idlist{overflow-wrap:anywhere}
figure{margin:14px 0 22px;padding:14px;border:1px solid #d4deea;border-radius:8px}
.export-chart{width:100%;height:auto;display:block}figure .banner{margin:6px 0}
figure summary{cursor:pointer}figure table{width:100%;border-collapse:collapse;table-layout:fixed}
figure th,figure td{text-align:left;padding:4px;border-block-end:1px solid #d4deea;overflow-wrap:anywhere}
:focus-visible{outline:3px solid #1f567d;outline-offset:4px}
@media print{body,main,section,.card{background:#fff;color:#000}main{padding:0;max-width:none}
nav,form{display:none}figure{break-inside:avoid;page-break-inside:avoid}svg{filter:grayscale(1)}
.banner{color:#000;background:#fff}.cards{display:block}.card{break-inside:avoid}}
"""


def mark(value):
    return escape(lint(value), quote=True)


def field_text(field):
    base = " (" + field["base"] + ")" if field.get("base") else ""
    ref = " [" + field["ref"] + "]" if field.get("ref") else ""
    return lint(field["label"] + " · " + field["value"] + base + ref)


def appendices(view):
    exact = [
        {
            "title": lint(item["ref"] + " · " + item["label"]),
            "fields": [
                {"label": "Display", "value": item["display"]},
                {"label": "Stored exact value", "value": item["exact"]},
                {"label": "Stored field", "value": item["source"]},
            ],
        }
        for item in view["exact_values"]
    ]
    yield {
        "title": "Exact values and field references",
        "note": "The exact values are copied from the saved records before display rounding.",
        "cards": exact or [{
            "title": "Section not available",
            "fields": [{"label": "Availability", "value": "not available"}],
        }],
    }
    if view["row_id_appendix"] is not None:
        yield {
            "title": "Opt-in appendix · Contributing row IDs",
            "note": "Engine-assigned row IDs only. Use the data version and query IDs in the audit trail.",
            "cards": [
                {
                    "title": item["label"],
                    "fields": [
                        {"label": "Row IDs", "value": lint(", ".join(item["row_ids"][i:i + 12]))}
                        for i in range(0, len(item["row_ids"]), 12)
                    ],
                }
                for item in view["row_id_appendix"]
            ] or [{
                "title": "Section not available",
                "fields": [{"label": "Availability", "value": "No stored row IDs are available."}],
            }],
        }


def _html_sections(sections, *, charts=(), appendix=False):
    def show_field(field):
        label, value = mark(field["label"]), mark(field["value"])
        missing = field.get("base")
        base = (' <span class="base">(' + mark(missing) + ")</span>") if missing else ""
        ref = field.get("ref")
        ref_link = f'<a class="ref" href="#exact-{mark(ref)}">Exact value · {mark(ref)}</a>' if ref else ""
        return f'<div class="field"><dt>{label}</dt><dd>{value}{base}{ref_link}</dd></div>'

    for section in sections:
        title = mark(section["title"])
        detail = f'<p class="note">{mark(section["note"])}</p>' if section.get("note") else ""
        cards = []
        for card in section["cards"]:
            fields = "".join(show_field(field) for field in card["fields"])
            subject = mark(card["title"])
            ref = card["title"].split(" · ", 1)[0]
            anchor = f' id="exact-{mark(ref)}"' if appendix and ref.startswith("F") and ref[1:].isdigit() else ""
            cards.append(f'<div class="card"{anchor}><h3>{subject}</h3><dl>{fields}</dl></div>')
        figures = "".join(
            chart_html(chart, f"chart-{index}") for index, chart in enumerate(charts)
            if chart["section"] == section["title"]
        )
        content = detail + figures + '<div class="cards">' + "".join(cards) + "</div>"
        if appendix:
            yield f'<section class="appendix"><details><summary>{title}</summary>{content}</details></section>'
        else:
            yield f'<section><h2>{title}</h2>{content}</section>'


def _banner(view):
    status = mark(view["status"])
    detail = mark(view["status_detail"])
    return f'<div class="banner {status.lower()}"><strong>{status}</strong> {detail}</div>'


def chart_html(chart, key):
    title = mark(chart["title"])
    if chart["unavailable"]:
        return f'<p><strong>{title}</strong> · {mark(chart["unavailable"])}</p>'
    detail = "".join(
        f'<p>{mark(item["label"])} · {mark(item["value"])}</p>' for item in chart["extras"]
    )
    rows = "".join(
        "<tr>" + "".join(f"<td>{mark(row[col])}</td>" for col in
                         ("label", "series", "display", "exact", "ref", "markers")) + "</tr>"
        for row in table_rows(chart)
    )
    method = f'<p>{mark(chart["method"])}</p>' if chart["method"] else ""
    status = chart["status"]
    stamp = status + " DRAFT" if status in {"STALE", "BLOCKED"} else status
    return (
        f'<figure><div class="banner {status.lower()}"><strong>{mark(stamp)}</strong></div>'
        f'<figcaption><strong>{title}</strong><p>{mark(chart["caption"])}</p>{method}</figcaption>'
        f'{svg(chart, key)}{detail}<details><summary>Show data table</summary>'
        f'<table><thead><tr><th scope="col">Category</th><th scope="col">Series</th>'
        f'<th scope="col">Display value</th><th scope="col">Exact value</th>'
        f'<th scope="col">Reference</th><th scope="col">Markers</th>'
        f'</tr></thead><tbody>{rows}</tbody></table></details></figure>'
    )


def dashboard(view):
    record = mark(view["investigation_id"])
    api = f"/api/analysis/investigations/{record}/presentation"
    indian = view["numbering"] == "indian"
    row_ids = view["row_id_appendix"] is not None
    chart_limit = view.get("chart_limit", 8)
    opts = f'numbering={view["numbering"]}&amp;row_ids={str(row_ids).lower()}'
    gamma_opts = f'numbering={view["numbering"]}'
    if chart_limit != 8:
        parameter = f"&amp;chart_limit={chart_limit}"
        opts += parameter
        gamma_opts += parameter
    draft = view["status"] in {"STALE", "BLOCKED"}
    draft_opt = "&amp;draft=true" if draft else ""
    draft_caption = " draft" if draft else ""
    blocks = "".join(_html_sections(view["sections"], charts=view.get("charts", ())))
    appendix = "".join(_html_sections(appendices(view), appendix=True))
    links = (
        f'<a href="{api}/pdf?{opts}{draft_opt}">Download PDF{draft_caption}</a>'
        f'<a href="{api}/pptx?{opts}{draft_opt}">Download PowerPoint{draft_caption}</a>'
        f'<a href="{api}/gamma?{gamma_opts}{draft_opt}">Download for Gamma{draft_caption}</a>'
        f'<a href="{api}?{opts}">Open audit view (JSON)</a>'
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{mark(TITLE)}</title><style>{CSS}</style></head><body><main>
<header><a href="/">Back to analysis workspace</a><h1>{mark(TITLE)}</h1></header>
{_banner(view)}
<p class="note">Comparison query {mark(view["comparison_query_id"])} · Data versions {mark(", ".join(view.get("provenance", {}).get("data_versions", ())))}</p>
<form method="get"><label>Number formatting <select name="numbering">
<option value="international"{'' if indian else ' selected'}>International</option>
<option value="indian"{' selected' if indian else ''}>Lakh / crore</option></select></label>
<label><input name="row_ids" type="checkbox" value="true"{' checked' if row_ids else ''}>
Include contributing row IDs</label>
<label>Chart categories <input type="number" name="chart_limit" min="4" max="12" value="{chart_limit}"></label>
<button type="submit">Update view and export options</button></form>
<nav aria-label="Downloads">{links}
<p class="note">For Gamma, choose Import and upload the downloaded PowerPoint file. The Gamma file omits contributing row IDs.</p>
</nav>{blocks}{appendix}
</main></body></html>"""

