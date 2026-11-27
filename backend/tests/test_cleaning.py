import json
from decimal import Decimal

import pytest

from analyst_engine.cleaning import preview_steps
from analyst_engine.errors import Conflict, EngineError
from analyst_engine.ingestion import ImportOptions, ingest_bytes
from analyst_engine.store import Engine


@pytest.fixture
def engine(tmp_path):
    e = Engine(tmp_path / "db")
    yield e
    e.close()


def import_csv(
    engine,
    data=b"id,amount,status,date\n001,0.1, Success ,01/02/2026\n002,0.2,SUCCESS,2026-02-03\n",
):
    return engine.ingest(data, "data.csv", ImportOptions(header=True))["datasets"][0]


def step(op, col=None, args=None, ids=None, reason="User confirms this interpretation"):
    s = {"op": op, "reason": reason, "args": args or {}}
    if col is not None:
        s["column"] = col
    if ids is not None:
        s["row_ids"] = ids
    return s


def approve(engine, ds, steps):
    version = engine.report(ds)["version_id"]
    proposal = engine.propose(ds, version, steps)
    engine.decide(proposal["proposal_id"], "apply", "Test reviewer", confirmed=True)
    return proposal


def test_preview_is_read_only_and_unconfirmed_commit_is_blocked(engine):
    ds = import_csv(engine)
    preview = engine.propose(ds["dataset_id"], ds["version_id"], [step("trim", "c0003")])
    assert preview["steps"][0]["rows_affected"] == 1
    assert engine.read_table(ds["dataset_id"]).rows[0]["c0003"] == " Success "
    assert len(engine.history(ds["dataset_id"])) == 1
    with pytest.raises(EngineError):
        engine.decide(preview["proposal_id"], "apply", "Reviewer")
    assert engine.report(ds["dataset_id"])["version_id"] == ds["version_id"]


def test_each_step_has_before_after_exact_changes_and_reason(engine):
    ds = import_csv(engine)["dataset_id"]
    preview = approve(
        engine,
        ds,
        [
            step("trim", "c0003"),
            step("casefold", "c0003"),
            step("scale", "c0002", {"factor": "100"}),
        ],
    )
    assert len(preview["steps"]) == 3
    assert preview["before"]["columns"]["c0002"]["numeric"]["sum"] == "0.3"
    assert preview["after"]["columns"]["c0002"]["numeric"]["sum"] == "30.0"
    for item in preview["steps"]:
        assert item["step"]["reason"]
        assert item["before"]["row_count"] == item["after"]["row_count"] == 2
    change = preview["steps"][0]["changes"][0]
    assert change == {
        "row_id": "r00000001",
        "source_row": "2",
        "column_id": "c0003",
        "kind": "cell",
        "before": " Success ",
        "after": "Success",
    }
    assert engine.history(ds)[-1]["details"]["steps"] == preview["steps"]


def test_originals_and_old_versions_survive_cleaning(engine):
    data = b"id,value\n001,  a  \n"
    ds = import_csv(engine, data)
    approve(engine, ds["dataset_id"], [step("trim", "c0002")])
    assert engine.original(ds["dataset_id"])[0].read_bytes() == data
    assert engine.read_table(ds["dataset_id"], ds["version_id"]).rows[0]["c0002"] == "  a  "
    assert engine.read_table(ds["dataset_id"]).rows[0]["c0002"] == "a"


def test_restore_creates_a_new_audited_version(engine):
    ds = import_csv(engine)
    approve(engine, ds["dataset_id"], [step("trim", "c0003")])
    current = engine.report(ds["dataset_id"])["version_id"]
    restored = engine.restore(
        ds["dataset_id"], ds["version_id"], current, "Senior", "Undo trim", confirmed=True
    )
    assert restored["version_id"] not in (current, ds["version_id"])
    assert engine.read_table(ds["dataset_id"]).rows[0]["c0003"] == " Success "
    assert engine.read_table(ds["dataset_id"], current).rows[0]["c0003"] == "Success"
    assert engine.history(ds["dataset_id"])[-1]["event"] == "restore"


def test_stale_and_double_approval_fail(engine):
    ds = import_csv(engine)
    a = engine.propose(ds["dataset_id"], ds["version_id"], [step("trim", "c0003")])
    b = engine.propose(ds["dataset_id"], ds["version_id"], [step("casefold", "c0003")])
    engine.decide(a["proposal_id"], "apply", "A", confirmed=True)
    with pytest.raises(Conflict):
        engine.decide(a["proposal_id"], "apply", "A", confirmed=True)
    with pytest.raises(Conflict):
        engine.decide(b["proposal_id"], "apply", "B", confirmed=True)
    with pytest.raises(Conflict):
        engine.propose(ds["dataset_id"], ds["version_id"], [step("trim", "c0003")])


