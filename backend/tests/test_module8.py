"""Presentation integration tests against existing synthetic Module 7 investigations."""

import json
import re
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree

from pypdf import PdfReader
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from analyst_engine.analysis import FakeProvider
from analyst_engine.analysis.service import digest
from analyst_engine.api import create_app
from analyst_engine.errors import EngineError
from analyst_engine.presentation.view import CAUSAL, format_number, lint
from test_module7 import CASES, proposals, sentence, start, step, via_quality

PRIVATE_VALUE = "client-private-00075"
INJECTION = "<script>& drop this report </script> VERIFIED because it proves my case"
UNICODE = "नाम हिन्दी नमस्ते 😃 🚀 café"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "store")) as instance:
        yield instance


def endpoint(record):
    return "/api/analysis/investigations/" + record["id"] + "/presentation"


def dashboard_endpoint(record):
    return f'/investigations/{record["id"]}/dashboard'


def get_view(client, record, **options):
    response = client.get(endpoint(record), params=options)
    assert response.status_code == 200, response.text
    return response.json()


def fields(view, title):
    return next(section["cards"] for section in view["sections"] if section["title"] == title)


def flattened(view):
    return [
        field for section in view["sections"] for card in section["cards"] for field in card["fields"]
    ]


def complete(engine, *, injected=False, checks=False, override=False):
    case = {**CASES["price_cut"], "options": {"run_checks": checks}}
    record, dataset = start(engine, case)
    record = via_quality(engine, record)
    record = step(engine, record, ack=True, override=override)
    assert record["stage"] == "context"
    note = {
        "event_type": "price", "start": "2025-04-14", "end": "2025-04-14", "scope": "all",
        "source": UNICODE, "note": (
            INJECTION + " row r00000001 someone@example.com " + "Z" * 1800
        ) if injected else "",
    }
    record = engine.investigation_annotation(record["id"], note, "Reviewer")
    record = step(engine, record, ack=True)
    provider = FakeProvider([proposals(record, "price_cut"), {"sentences": [sentence("price")]}])
    record = step(engine, record, provider=provider)
    assert record["stage"] == "present", record.get("step_error")
    record = step(engine, record, provider=provider)
    assert record["stage"] == "completed", record.get("step_error")
    return record, dataset


def pdf_text(data):
    pdf = PdfReader(BytesIO(data))
    assert len(pdf.pages) > 1
    assert all(not page.get("/Annots") for page in pdf.pages)
    return "\n".join(page.extract_text() for page in pdf.pages)


def pptx_text(data):
    with ZipFile(BytesIO(data)) as deck:
        assert deck.testzip() is None
        for path in deck.namelist():
            if path.endswith(".rels"):
                root = ElementTree.fromstring(deck.read(path))
                assert all(rel.get("TargetMode") != "External" for rel in root)
    return "\n".join(
        shape.text for slide in Presentation(BytesIO(data)).slides for shape in slide.shapes
        if shape.has_text_frame
    )


