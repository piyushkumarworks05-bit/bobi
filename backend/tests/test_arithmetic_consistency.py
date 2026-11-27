from copy import deepcopy
from analyst_engine.ingestion import ingest_bytes, ImportOptions
from analyst_engine.checks import Context, check_arithmetic_consistency, run_checks


def test_fraction_discount_detects_disagreement_without_changes():
    raw = b"quantity,unit_price,discount,total\n2,50,0.1,90\n3,20,0,60\n4,10,0.5,20\n1,25,0,25\n2,50,0.1,900\n"
    t = ingest_bytes(raw, "synthetic.csv", ImportOptions(header=True)).tables[0]
    before = deepcopy(t)
    findings = check_arithmetic_consistency(Context(t))
    assert len(findings) == 1 and findings[0]["row_ids"] == ["r00000005"]
    assert findings[0]["evidence"]["candidates"][0]["mismatches"][0]["formula_total"] == "90.0"
    assert t == before
    assert "arithmetic_consistency" in {r["check"] for r in run_checks(t)["check_runs"]}


def test_percentage_discount_and_missing_cells_reported():
    raw = "qty,price,discount,amount\n" + "2,50,10,90\n" * 4 + "2,50,10,9\n2,,10,90\n"
    t = ingest_bytes(raw.encode(), "generic.csv", ImportOptions(header=True)).tables[0]
    evidence = check_arithmetic_consistency(Context(t))[0]["evidence"]["candidates"][0]
    assert evidence["discount_divisor"] == "100"
    assert evidence["excluded_row_ids"] == ["r00000006"]


def test_no_majority_does_not_invent_formula():
    t = ingest_bytes(
        b"qty,price,discount,total\n2,50,0,7\n3,50,0,8\n4,50,0,9\n",
        "generic.csv",
        ImportOptions(header=True),
    ).tables[0]
    assert check_arithmetic_consistency(Context(t)) == []


def test_clean_and_unrelated_tables_do_not_raise_arithmetic_findings():
    for raw in (
        b"qty,price,discount,total\n2,50,0,100\n3,50,0,150\n4,50,0,200\n",
        b"x,y\n1,2\n3,4\n",
    ):
        t = ingest_bytes(raw, "generic.csv", ImportOptions(header=True)).tables[0]
        assert check_arithmetic_consistency(Context(t)) == []


def test_arithmetic_answer_uses_existing_preview_approval(tmp_path):
    from analyst_engine.review import ReviewEngine

    e = ReviewEngine(tmp_path / "state")
    try:
        raw = b"quantity,unit_price,discount,total\n1,80,0.1,72\n2,81,0.1,145.8\n3,82,0.1,221.4\n4,83,0.1,298.8\n5,84,0.1,379\n"
        ds = e.ingest(raw, "generic.csv", ImportOptions(header=True))["datasets"][0]["dataset_id"]
        run = e.checks(ds)
        finding = next(f for f in run["findings"] if f["check"] == "arithmetic_consistency")
        before = deepcopy(e.read_table(ds).rows)
        answer = e.record_answer(
            ds,
            run["run_id"],
            finding["id"],
            "source_correction",
            "Reviewer",
            {
                "steps": [
                    {
                        "op": "set_value",
                        "column": "c0004",
                        "row_ids": finding["row_ids"],
                        "args": {"value": "378"},
                        "reason": "Source confirmed",
                    }
                ]
            },
        )
        assert answer["status"] == "pending_approval" and answer["proposal"]
        assert e.read_table(ds).rows == before
        e.decide(answer["proposal"]["proposal_id"], "apply", "Reviewer", confirmed=True)
        assert e.read_table(ds).rows[-1]["c0004"] == "378"
        assert e.original(ds)[0].read_bytes() == raw
    finally:
        e.close()
