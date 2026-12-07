import json

import pytest

from analyst_engine.errors import ClarificationRequired, EngineError
from analyst_engine.ingestion import ImportOptions, ingest_bytes


def ask(data, name="f.csv", **options):
    with pytest.raises(ClarificationRequired) as caught:
        ingest_bytes(data, name, ImportOptions(**options))
    return caught.value.details


def test_empty_and_header_only_files_are_refused_at_the_product_boundary(tmp_path):
    from analyst_engine.store import Engine

    engine = Engine(tmp_path)
    for data in (b"", b"\n\n  \n", b"a,b,c\n"):
        with pytest.raises(EngineError, match="no data rows"):
            engine.ingest(data, "e.csv", ImportOptions(header=True), require_rows=True)
    # the parser itself stays permissive so the core can reason about empty tables
    assert ingest_bytes(b"a,b\n", "e.csv", ImportOptions(header=True)).tables[0].rows == []
    engine.close()


def test_upload_route_refuses_empty_file(tmp_path):
    from fastapi.testclient import TestClient

    from analyst_engine.api import create_app

    with TestClient(create_app(str(tmp_path))) as client:
        response = client.post(
            "/api/import",
            headers={"X-Review-Intent": "local-review"},
            files={"file": ("e.csv", b"a,b\n")},
            data={"options": '{"header":true}'},
        )
        assert response.status_code == 422 and "no data rows" in response.json()["error"]


def test_latin1_file_offers_cp1252_with_preview():
    details = ask("id,name\n1,José\n".encode("latin-1"), header=True)
    assert details["question"] == "encoding"
    assert details["suggested_default"] == "cp1252"
    assert any("José" in line for line in details["previews"]["cp1252"])
    bundle = ingest_bytes(
        "id,name\n1,José\n".encode("latin-1"),
        "f.csv",
        ImportOptions(header=True, encoding="cp1252"),
    )
    assert bundle.tables[0].rows[0]["c0002"] == "José"


def test_binary_junk_is_not_offered_as_text():
    import os

    details = ask(os.urandom(4000) + b"\xff\xfe\x00", header=True)
    assert details["question"] == "encoding"


def test_uncertain_delimiter_suggests_best_candidate():
    data = b"Sales report\nGenerated 2026-01-05\n\nid,region,amount\n1,N,10\n2,S,20\n3,N,30\n"
    details = ask(data, header=True)
    assert details["question"] == "delimiter"
    assert details["suggestions"] == [",", ";", "\t", "|"]
    assert "," in details["previews"]


def test_semicolon_and_tab_files_are_detected():
    semi = ingest_bytes(
        b"id;name;amt\n1;A;1.234,50\n2;B;2,5\n", "s.csv", ImportOptions(header=True)
    )
    assert len(semi.tables[0].columns) == 3
    tab = ingest_bytes(b"id\tname\n1\tA\n2\tB\n", "t.tsv", ImportOptions(header=True))
    assert len(tab.tables[0].columns) == 2


def test_ragged_rows_are_never_padded_silently():
    details = ask(b"a,b,c\n1,2,3\n4,5\n6,7,8\n", header=True, delimiter=",")
    assert details["question"] == "ragged_records"


def test_quoted_newlines_and_bom_and_crlf():
    bundle = ingest_bytes(
        b'\xef\xbb\xbfid,note\r\n1,"line one\nline two"\r\n2,"say ""hi"""\r\n',
        "q.csv",
        ImportOptions(header=True),
    )
    notes = [r["c0002"] for r in bundle.tables[0].rows]
    assert notes == ["line one\nline two", 'say "hi"']


def test_utf16_with_bom():
    bundle = ingest_bytes(
        "id,name\n1,Café\n2,Zoë\n".encode("utf-16"), "u.csv", ImportOptions(header=True)
    )
    assert [r["c0002"] for r in bundle.tables[0].rows] == ["Café", "Zoë"]


def test_formula_like_cells_stay_inert_text():
    bundle = ingest_bytes(
        b"id,name\n1,=cmd|' /C calc'!A0\n2,+SUM(1)\n", "i.csv", ImportOptions(header=True)
    )
    assert bundle.tables[0].rows[0]["c0002"].startswith("=cmd")


def test_duplicate_and_blank_headers_survive():
    bundle = ingest_bytes(b"id,amount,amount,\n1,2,3,4\n", "d.csv", ImportOptions(header=True))
    table = bundle.tables[0]
    assert len({c["id"] for c in table.columns}) == 4  # every column stays addressable
    assert table.structural_flags  # the repeated and blank names are reported, not hidden


def test_nested_json_is_flattened():
    data = json.dumps([{"id": 1, "a": {"b": 2}}, {"id": 2, "a": {"b": 3}}]).encode()
    bundle = ingest_bytes(data, "n.json", ImportOptions(header=True))
    assert any("b" in (c["name"] or "") for c in bundle.tables[0].columns)