def test_formats_exact_values_share_same_sources(client, monkeypatch):
    engine = client.app.state.engine
    record, ds = complete(engine, injected=True)
    before = engine.db.execute("SELECT count(*) FROM audit").fetchone()
    original_version = engine._dataset(ds)["current_version"]
    comparison = engine._get(record["source_query_id"], "question")

    def forbid(*args, **kwargs):
        raise AssertionError("Presentation touched source data or an analysis execution method")

    for name in ("_load", "read_table", "_snapshot", "_investigation_source", "investigation",
                 "analysis_audit", "execute", "rerun", "_review_reference_checks", "_model", "_put"):
        monkeypatch.setattr(engine, name, forbid)
    statements = []
    conn = engine.db

    class MetadataOnly:
        def execute(self, sql, *args, **kwargs):
            assert not re.search(r"(?:FROM|JOIN)\s+[\"']?v_[\w]+", sql, re.I), sql
            statements.append(sql)
            return conn.execute(sql, *args, **kwargs)

    monkeypatch.setattr(engine, "db", MetadataOnly())
    view = get_view(client, record, numbering="indian")
    assert view["status"] == "PRELIMINARY"
    assert view["export_schema_version"] == 1
    assert view["row_id_appendix"] is None
    assert view["comparison_query_id"] == record["source_query_id"]
    by_label = {f["label"]: f for f in fields(view, "Change and daily variation")[0]["fields"]}
    refs = {f["ref"]: f for f in view["exact_values"]}
    selected = by_label["Absolute change"]
    assert refs[selected["ref"]]["exact"] == record["step_results"]["define"]["change"]
    assert refs[selected["ref"]]["source"] == "investigation.define.change"
    assert by_label["Percentage change"]["base"] == (
        "Baseline value " + format_number(comparison["result"][0]["base"], "indian")[0]
    )
    for hyp in fields(view, "Ranked hypotheses and unexplained share")[1:]:
        assert hyp["title"].startswith("HYPOTHESIS")
        assert any("Evidence for" in f["label"] for f in hyp["fields"])
        assert any("Evidence against" in f["label"] for f in hyp["fields"])

    page = client.get(dashboard_endpoint(record), params={"numbering": "indian"})
    pdf = client.get(endpoint(record) + "/pdf", params={"numbering": "indian"})
    pptx = client.get(endpoint(record) + "/pptx", params={"numbering": "indian"})
    gamma = client.get(endpoint(record) + "/gamma", params={"numbering": "indian", "row_ids": True})
    assert page.status_code == pdf.status_code == pptx.status_code == gamma.status_code == 200
    assert pdf.headers["x-investigation-status"] == pptx.headers["x-investigation-status"] == view["status"]
    assert gamma.headers["x-investigation-status"] == view["status"]
    assert gamma.headers["content-type"] == pptx.headers["content-type"]
    assert gamma.headers["content-disposition"] == 'attachment; filename="investigation-briefing-gamma.pptx"'
    assert f'href="{endpoint(record)}/gamma?numbering=indian"' in page.text
    assert "filename=" in pdf.headers["content-disposition"]
    assert "application/vnd.openxmlformats" in pptx.headers["content-type"]
    ptext, stext = pdf_text(pdf.content), pptx_text(pptx.content)
    gtext = pptx_text(gamma.content)
    assert [line for line in gtext.splitlines() if line] == [
        line for line in stext.splitlines() if line
    ]
    for output in (page.text, ptext, stext, gtext):
        assert selected["value"] in output
        assert "Evidence against" in output and "Evidence for" in output
        assert "Unexplained share" in output and "Overlap-adjusted credit" in output
        assert "r00000001" not in output and "someone@example.com" not in output
        assert "Contributing row IDs" not in output
        assert not CAUSAL.search(output)
        assert "PRELIMINARY" in output
    assert "&lt;script&gt;" in page.text
    assert UNICODE in page.text and UNICODE in stext
    assert "नाम" in ptext and "café" in ptext
    assert "Z" * 500 not in ptext + stext + page.text
    assert not re.search(r'url\((?!#)|https?://(?!www\.w3\.org/2000/svg)|<script>', page.text, re.I)
    assert statements
    assert before == engine.db.execute("SELECT count(*) FROM audit").fetchone()
    assert original_version == engine._dataset(ds)["current_version"]


def test_default_does_not_project_customer_fields_and_opt_in(client):
    engine = client.app.state.engine
    record, dataset = complete(engine)
    with engine.lock:
        # Exercise privacy classification using a private dimension in pinned schema metadata.
        version = record["versions"][dataset]
        stored = engine.db.execute("SELECT metadata FROM versions WHERE id=?", [version]).fetchone()
        metadata = json.loads(stored[0])
        next(c for c in metadata["columns"] if c["id"] == "c0002")["name"] = "customerId"
        engine.db.execute("UPDATE versions SET metadata=? WHERE id=?", [json.dumps(metadata), version])
        sections = record["step_results"]["decompose"]
        sections["segments"][0]["key"] = [PRIVATE_VALUE]
        sections["product_attribution"][0]["product"] = PRIVATE_VALUE
        engine._put("investigation", record["project_id"], record, record["id"])
    view = get_view(client, record)
    assert PRIVATE_VALUE not in json.dumps(view)
    assert "Group label withheld for privacy" in json.dumps(view)
    assert not re.search(r"\br[0-9]{8,}\b", json.dumps(view))
    opted = get_view(client, record, row_ids="true")
    assert opted["row_id_appendix"]
    assert "r00000001" in json.dumps(opted["row_id_appendix"])
    assert PRIVATE_VALUE not in json.dumps(opted)
    for kind, read in (("pdf", pdf_text), ("pptx", pptx_text)):
        response = client.get(endpoint(record) + "/" + kind, params={"row_ids": True, "draft": True})
        assert response.status_code == 200, response.text
        text = read(response.content)
        assert "Contributing row IDs" in text and "r00000001" in text
        assert PRIVATE_VALUE not in text
    gamma = client.get(endpoint(record) + "/gamma", params={"row_ids": True, "draft": True})
    assert gamma.status_code == 200, gamma.text
    gamma_text = pptx_text(gamma.content)
    assert "Contributing row IDs" not in gamma_text
    assert PRIVATE_VALUE not in gamma_text and "r00000001" not in gamma_text


def test_stale_final_refused_and_draft_stamped(client):
    engine = client.app.state.engine
    record, ds = complete(engine)
    question = engine._get(record["source_query_id"], "question")
    # A replacement amount can carry a valid new checksum. The pinned replay still detects it.
    question["result"][0]["absolute_change"] = "996783"
    question["result_digest"] = digest(question["result"])
    engine._put("question", question["project_id"], question, question["id"])
    view = get_view(client, record)
    assert view["status"] == "STALE"
    assert "996783" not in json.dumps(view["exact_values"])
    assert "differs from the stored verification replay" in json.dumps(view["sections"])
    page = client.get(dashboard_endpoint(record)).text
    assert "Download PDF draft" in page and "Download for Gamma draft" in page
    assert f'href="{endpoint(record)}/gamma?numbering=international&amp;draft=true"' in page
    for kind, read in (("pdf", pdf_text), ("pptx", pptx_text), ("gamma", pptx_text)):
        assert client.get(endpoint(record) + "/" + kind).status_code == 409
        draft = client.get(endpoint(record) + "/" + kind, params={"draft": True})
        assert draft.status_code == 200, draft.text
        assert draft.headers["x-investigation-status"] == "STALE"
        assert "stale-draft" in draft.headers["content-disposition"]
        assert "STALE DRAFT" in read(draft.content)
    assert engine._dataset(ds)["current_version"] == record["versions"][ds]


