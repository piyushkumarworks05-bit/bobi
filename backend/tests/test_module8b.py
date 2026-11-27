"""File-level exports, against development fixtures and synthetic presentation records."""

from copy import deepcopy
from fractions import Fraction
from io import BytesIO
import json
import math
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pypdf import PdfReader
import pytest

from analyst_engine.analysis import FakeProvider
from analyst_engine.api import create_app
from analyst_engine.errors import EngineError
from analyst_engine.presentation.chart_art import bars, table_rows, waterfall_intervals
from analyst_engine.presentation.charts import build_charts
from analyst_engine.presentation.deck8b import MAX_BODY_LINES, powerpoint
from analyst_engine.presentation.pdf8b import pdf_report
from analyst_engine.presentation.pdf_fonts import font_for
from analyst_engine.presentation.pptx_charts import EXACT_NS, chart_numbers
from analyst_engine.presentation.render import dashboard
from analyst_engine.presentation.view import lint

from test_module7 import CASES, proposals, sentence, start, step, via_quality
from test_module8 import complete, dashboard_endpoint, endpoint


NS = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}
SCALAR = re.compile(r"(?<![\w.])(?:[+−-]?\d(?:[\d,.]*\d)?(?:/\d+)?)(?![\w.])")
CHART_ROW = re.compile(r"Chart data (F\d+) · Display (.+?) · Exact (\S+)")
HEADLINES = {
    "Baseline value", "Current value", "Absolute change", "Percentage change", "Percentage base",
    "Residual", "Unexplained share", "Combined explained share",
}


def source_record(engine, kind):
    if kind != "large-residual":
        return complete(engine, checks=kind == "verified", injected=kind == "preliminary")[0]
    case = deepcopy(CASES["price_cut"])
    case["csv"] = case["csv"].replace(",100,", ",-100,")
    initial, _ = start(engine, case)
    quantity_id = initial["plan"]["quantity_metric"]
    plan = {**initial["plan"], "quantity_metric": None, "orders_metric": quantity_id}
    record = engine.start_investigation(initial["source_query_id"], plan, "Reviewer")
    record = via_quality(engine, record, continue_after_welch=True)
    record = step(engine, record, ack=True)
    record = step(engine, record, ack=True)
    hypotheses = proposals(record, "large-residual")
    provider = FakeProvider([
        hypotheses, {"sentences": [sentence(hypotheses["hypotheses"][0]["target"])]},
    ])
    record = step(engine, record, provider=provider)
    record = step(engine, record, provider=provider)
    assert record["stage"] == "completed"
    dec = record["step_results"]["decompose"]
    assert Fraction(dec["residual"]) == Fraction(record["step_results"]["define"]["change"])
    return record


def bundle(client, record, **query):
    paths = {
        "view": endpoint(record), "html": dashboard_endpoint(record),
        "pdf": endpoint(record) + "/pdf", "pptx": endpoint(record) + "/pptx",
    }
    payload = {}
    for key, path in paths.items():
        response = client.get(path, params=query)
        assert response.status_code == 200, (key, response.text[:300])
        payload[key] = response.json() if key == "view" else response.content
    return payload


def check_numbers(text, view):
    counts = 0
    normalized = " ".join(text.split())
    for card in (card for sec in view["sections"] for card in sec["cards"]):
        for f in card["fields"]:
            if not f.get("ref"):
                continue
            assert f'{f["label"]} · {f["value"]}' in normalized
            counts += 1
    known = {
        token.lstrip("+−-").replace(",", "")
        for token in SCALAR.findall(json.dumps(view, ensure_ascii=False) + " 0")
    }
    for token in SCALAR.findall(normalized):
        assert token.lstrip("+−-").replace(",", "") in known, token
    assert HEADLINES <= {f["label"] for f in view["exact_values"]}
    for f in view["exact_values"]:
        assert f'Stored exact value · {f["exact"]}' in normalized
    return counts