def test_pending_senior_and_rejection_do_not_mutate(engine):
    ds = import_csv(engine)
    p = engine.propose(ds["dataset_id"], ds["version_id"], [step("trim", "c0003")])
    engine.decide(p["proposal_id"], "pending_senior", "Junior")
    assert engine.proposal(p["proposal_id"])["state"] == "pending_senior"
    assert engine.report(ds["dataset_id"])["version_id"] == ds["version_id"]
    engine.decide(p["proposal_id"], "reject", "Senior")
    assert engine.proposal(p["proposal_id"])["state"] == "reject"
    assert engine.read_table(ds["dataset_id"]).rows[0]["c0003"] == " Success "


def test_dedup_and_drop_exact_selected_rows_are_logged(engine):
    ds = import_csv(engine, b"id,amount\n001,10\n001,10\n002,10\n")["dataset_id"]
    p = approve(engine, ds, [step("deduplicate", args={"columns": ["c0001", "c0002"]})])
    assert p["before"]["row_count"] == 3 and p["after"]["row_count"] == 2
    assert p["steps"][0]["changes"][0]["row_id"] == "r00000002"
    assert p["steps"][0]["changes"][0]["before"]["c0001"] == "001"
    approve(engine, ds, [step("drop_rows", ids=["r00000003"])])
    assert engine.rows(ds)["total"] == 1


def test_subset_and_empty_selection_do_not_touch_other_rows(engine):
    ds = import_csv(engine)["dataset_id"]
    approve(
        engine,
        ds,
        [
            step("set_value", "c0002", {"value": "100"}, ids=["r00000001"]),
            step("drop_rows", ids=[]),
        ],
    )
    assert [r["c0002"] for r in engine.read_table(ds).rows] == ["100", "0.2"]


def test_missing_tokens_are_explicit(engine):
    ds = engine.ingest(b'[{"x":null},{"x":""},{"x":"NA"},{"x":"NULL"}]', "x.json")["datasets"][0][
        "dataset_id"
    ]
    approve(engine, ds, [step("fill_missing", "c0001", {"tokens": [None, ""], "value": "0"})])
    assert [r["c0001"] for r in engine.read_table(ds).rows] == ["0", "0", "NA", "NULL"]


def test_dates_parse_only_after_answer_and_invalid_dates_abort_whole_plan(engine):
    ds = import_csv(engine)
    approve(
        engine,
        ds["dataset_id"],
        [step("parse_date", "c0004", {"formats": ["%d/%m/%Y", "%Y-%m-%d"]})],
    )
    assert engine.read_table(ds["dataset_id"]).rows[0]["c0004"] == "2026-02-01"
    assert engine.read_table(ds["dataset_id"], ds["version_id"]).rows[0]["c0004"] == "01/02/2026"
    ds2 = import_csv(engine, b"a,date\n  x,31/02/2026\n")["dataset_id"]
    version = engine.report(ds2)["version_id"]
    with pytest.raises(EngineError):
        engine.propose(
            ds2,
            version,
            [step("trim", "c0001"), step("parse_date", "c0002", {"formats": ["%d/%m/%Y"]})],
        )
    assert engine.read_table(ds2).rows[0]["c0001"] == "  x"
    assert len(engine.history(ds2)) == 1


def test_ambiguous_approved_format_list_still_fails_closed(engine):
    ds = import_csv(engine)
    with pytest.raises(EngineError):
        engine.propose(
            ds["dataset_id"],
            ds["version_id"],
            [step("parse_date", "c0004", {"formats": ["%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d"]})],
        )


@pytest.mark.parametrize(
    "bad",
    [
        {"op": "trim", "column": "c0001", "reason": ""},
        {"op": "execute", "reason": "run this"},
        {"op": "trim", "column": "name", "reason": "unknown ID"},
        {"op": "drop_rows", "reason": "unknown row", "row_ids": ["no"]},
        {"op": "set_value", "column": "c0001", "args": {"value": 0.1}, "reason": "float"},
        {"op": "scale", "column": "c0002", "args": {"factor": "NaN"}, "reason": "bad scale"},
    ],
)
def test_invalid_operations_cannot_mutate(engine, bad):
    ds = import_csv(engine)
    with pytest.raises(EngineError):
        engine.propose(ds["dataset_id"], ds["version_id"], [bad])
    assert engine.report(ds["dataset_id"])["version_id"] == ds["version_id"]


def test_rename_and_explicit_category_mapping(engine):
    ds = import_csv(engine, b"city,amount\nBombay,1\nMumbai,2\n")["dataset_id"]
    p = approve(
        engine,
        ds,
        [
            step("replace_values", "c0001", {"mapping": {"Bombay": "Mumbai"}}),
            step("rename", "c0001", {"name": "city_confirmed"}),
        ],
    )
    assert engine.read_table(ds).columns[0]["name"] == "city_confirmed"
    assert p["steps"][1]["rows_affected"] == 0
    assert p["steps"][1]["columns_changed"] == ["c0001"]


