"""A data row used as the header, or rows silently skipped above it, must be visible."""

import io
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from analyst_engine.api import create_app
from analyst_engine.ingestion import ImportOptions, ingest_bytes

ROWS = [
    "T00230,U032,2026-03-20T21:56:00Z,deposit,5000,success,",
    "T00002,U018,2026-03-25T08:07:00Z,deposit,50,success,",
    "T00064,U001,2026-03-14T06:03:00Z,auto_save,100,failed,",
    "T00192,U056,2026-03-02T05:33:00Z,auto_save,50,success,",
    "T00190,U042,2026-03-27T13:32:00Z,auto_save,1000,success,",
    "T00093,U024,2026-03-25T15:27:00Z,deposit,2000,success,",
    "T00117,U011,2026-03-09T10:01:00Z,withdrawal,500,success,",
    "T00118,U013,2026-03-10T11:11:00Z,deposit,200,pending,",
]
HEADER = "txn_id,user_id,timestamp_utc,type,amount,status,ref_txn_id"
CSV = (HEADER + "\n" + "\n".join(ROWS) + "\n").encode()


def table(data, **kwargs):
    return ingest_bytes(data, "t.csv", ImportOptions(header=True, **kwargs)).tables[0]


def codes(t):
    return {f["code"] for f in t.structural_flags}


def test_real_header_raises_no_header_or_skip_flags():
    t = table(CSV)
    assert "header_looks_like_data" not in codes(t)
    assert "leading_rows_skipped" not in codes(t)
    assert len(t.rows) == len(ROWS)


def test_data_row_selected_as_header_is_flagged():
    # first selected row 6 makes "T00190,U042,..." the header, as seen in the pilot screenshots
    t = table(CSV, header_row=6)
    assert "header_looks_like_data" in codes(t)
    flag = next(f for f in t.structural_flags if f["code"] == "header_looks_like_data")
    assert "U042" in flag["values"] or "T00190" in flag["values"]


def test_skipped_leading_rows_are_reported_with_the_count():
    t = table(CSV, header_row=6)
    flag = next(f for f in t.structural_flags if f["code"] == "leading_rows_skipped")
    assert flag["skipped_rows"] == 5


def test_title_rows_above_a_real_header_only_report_the_skip():
    data = ("Monthly export\nGenerated 2026-03-31\n" + HEADER + "\n" + "\n".join(ROWS) + "\n").encode()
    t = table(data, header_row=3, delimiter=",")
    assert "header_looks_like_data" not in codes(t)
    assert next(f for f in t.structural_flags if f["code"] == "leading_rows_skipped")["skipped_rows"] == 2


def test_import_is_not_blocked_or_altered_by_the_flag():
    t = table(CSV, header_row=6)
    assert len(t.rows) == 3  # rows below the chosen header are unchanged; nothing is dropped silently


def test_no_header_keeps_first_selected_record_and_only_reports_skip():
    t = ingest_bytes(CSV, "t.csv", ImportOptions(header=False, header_row=6)).tables[0]
    assert "header_looks_like_data" not in codes(t)
    assert "leading_rows_skipped" in codes(t)
    assert len(t.rows) == 4
    assert t.rows[0]["c0001"] == "T00190"
    assert t.rows[0]["_source_row"] == "6"


def test_too_few_rows_do_not_claim_header_evidence():
    t = table(b"A001,100\nA002,200\nA003,300\n")
    assert "header_looks_like_data" not in codes(t)
    assert len(t.rows) == 2


def test_one_suspicious_column_does_not_trigger_dataset_warning():
    t = table(b"A001,label\nA002,first\nA003,second\nA004,third\n")
    assert "header_looks_like_data" not in codes(t)


@pytest.mark.parametrize("header_row,expected_warning", [(1, False), (6, True)])
def test_excel_header_checks_preserve_cell_values_and_source_rows(header_row, expected_warning):
    workbook = Workbook()
    sheet = workbook.active
    for line in [HEADER, *ROWS]:
        sheet.append(line.split(","))
    buffer = io.BytesIO()
    workbook.save(buffer)
    t = ingest_bytes(
        buffer.getvalue(), "sheet.xlsx", ImportOptions(header=True, header_row=header_row)
    ).tables[0]
    assert ("header_looks_like_data" in codes(t)) is expected_warning
    assert ("leading_rows_skipped" in codes(t)) is expected_warning
    assert len(t.rows) == len(ROWS) + 1 - header_row
    assert t.rows[0]["_source_row"] == str(header_row + 1)
    assert t.rows[0]["c0001"] == ROWS[header_row - 1].split(",")[0]


def test_profile_exposes_warnings_without_changing_original_or_creating_cleaned_version(tmp_path):
    with TestClient(create_app(tmp_path / "data")) as client:
        response = client.post(
            "/api/import",
            headers={"X-Review-Intent": "local-review"},
            files={"file": ("source.csv", CSV, "text/csv")},
            data={"options": json.dumps({"header": True, "header_row": 6})},
        )
        assert response.status_code == 200
        dataset = response.json()["datasets"][0]
        did = dataset["dataset_id"]
        report = client.get(f"/api/datasets/{did}/profile").json()
        assert {f["code"] for f in report["flags"]} >= {
            "header_looks_like_data", "leading_rows_skipped"
        }
        assert report["version_id"] == dataset["version_id"]
        assert report["row_count"] == 3
        rows = client.get(f"/api/datasets/{did}/rows").json()["rows"]
        assert [r["c0001"] for r in rows] == [line.split(",")[0] for line in ROWS[5:]]
        assert [r["_row_id"] for r in rows] == ["r00000001", "r00000002", "r00000003"]
        assert client.get(f"/api/datasets/{did}/original").content == CSV
        assert len(client.get(f"/api/datasets/{did}/audit").json()) == 1