def check_svg(html, charts):
    expected = [s for s in charts if not s["unavailable"]]
    fragments = re.findall(r"<svg\b.*?</svg>", html.decode(), flags=re.S)
    assert len(fragments) == len(expected)
    for fragment, spec in zip(fragments, expected):
        root = ET.fromstring(fragment)
        desc = root.find("{*}desc")
        assert lint(desc.text) == spec["alt"]
        assert root.attrib["tabindex"] == "0" and root.attrib["role"] == "img"
        rows = [x.attrib for x in root.findall("{*}g")]
        assert rows == [
            {"data-label": r["label"], "data-series": r["series"],
             "data-exact": r["exact"], "data-ref": r["ref"]}
            for r in table_rows(spec)
        ]
        assert not root.findall(".//{*}script")
    assert html.count(b"Show data table") == len(expected)


def check_pdf(data, view):
    pdf = PdfReader(BytesIO(data))
    root = pdf.trailer["/Root"]
    assert "/OpenAction" not in root and "/AA" not in root and "/Names" not in root
    pages = []
    for page in pdf.pages:
        text = page.extract_text()
        assert lint(text) == text
        assert view["status"] in text and view["comparison_query_id"] in text
        assert all(v in text for v in view["provenance"]["data_versions"])
        assert not page.get("/Annots") and "/AA" not in page
        for font in page["/Resources"]["/Font"].values():
            descriptor = font.get_object()["/FontDescriptor"]
            assert any(key in descriptor for key in ("/FontFile", "/FontFile2", "/FontFile3"))
        pages.append(text)
    all_text = "\n".join(pages)
    expected = [
        (r["ref"], r["display"], r["exact"])
        for chart in view["charts"] if not chart["unavailable"]
        for r in table_rows(chart) if r["ref"]
    ]
    assert CHART_ROW.findall(all_text) == expected
    return pages, check_numbers(all_text, view)


def inspect_pptx(data, view):
    expected = [s for s in view["charts"] if not s["unavailable"]]
    presentation = Presentation(BytesIO(data))
    checked_charts, notes, shapes_text, shape_details = [], [], [], []
    with ZipFile(BytesIO(data)) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith((".rels", ".xml")):
                xml = ET.fromstring(archive.read(name))
                if name.endswith(".rels"):
                    assert all(r.attrib.get("TargetMode") != "External" for r in xml)
        for slide in presentation.slides:
            title = slide.shapes.title
            assert title == slide.shapes[0]
            assert title.placeholder_format.type == PP_PLACEHOLDER.TITLE
            assert slide.shapes[1].is_placeholder
            assert len([s for s in slide.shapes if s.is_placeholder
                        and s.placeholder_format.type == PP_PLACEHOLDER.TITLE]) == 1
            assert view["status"] in slide.shapes[1].text
            assert len(slide.shapes[1].text_frame.paragraphs) <= MAX_BODY_LINES + 1
            slide_text = []
            for shape in slide.shapes:
                props = shape._element.xpath(".//p:cNvPr")[0]
                assert lint(props.attrib["descr"])
                assert shape.top + shape.height <= presentation.slide_height
                assert shape.left + shape.width <= presentation.slide_width
                if shape.has_text_frame:
                    slide_text.append(lint(shape.text))
                if shape.has_chart:
                    assert shape.top >= slide.shapes[1].top + slide.shapes[1].height
                    chart = shape.chart
                    xml = ET.fromstring(chart._chartSpace.xml)
                    spec = json.loads(xml.find(f".//{{{EXACT_NS}}}spec").text)
                    assert spec == expected[len(checked_charts)]
                    assert props.attrib["descr"] == spec["alt"]
                    expected_columns, _ = chart_numbers(spec)
                    for element, (_, expected_values) in zip(xml.findall(".//c:ser", NS), expected_columns, strict=True):
                        pts = {
                            int(x.attrib["idx"]): float(x.find("c:v", NS).text)
                            for x in element.findall("./c:val/c:numRef/c:numCache/c:pt", NS)
                        }
                        for index, exact in enumerate(expected_values):
                            if exact is None:
                                assert index not in pts
                            else:
                                assert pts[index] == float(exact)
                    wb = load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob))
                    plot_sheet = wb.worksheets[0]
                    for col, (_, expected_values) in enumerate(expected_columns, 2):
                        for row, exact in enumerate(expected_values, 2):
                            value = plot_sheet.cell(row, col).value
                            if exact is None:
                                assert value is None
                            else:
                                assert math.isclose(value, float(exact), rel_tol=2e-15, abs_tol=0)
                    exact_sheet = list(wb["Exact values"].values)[1:]
                    assert exact_sheet == [
                        (r["label"], r["series"], r["display"], r["exact"], r["ref"] or None, r["markers"] or None)
                        for r in table_rows(spec)
                    ]
                    checked_charts.append(spec)
                shape_details.append((props.attrib["descr"], shape.left, shape.top, shape.width, shape.height))
            text = "\n".join(slide_text)
            assert view["comparison_query_id"] in text
            assert all(v in text for v in view["provenance"]["data_versions"])
            note = lint(slide.notes_slide.notes_text_frame.text)
            for caption in ("Method ·", "Open findings ·", "Evidence ·", "Status ·", "Comparison query ·", "Data versions ·"):
                assert caption in note
            assert view["comparison_query_id"] in note
            assert all(v in note for v in view["provenance"]["data_versions"] + view["provenance"]["open_findings"])
            if slide_text[0] == "Ranked hypotheses and unexplained share":
                assert "Possible explanation" in text
            shapes_text.append(text)
            notes.append(note)
    assert checked_charts == expected
    number_count = check_numbers("\n".join(shapes_text), view)
    known = {token.lstrip("+−-").replace(",", "") for token in SCALAR.findall(json.dumps(view, ensure_ascii=False) + " 0")}
    for note in notes:
        assert {t.lstrip("+−-").replace(",", "") for t in SCALAR.findall(note)} <= known
    return (shapes_text, notes, checked_charts, shape_details), number_count