def test_persistence_across_restart(tmp_path):
    directory = tmp_path / "db"
    e = Engine(directory)
    ds = import_csv(e)
    p = e.propose(ds["dataset_id"], ds["version_id"], [step("trim", "c0003")])
    e.close()
    e = Engine(directory)
    try:
        e.decide(p["proposal_id"], "apply", "Reviewer", confirmed=True)
        assert len(e.history(ds["dataset_id"])) == 2
        assert e.original(ds["dataset_id"])[0].is_file()
    finally:
        e.close()


def test_transaction_failure_rolls_back_snapshot_pointer_and_audit(engine, monkeypatch):
    ds = import_csv(engine)
    p = engine.propose(ds["dataset_id"], ds["version_id"], [step("trim", "c0003")])

    def fail(*args):
        raise RuntimeError("simulated storage failure")

    monkeypatch.setattr(engine, "_event", fail)
    with pytest.raises(RuntimeError):
        engine.decide(p["proposal_id"], "apply", "Reviewer", confirmed=True)
    assert engine.report(ds["dataset_id"])["version_id"] == ds["version_id"]
    assert engine.proposal(p["proposal_id"])["state"] == "pending"
    assert engine.db.execute("SELECT count(*) FROM versions").fetchone()[0] == 1


def test_cross_dataset_versions_and_unknown_row_ids_are_rejected(engine):
    a, b = import_csv(engine), import_csv(engine)
    with pytest.raises(EngineError):
        engine.read_table(a["dataset_id"], b["version_id"])
    with pytest.raises(EngineError):
        engine.rows(a["dataset_id"], row_ids=["missing"])


def test_decimal_precision_does_not_depend_on_default_context():
    t = ingest_bytes(
        b"a\n99999999999999999999999999999.99\n0.01\n", "x.csv", ImportOptions(header=True)
    ).tables[0]
    _, p = preview_steps(t, [step("scale", "c0001", {"factor": "0.01"})])
    assert p["after"]["columns"]["c0001"]["numeric"]["sum"] == "1000000000000000000000000000.0000"


@pytest.mark.parametrize("keep_future", [False, True])
def test_ecommerce_grader_after_explicit_reviewer_answers(engine, keep_future, external_bank):
    root = external_bank
    name = "ecommerce_orders_messy.csv"
    key = json.loads((root / "answer_key.json").read_text())[name]
    data = (root / name).read_bytes()
    ds = engine.ingest(data, name, ImportOptions(header=True))["datasets"][0]["dataset_id"]
    t = engine.read_table(ds)
    c = {col["name"]: col["id"] for col in t.columns}
    # These are simulated reviewer answers, not rules in production code.
    approve(
        engine,
        ds,
        [
            step(
                "deduplicate",
                args={"columns": list(c.values())},
                reason="Reviewer confirms exact repeats are duplicate imports",
            )
        ],
    )
    assert len(engine.read_table(ds).rows) == key["rows_after_removing_exact_duplicates"]
    t = engine.read_table(ds)
    typo = [r["_row_id"] for r in t.rows if r[c["order_id"]] == "ORD0005"]
    test = [r["_row_id"] for r in t.rows if r[c["customer_phone"]] == "9999999999"]
    approve(
        engine,
        ds,
        [
            step(
                "set_value",
                c["order_value"],
                {"value": "1497.0"},
                typo,
                reason="Reviewer checked the invoice and confirms the typo",
            ),
            step("drop_rows", ids=test, reason="Reviewer confirms these are test orders"),
            step("trim", c["status"]),
            step("casefold", c["status"]),
            step("parse_date", c["order_date"], {"formats": ["%d/%m/%Y", "%Y-%m-%d"]}),
            step("fill_missing", c["discount_pct"], {"tokens": [""], "value": "0"}),
        ],
    )
    if not keep_future:
        ids = [
            r["_row_id"] for r in engine.read_table(ds).rows if r[c["order_date"]] > "2026-11-12"
        ]
        approve(
            engine,
            ds,
            [step("drop_rows", ids=ids, reason="Reviewer excludes future-dated entries")],
        )
    # Grader-only analysis; no query/insights layer is implemented in the engine.
    actual = sum(
        Decimal(r[c["order_value"]])
        for r in engine.read_table(ds).rows
        if r[c["status"]] == "delivered"
    )
    expected = key[
        "revenue_if_user_says_future_dated_rows_are_real"
        if keep_future
        else "correct_revenue_excluding_future_dated_rows"
    ]
    assert actual == Decimal(str(expected))
    assert engine.original(ds)[0].read_bytes() == data


