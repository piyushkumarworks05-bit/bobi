import io

import duckdb
import pytest
import xlwt

from analyst_engine.errors import EngineError
from analyst_engine.ingestion import ImportOptions, Limits, ingest_bytes


def rows_of(bundle, table=0):
    t = bundle.tables[table]
    ids = [c["id"] for c in t.columns]
    return [[r[i] for i in ids] for r in t.rows]


def names_of(bundle, table=0):
    return [c["name"] for c in bundle.tables[table].columns]


# ---- JSONL -----------------------------------------------------------------------------
def test_jsonl_basic_blank_lines_and_source_rows():
    data = b'{"a":1,"b":"x"}\n\n{"a":2.50,"c":null}\n'
    bundle = ingest_bytes(data, "events.jsonl")
    assert names_of(bundle) == ["/a", "/b", "/c"]
    assert rows_of(bundle) == [["1", "x", None], ["2.50", None, None]]
    assert [r["_source_row"] for r in bundle.tables[0].rows] == ["line 1", "line 3"]


def test_jsonl_ndjson_extension_and_unicode():
    bundle = ingest_bytes('{"नाम":"कित्तू"}\n'.encode(), "x.ndjson")
    assert names_of(bundle) == ["/नाम"]
    assert rows_of(bundle) == [["कित्तू"]]


def test_jsonl_invalid_line_is_reported_not_skipped():
    with pytest.raises(EngineError, match="line 2"):
        ingest_bytes(b'{"a":1}\n{bad\n{"a":3}\n', "x.jsonl")


def test_jsonl_non_object_line_rejected():
    with pytest.raises(EngineError, match="not a JSON object"):
        ingest_bytes(b'{"a":1}\n[1,2]\n', "x.jsonl")


def test_jsonl_duplicate_key_and_row_limit():
    with pytest.raises(EngineError, match="Duplicate JSON key"):
        ingest_bytes(b'{"a":1,"a":2}\n', "x.jsonl")
    with pytest.raises(EngineError, match="Row limit"):
        ingest_bytes(b'{"a":1}\n{"a":2}\n{"a":3}\n', "x.jsonl", limits=Limits(max_rows=2))


# ---- legacy XLS ------------------------------------------------------------------------
def make_xls():
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Sales")
    for c, h in enumerate(["id", "amount", "when", "paid"]):
        ws.write(0, c, h)
    date_style = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    import datetime

    ws.write(1, 0, 1001)
    ws.write(1, 1, 12.5)
    ws.write(1, 2, datetime.datetime(2026, 3, 4), date_style)
    ws.write(1, 3, True)
    ws.write(2, 0, 1002)
    ws.write(2, 1, 7)
    ws.write(3, 0, "00123")
    other = wb.add_sheet("Second")
    other.write(0, 0, "k")
    other.write(1, 0, "v")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xls_values_dates_and_flag():
    bundle = ingest_bytes(make_xls(), "s.xls", ImportOptions(header=True, sheets=("Sales",)))
    assert names_of(bundle) == ["id", "amount", "when", "paid"]
    rows = rows_of(bundle)
    assert rows[0] == ["1001", "12.5", "2026-03-04T00:00:00", "True"]
    assert rows[1][:2] == ["1002", "7"]
    assert rows[2][0] == "00123"  # text keeps leading zeros
    codes = [f["code"] for f in bundle.tables[0].structural_flags]
    assert "xls_values_only" in codes


def test_xls_all_sheets_by_default_and_unknown_sheet():
    bundle = ingest_bytes(make_xls(), "s.xls", ImportOptions(header=True))
    assert [t.name for t in bundle.tables] == ["Sales", "Second"]
    with pytest.raises(EngineError, match="existing sheet"):
        ingest_bytes(make_xls(), "s.xls", ImportOptions(header=True, sheets=("Nope",)))


def test_xls_rejects_renamed_files_and_asks_for_header():
    with pytest.raises(EngineError, match="not a legacy"):
        ingest_bytes(b"a,b\n1,2\n", "fake.xls", ImportOptions(header=True))
    from analyst_engine.errors import ClarificationRequired

    with pytest.raises(ClarificationRequired):
        ingest_bytes(make_xls(), "s.xls", ImportOptions(sheets=("Sales",)))