def inspect_bundle(data):
    view = data["view"]
    check_svg(data["html"], view["charts"])
    pdf, pdf_count = check_pdf(data["pdf"], view)
    pptx, pptx_count = inspect_pptx(data["pptx"], view)
    waterfall = next(s for s in view["charts"] if s["type"] == "waterfall")
    amounts = [Fraction(x["exact"]) for x in waterfall["series"][0]["values"]]
    assert amounts[0] + sum(amounts[1:-1]) == amounts[-1]
    # Every plotted fact must resolve to that exact stored field and no fallback value.
    exact = {x["ref"]: x for x in view["exact_values"]}
    for chart in pptx[2]:
        for series in chart["series"]:
            for fact in series["values"]:
                if fact:
                    assert all(exact[fact["ref"]][key] == value for key, value in fact.items())
    return {
        "pdf_pages": len(pdf), "slides": len(pptx[0]), "charts": len(pptx[2]),
        "chart_facts": sum(bool(r["ref"]) for chart in pptx[2] for r in table_rows(chart)),
        "pdf_numbers_matched": pdf_count, "pptx_numbers_matched": pptx_count,
        "notes": len(pptx[1]), "alt_descriptions": len(pptx[3]),
    }


@pytest.mark.parametrize("kind", ["verified", "preliminary", "large-residual"])
def test_finished_files_match_and_repeat(tmp_path, kind):
    with TestClient(create_app(tmp_path / "state")) as client:
        record = source_record(client.app.state.engine, kind)
        data = bundle(client, record)
        view = data["view"]
        assert view["status"] == ("VERIFIED" if kind == "verified" else "PRELIMINARY")
        inspect_bundle(data)
        assert check_pdf(data["pdf"], view) == check_pdf(pdf_report(view), view)
        assert inspect_pptx(data["pptx"], view) == inspect_pptx(powerpoint(view), view)
        assert data["html"].decode() == dashboard(view)


