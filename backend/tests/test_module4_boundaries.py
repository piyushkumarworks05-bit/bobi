from pathlib import Path


def test_no_grading_data_in_runtime_or_repository():
    root = Path(__file__).resolve().parents[1]
    assert not (root / "tests" / "holdout").exists()
    assert not list((root / "tests/dev_bank").glob("*answer_key*"))
    forbidden = [
        "answer_key",
        "ecommerce_orders_messy",
        "fintech_transactions_messy",
        "travel_bookings_messy",
        "ORD0005",
        "1497.0",
    ]
    for path in (root / "analyst_engine").rglob("*"):
        if path.suffix not in {".py", ".html", ".js"}:
            continue
        source = path.read_text()
        assert not any(value in source for value in forbidden), path


def test_every_declared_check_is_independently_tested():
    from analyst_engine.checks import CHECK_NAMES, DETECTORS, check_reconciliation

    functions = [*DETECTORS, check_reconciliation]
    assert [f.__name__.removeprefix("check_") for f in functions] == list(CHECK_NAMES)