def test_xls_dimension_limits():
    with pytest.raises(EngineError, match="exceed limits"):
        ingest_bytes(
            make_xls(),
            "s.xls",
            ImportOptions(header=True, sheets=("Sales",)),
            Limits(max_columns=2),
        )


# ---- Parquet ---------------------------------------------------------------------------
def make_parquet(tmp_path):
    path = tmp_path / "t.parquet"
    con = duckdb.connect()
    con.execute(
        "COPY (SELECT * FROM (VALUES (1, 'a', 12.50::DECIMAL(10,2), DATE '2026-01-02'),"
        " (2, NULL, NULL, NULL)) t(id, label, amount, day)) TO ? (FORMAT parquet)",
        [str(path)],
    )
    con.close()
    return path.read_bytes()


def test_parquet_exact_text_and_nulls(tmp_path):
    bundle = ingest_bytes(make_parquet(tmp_path), "t.parquet")
    assert names_of(bundle) == ["id", "label", "amount", "day"]
    assert rows_of(bundle) == [["1", "a", "12.50", "2026-01-02"], ["2", None, None, None]]
    assert [r["_source_row"] for r in bundle.tables[0].rows] == ["2", "3"]


def test_parquet_rejects_renamed_and_respects_limits(tmp_path):
    with pytest.raises(EngineError, match="not a Parquet"):
        ingest_bytes(b"a,b\n", "x.parquet")
    with pytest.raises(EngineError, match="Row limit"):
        ingest_bytes(make_parquet(tmp_path), "t.parquet", limits=Limits(max_rows=1))
    with pytest.raises(EngineError, match="Column limit"):
        ingest_bytes(make_parquet(tmp_path), "t.parquet", limits=Limits(max_columns=2))


# ---- limits ----------------------------------------------------------------------------
def test_limits_defaults_raised_and_env_override(monkeypatch):
    for name in ("MAX_BYTES", "MAX_ROWS", "MAX_COLUMNS", "MAX_EXPANDED_BYTES", "MAX_JSON_DEPTH"):
        monkeypatch.delenv("ANALYST_" + name, raising=False)
    base = Limits.from_env()
    assert base.max_rows == 500_000 and base.max_bytes == 100_000_000
    assert base.max_cells == 4_000_000
    monkeypatch.setenv("ANALYST_MAX_ROWS", "2_000_000")
    monkeypatch.setenv("ANALYST_MAX_BYTES", "5")
    limits = Limits.from_env()
    assert limits.max_rows == 2_000_000
    with pytest.raises(EngineError, match="upload size limit"):
        ingest_bytes(b"a,b\n1,2\n", "a.csv", ImportOptions(header=True))


def test_limits_env_rejects_garbage(monkeypatch):
    monkeypatch.setenv("ANALYST_MAX_ROWS", "lots")
    with pytest.raises(EngineError, match="whole number"):
        Limits.from_env()
    monkeypatch.setenv("ANALYST_MAX_ROWS", "0")
    with pytest.raises(EngineError, match="at least 1"):
        Limits.from_env()


def test_unsupported_extension_lists_formats():
    with pytest.raises(EngineError, match="Parquet"):
        ingest_bytes(b"x", "notes.docx")


def test_cell_limit_applies_to_csv_json_and_jsonl():
    with pytest.raises(EngineError, match="Cell limit"):
        ingest_bytes(
            b"a,b,c\n1,2,3\n4,5,6\n", "a.csv", ImportOptions(header=True), Limits(max_cells=5)
        )
    with pytest.raises(EngineError, match="Cell limit"):
        ingest_bytes(b'[{"a":1,"b":2},{"a":3,"b":4}]', "a.json", limits=Limits(max_cells=3))
    with pytest.raises(EngineError, match="Cell limit"):
        ingest_bytes(b'{"a":1,"b":2}\n{"a":3,"b":4}\n', "a.jsonl", limits=Limits(max_cells=3))
    ok = ingest_bytes(b"a,b\n1,2\n", "a.csv", ImportOptions(header=True), Limits(max_cells=2))
    assert len(ok.tables[0].rows) == 1
