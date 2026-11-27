import pytest

from analyst_engine.ingestion import ImportOptions, ingest_bytes, ingest_file
from analyst_engine.profiling import profile


def p(data):
    return profile(ingest_bytes(data, "x.csv", ImportOptions(header=True)).tables[0])


def test_every_column_and_duplicate_counts():
    report = p(b"id,amount\n001,12.50\n002,12.50\n002,12.50\n")
    assert report["row_count"] == 3
    assert len(report["columns"]) == 2
    assert report["duplicate_excess_rows"] == 1
    assert report["columns"][1]["duplicate_non_null_values"] == 2
    assert report["columns"][1]["numeric"]["sum"] == "37.50"
    assert "leading_zero_numbers" in {f["code"] for f in report["flags"]}


def test_exact_decimal_and_large_integer_stats():
    report = p(b"a,b\n0.1,9007199254740993\n0.2,9007199254740993\n")
    assert report["columns"][0]["numeric"]["sum"] == "0.3"
    assert report["columns"][1]["numeric"]["sum"] == "18014398509481986"


def test_null_vs_empty_string_vs_null_token():
    table = ingest_bytes(b'[{"a":null},{"a":""},{"a":"NULL"},{"a":"  "}]', "x.json").tables[0]
    col = profile(table)["columns"][0]
    assert col["null_count"] == col["blank_count"] == col["whitespace_only_count"] == 1
    assert col["distinct_non_null"] == 3


def test_dates_report_multiple_interpretations_without_conversion():
    report = p(b"date,value\n01/02/2026,1\n14/02/2026,2\n2026-02-15,3\n")
    flags = {f["code"]: f for f in report["flags"]}
    assert flags["ambiguous_dates"]["row_ids"] == ["r00000001"]
    assert flags["mixed_date_formats"]["count"] == 3
    assert report["columns"][0]["declared_type"] == "raw"


def test_mixed_types_totals_are_marked_partial():
    report = p(b"amount,label\n12,Success\nunknown, success \n3,SUCCESS\n")
    col = report["columns"][0]
    assert col["candidate_type"] == "mixed"
    assert col["numeric"]["sum"] == "15"
    assert col["numeric"]["excluded_non_numeric_count"] == 1
    assert "category_variants" in {f["code"] for f in report["flags"]}


def test_numeric_range_is_observed_without_changing_outlier_or_units():
    report = p(b"amount\n10\n12\n1497000\n50000\n")
    col = report["columns"][0]
    assert col["numeric"]["max"] == "1497000"
    assert col["numeric"]["sum"] == "1547022"
    assert col["numeric"]["business_meaning"] == "unconfirmed"
    assert report["row_count"] == 4


def test_empty_column_profile():
    report = p(b"a,b\n,\n,\n")
    assert report["columns"][0]["candidate_type"] == "unknown"
    assert report["columns"][0]["numeric"] is None


def test_profile_is_pure():
    table = ingest_bytes(b"a,b\n1, x \n1, x \n", "x.csv", ImportOptions(header=True)).tables[0]
    before = repr(table)
    assert profile(table) == profile(table)
    assert repr(table) == before


@pytest.mark.parametrize(
    "filename",
    ["ecommerce_orders_messy.csv", "fintech_transactions_messy.csv", "travel_bookings_messy.json"],
)
def test_supplied_bank_profiles_every_column(filename, external_bank):
    t = ingest_file(external_bank / filename, ImportOptions(header=True)).tables[0]
    report = profile(t)
    assert len(report["columns"]) == len(t.columns)
    assert report["stage"] == "preliminary_unverified"
    assert all(c["meaning"]["status"] == "unconfirmed" for c in report["columns"])


def test_supplied_ecommerce_profile_duplicate_count_against_key(external_bank):
    import json

    root = external_bank
    key = json.loads((root / "answer_key.json").read_text())["ecommerce_orders_messy.csv"]
    t = ingest_file(root / "ecommerce_orders_messy.csv", ImportOptions(header=True)).tables[0]
    r = profile(t)
    assert (
        r["duplicate_excess_rows"]
        == key["rows_in_file"] - key["rows_after_removing_exact_duplicates"]
    )
    assert {f["code"] for f in r["flags"]} >= {
        "ambiguous_dates",
        "mixed_date_formats",
        "blank_values",
    }


def test_excessive_decimal_exponents_are_reported_as_text_not_crashes():
    r = p(b"a\n1e999999999999999999999999999999999999\n")
    assert r["columns"][0]["numeric"] is None
    assert r["columns"][0]["candidate_type"] == "text"
    assert r["flags"][0]["code"] == "unsupported_numeric_range"


def test_invalid_dates_are_visible_without_repair():
    r = p(b"date\n31/02/2026\n2026-13-01\n")
    f = next(f for f in r["flags"] if f["code"] == "invalid_date_looking_values")
    assert f["row_ids"] == ["r00000001", "r00000002"]
    assert r["columns"][0]["lexical_min"] == "2026-13-01"