def test_noise_pause_blocked_and_limit(tmp_path):
    with TestClient(create_app(tmp_path / "state")) as client:
        engine = client.app.state.engine
        waiting, _ = start(engine, CASES["noise"])
        waiting = step(engine, waiting)
        assert waiting["stage"] == "noise_pause"
        view = client.get(endpoint(waiting)).json()
        assert len(view["charts"]) == 5 and all("noise gate" in s["unavailable"] for s in view["charts"])

        blocked, _ = start(engine, CASES["currency_change"])
        assert client.get(endpoint(blocked) + "/pdf").status_code == 409
        assert client.get(endpoint(blocked) + "/pptx").status_code == 409
        response = client.get(endpoint(blocked) + "/pdf", params={"draft": True})
        assert response.status_code == 200
        assert all("BLOCKED DRAFT" in p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
        valid, _ = complete(engine, checks=True)
        changed = client.get(endpoint(valid), params={"chart_limit": 4}).json()
        assert all(len(spec["categories"]) <= 4 for spec in changed["charts"])
        assert any(s["type"] == "waterfall" and s["unavailable"] for s in changed["charts"])
        assert client.get(endpoint(valid), params={"chart_limit": 32}).status_code == 422


def test_segment_injection_and_chart_edges(tmp_path):
    with TestClient(create_app(tmp_path / "state")) as client:
        engine = client.app.state.engine
        record, _ = start(engine, CASES["new_lost"])
        record = via_quality(engine, record, continue_after_welch=True)
        steps = record["step_results"]
        name = "<script> नाम हिन्दी 😃🚀 & \"abc\" </script> " + "दीर्घनाम" * 13
        item = steps["decompose"]["segments"][0]
        item["key"][0] = name
        engine._put("investigation", record["project_id"], record, record["id"])
        data = bundle(client, record)
        view = data["view"]
        seg = next(s for s in view["charts"] if s["type"] == "segments")
        assert not seg["unavailable"]
        check_svg(data["html"], view["charts"])
        assert "दीर्घनाम" * 13 in seg["alt"]
        assert any(c["short"].endswith("…") for c in seg["categories"])
        assert {"new", "lost"} <= {c["role"] for c in seg["categories"]}
        assert b"<script>" not in data["html"] and b"&lt;script&gt;" in data["html"]
        text = "\n".join(p.extract_text() for p in PdfReader(BytesIO(data["pdf"])).pages)
        assert "नाम हिन्दी" in " ".join(text.split())
        assert "😃" in text and "🚀" in text
        tiny = deepcopy(seg)
        for fact in tiny["series"][0]["values"]:
            fact["exact"], fact["display"] = "-1/1000000", "−<0.01"
        art = bars(tiny)
        assert any(kind == "text" and args[2] == "−<0.01" for kind, args in art.elements)
        assert all(kind != "rect" or args[2] > 0 for kind, args in art.elements)
        assert next(s for s in view["charts"] if s["type"] == "hypotheses")["unavailable"]
        aggregate = next(c for c in view["sections"] if c["title"] == "Segment contributions")["cards"][0]
        new_or_lost = next(
            next(field["value"] for field in card["fields"] if field["label"] == "Segment reference")
            for card in next(s["cards"] for s in view["sections"] if s["title"] == "Segment contributions")
            if card.get("chart_role") in {"new", "lost"}
        )
        aggregate["chart_group"]["top"].remove(new_or_lost)
        aggregate["chart_group"]["others"].append(new_or_lost)
        assert next(s for s in build_charts(view) if s["type"] == "segments")["unavailable"]
    with pytest.raises(EngineError, match="PDF font coverage is missing"):
        font_for("\U0010ffff")


def test_waterfall_signed_intervals_and_sliver():
    def fact(value):
        return {"exact": value, "display": value}
    chart = {"type": "waterfall", "series": [{"values": list(map(fact, ("5", "-9", "1/1000000", "-3999999/1000000")))}]}
    assert waterfall_intervals(chart) == [
        (0, 5), (5, -4), (-4, Fraction(-3999999, 1000000)), (0, Fraction(-3999999, 1000000)),
    ]


def write_examples(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stats = {}
    for kind in ("verified", "preliminary", "large-residual"):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as state, TestClient(create_app(state)) as client:
            data = bundle(client, source_record(client.app.state.engine, kind))
            stats[kind] = inspect_bundle(data)
            for ext in ("pdf", "pptx", "html"):
                (directory / f"{kind}.{ext}").write_bytes(data[ext])
            (directory / f"{kind}.json").write_text(json.dumps(data["view"], ensure_ascii=False, indent=2), encoding="utf-8")
    (directory / "file-checks.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    return stats