def test_fintech_grader_after_explicit_unit_and_test_account_answers(engine, external_bank):
    root = external_bank
    name = "fintech_transactions_messy.csv"
    key = json.loads((root / "answer_key.json").read_text())[name]
    ds = engine.ingest((root / name).read_bytes(), name, ImportOptions(header=True))["datasets"][0][
        "dataset_id"
    ]
    t = engine.read_table(ds)
    c = {col["name"]: col["id"] for col in t.columns}
    paise = [r["_row_id"] for r in t.rows if Decimal(r[c["amount"]]) > 5000]
    test = [r["_row_id"] for r in t.rows if r[c["user_id"]].startswith("TEST_")]
    assert len(paise) == key["injected_issues"]["amounts_in_paise"]["count"]
    approve(
        engine,
        ds,
        [
            step(
                "scale",
                c["amount"],
                {"factor": "0.01"},
                paise,
                reason="Reviewer confirms values above 5000 are paise",
            ),
            step("drop_rows", ids=test, reason="Reviewer confirms TEST_ accounts are synthetic"),
            step("casefold", c["status"]),
        ],
    )
    rows = engine.read_table(ds).rows
    actual = sum(
        Decimal(r[c["amount"]])
        for r in rows
        if r[c["status"]] == "success" and r[c["type"]] in ("deposit", "auto_save")
    )
    withdrawals = sum(
        Decimal(r[c["amount"]])
        for r in rows
        if r[c["status"]] == "success" and r[c["type"]] == "withdrawal"
    )
    assert actual == Decimal(str(key["correct_total_inflow_rupees"]))
    assert withdrawals == Decimal(str(key["total_successful_withdrawals_rupees"]))


def test_travel_grader_preserves_nested_items_and_uses_explicit_currency_answers(
    engine, external_bank
):
    root = external_bank
    name = "travel_bookings_messy.json"
    key = json.loads((root / "answer_key.json").read_text())[name]
    original = (root / name).read_bytes()
    ds = engine.ingest(original, name)["datasets"][0]["dataset_id"]
    t = engine.read_table(ds)
    c = {col["name"]: col["id"] for col in t.columns}
    missing = [r["_row_id"] for r in t.rows if r[c["/currency"]] is None]
    assert len(missing) == key["injected_issues"]["missing_currency"]["count"]
    approve(
        engine,
        ds,
        [
            step(
                "set_value",
                c["/currency"],
                {"value": "AED"},
                missing,
                reason="Reviewer checked invoices: missing currency values are AED",
            )
        ],
    )
    t = engine.read_table(ds)
    # This is the independent grader's calculation, not a production engine feature.
    # Simulated user supplied the exchange rate and its date/period, and chose these definitions.
    fx = {"INR": Decimal("1"), "AED": Decimal("22.5")}
    confirmed, refunds, retained = Decimal(0), Decimal(0), Decimal(0)
    by_booking, by_travel = {}, {}
    for row in t.rows:
        items = json.loads(row[c["/items"]], parse_float=Decimal)
        gross = sum(Decimal(str(i["qty"])) * Decimal(str(i["unit_price"])) for i in items)
        refund = Decimal(row[c["/cancellation/refund_amount"]] or "0")
        rate = fx[row[c["/currency"]]]
        if row[c["/status"]] == "confirmed":
            confirmed += gross * rate
            value = gross * rate
        else:
            refunds += refund * rate
            retained += (gross - refund) * rate
            value = (gross - refund) * rate
        for grouped, field in ((by_booking, "/booking_date"), (by_travel, "/travel_date")):
            month = row[c[field]][:7]
            grouped[month] = grouped.get(month, Decimal(0)) + value
    assert len(t.rows) == key["records_in_file"]
    assert confirmed == Decimal(str(key["correct_gbv_confirmed_inr"]))
    assert refunds == Decimal(str(key["correct_refunds_on_cancelled_inr"]))
    assert retained == Decimal(str(key["correct_retained_value_on_cancelled_inr"]))
    assert by_booking == {
        k: Decimal(str(v)) for k, v in key["revenue_by_booking_month_inr"].items()
    }
    assert by_travel == {k: Decimal(str(v)) for k, v in key["revenue_by_travel_month_inr"].items()}
    assert engine.original(ds)[0].read_bytes() == original


def test_type_metadata_changes_are_in_the_cleaning_log(engine):
    ds = import_csv(engine, b"date\n2026-01-01\n")["dataset_id"]
    p = approve(engine, ds, [step("parse_date", "c0001", {"formats": ["%Y-%m-%d"]})])
    assert p["steps"][0]["changes"] == [
        {
            "row_id": None,
            "column_id": "c0001",
            "kind": "column_type",
            "before": "raw",
            "after": "date",
        }
    ]