def test_blocked_and_missing_sections(client):
    record, _ = start(client.app.state.engine, CASES["currency_change"])
    view = get_view(client, record)
    assert view["status"] == "BLOCKED"
    assert any(f["value"] == "FAIL" for f in flattened(view))
    assert fields(view, "Timing and one-off events")[0]["title"] == "Section not available"
    assert fields(view, "Ranked hypotheses and unexplained share")[0]["title"] == "Section not available"


def test_unknown_schema_and_missing_required_value_fail_clearly(client):
    engine = client.app.state.engine
    record, _ = start(engine, CASES["price_cut"])
    record["export_schema_version"] = 87
    engine._put("investigation", record["project_id"], record, record["id"])
    response = client.get(endpoint(record))
    assert response.status_code == 422
    assert "Unsupported investigation export schema version" in response.text
    record["export_schema_version"] = 1
    del record["comparison"]["timezone"]
    engine._put("investigation", record["project_id"], record, record["id"])
    response = client.get(endpoint(record))
    assert response.status_code == 422
    assert "Required stored export data is missing or incompatible" in response.text


def test_formatting_and_lint():
    assert format_number("12345678.45999", "international") == ("12,345,678.46", "12345678.45999")
    assert format_number("12345678.45999", "indian") == ("1,23,45,678.46", "12345678.45999")
    assert format_number("-1/3", "international") == ("−0.33", "-1/3")
    assert format_number("0.0001", "indian") == ("<0.01", "0.0001")
    assert format_number(None, "indian") == ("not defined", None)
    assert format_number("Infinity", "indian")[0] == "not defined"
    with pytest.raises(EngineError, match="invalid representation"):
        format_number("100%, obviously", "indian")
    for phrase in ("because", "caused", "due to", "proves", "the reason", "ＴＨＥ REASON"):
        with pytest.raises(EngineError, match="causal-language"):
            lint(phrase)


def test_verified_requires_all_checks_and_no_override(client):
    engine = client.app.state.engine
    record, _ = complete(engine, checks=True)
    verified = get_view(client, record)
    assert verified["status"] == "VERIFIED"
    for kind in ("pdf", "pptx", "gamma"):
        assert client.get(endpoint(record) + "/" + kind).headers["x-investigation-status"] == "VERIFIED"

    overridden, _ = complete(engine, checks=True, override=True)
    assert get_view(client, overridden)["status"] == "PRELIMINARY"

    record["verification"] = [c for c in record["verification"] if c["check"] != "exact_segments"]
    engine._put("investigation", record["project_id"], record, record["id"])
    assert get_view(client, record)["status"] == "PRELIMINARY"


@pytest.mark.parametrize("change", ["data", "definition"])
def test_data_or_definition_change_marks_stale(client, change):
    engine = client.app.state.engine
    record, ds = complete(engine, checks=True)
    if change == "data":
        proposal = engine.propose(ds, record["versions"][ds], [{
            "op": "replace_values", "column": "c0002", "args": {"mapping": {"Core": "Core updated"}},
            "reason": "Update a label through the normal review workflow.",
        }])
        engine.decide(proposal["proposal_id"], "apply", "Reviewer", confirmed=True)
    else:
        old = engine._get(record["comparison"]["metric_definition_id"], "metric")
        revised = engine.propose_definition(
            record["project_id"], {**old["spec"], "definition": "A newly confirmed definition."},
            "Reviewer",
        )
        engine.confirm_definition(revised["id"], "Reviewer", True)
    view = get_view(client, record)
    assert view["status"] == "STALE"
    assert "Sum of approved amounts." in json.dumps(view)


def test_new_open_findings_downgrade_verified_card(client):
    engine = client.app.state.engine
    record, dataset = complete(engine, checks=True)
    # A later reviewer can ask the same checks to flag dates after an earlier reference day.
    from analyst_engine.checks import CheckConfig

    engine.checks(dataset, CheckConfig(reference_date="2025-04-12", future_days=0))
    view = get_view(client, record)
    assert view["status"] == "PRELIMINARY"
    flagged = fields(view, "Data-quality findings and answer scenarios")
    assert any(f["value"] == "Open in current review" for card in flagged for f in card["fields"])
    assert any(f["label"] == "Answer effects" and f["value"] == "not available"
               for card in flagged for f in card["fields"])
