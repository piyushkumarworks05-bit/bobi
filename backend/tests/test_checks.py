import json
from decimal import Decimal
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import pytest

from analyst_engine.checks import (
    CHECK_NAMES,
    CheckConfig,
    Context,
    check_outliers,
    check_unit_scale,
    check_range_plausibility,
    check_mixed_formats,
    check_duplicates,
    check_category_variants,
    check_internal_patterns,
    check_missing_values,
    check_reconciliation,
    run_checks,
)
from analyst_engine.ingestion import ImportOptions, ingest_file, ingest_bytes

ROOT = Path(__file__).parent / "dev_bank"


def load_case(name):
    case = next(
        c for c in json.loads((ROOT / "manifest.json").read_text())["cases"] if c["file"] == name
    )
    t = ingest_file(ROOT / name, ImportOptions(header=True)).tables[0]
    return t, CheckConfig(**case["config"])


@pytest.mark.parametrize(
    "function,name,expected",
    [
        (check_outliers, "odd_values.csv", "outliers"),
        (check_unit_scale, "scaled_readings.csv", "unit_scale"),
        (check_range_plausibility, "odd_values.csv", "range_plausibility"),
        (check_mixed_formats, "format_samples.csv", "mixed_formats"),
        (check_duplicates, "event_retries.csv", "duplicates"),
        (check_category_variants, "category_labels.csv", "category_variants"),
        (check_internal_patterns, "internal_missing.csv", "internal_patterns"),
        (check_missing_values, "internal_missing.csv", "missing_values"),
    ],
)
def test_each_detector_has_evidence_questions_and_never_changes_data(function, name, expected):
    t, c = load_case(name)
    before = deepcopy(asdict(t))
    findings = function(Context(t, c))
    assert findings and all(f["check"] == expected for f in findings)
    for f in findings:
        assert (
            set(
                [
                    "id",
                    "check",
                    "severity",
                    "affected_columns",
                    "row_ids",
                    "evidence",
                    "question",
                    "answer_options",
                    "suggested_default",
                ]
            )
            <= f.keys()
        )
        assert 2 <= len(f["answer_options"]) <= 4
        assert f["suggested_default"] == "ask_senior"
        assert all("effect" in o for o in f["answer_options"])
    assert asdict(t) == before


def test_reconciliation_ranks_arithmetic_hypotheses_not_causes():
    t, c = load_case("reconcile_cases.csv")
    ctx = Context(t, c)
    findings = [*check_duplicates(ctx), *check_unit_scale(ctx), *check_internal_patterns(ctx)]
    f = check_reconciliation(ctx, findings)[0]
    candidates = f["evidence"]["candidates"]
    assert candidates[0]["check"] == "duplicates"
    assert candidates[0]["percent_of_gap_explained"] == "100"
    assert all(x["status"] == "hypothesis_only_not_proven" for x in candidates)
    assert "does not prove" in f["question"]


def test_robust_outliers_separate_extreme_group_and_genuine_weekend_spikes():
    t, c = load_case("hostile_legitimate.csv")
    before = deepcopy(asdict(t))
    findings = check_outliers(Context(t, c))
    kinds = {f["pattern"]["kind"] for f in findings}
    assert kinds == {
        "extreme_single_value",
        "many_moderately_high_values",
        "unusually_small_values",
    }
    assert all(f["answer_options"][0]["id"] == "keep" for f in findings)
    assert all(f["answer_options"][0]["effect"]["row_count_delta"] == 0 for f in findings)
    assert asdict(t) == before


def test_unit_cluster_evidence_and_counterfactual_are_exact():
    t, c = load_case("scaled_readings.csv")
    f = check_unit_scale(Context(t, c))[0]
    assert f["evidence"]["higher_cluster"]["row_count"] == 3
    assert f["row_ids"] == ["r00000013", "r00000014", "r00000015"]
    opt = next(o for o in f["answer_options"] if o["id"] == "scale_down")
    assert opt["effect"]["column_total_deltas"]["c0002"] == "-9801.00"


def test_reference_date_and_bounds_are_reviewer_configurable():
    t, c = load_case("odd_values.csv")

    def dates(cfg):
        return [
            f
            for f in check_range_plausibility(Context(t, cfg))
            if f["pattern"]["kind"] in ("future", "past")
        ]

    assert len(dates(c)) == 2
    c.future_days = 1000
    c.past_days = 6000
    assert dates(c) == []


def test_missing_groups_ask_zero_unknown_or_not_applicable():
    t, c = load_case("internal_missing.csv")
    f = check_missing_values(Context(t, c))[0]
    assert len(f["row_ids"]) == 3 and f["evidence"]["observed_mode"] == "no"
    assert "zero, unknown, or not applicable" in f["question"]
    assert len(f["answer_options"]) == 4


def test_reconciliation_requires_explicit_definition_and_scope():
    from analyst_engine.errors import EngineError

    t, c = load_case("clean_orders.csv")
    c.known_figures = [{"column": "c0002", "expected": "1"}]
    with pytest.raises(EngineError):
        run_checks(t, c)


def test_empty_dataset_reports_every_check_and_no_silent_skip():
    t = ingest_bytes(b"a,b\n", "empty.csv", ImportOptions(header=True)).tables[0]
    r = run_checks(t)
    assert {x["check"] for x in r["check_runs"]} == set(CHECK_NAMES)
    assert r["findings"] == [] and r["data_changes"] == 0


def test_questions_are_capped_without_losing_findings_or_pending_state():
    t, c = load_case("odd_values.csv")
    c.question_cap = 2
    r = run_checks(t, c)
    assert len(r["findings"]) == 2
    assert r["held_back_count"] == r["total_findings"] - 2
    assert r["pending"] is True
    assert (
        r["findings"]
        == sorted(
            r["all_findings"],
            key=lambda f: (
                -Decimal(f["estimated_impact"]),
                {"high": 0, "medium": 1, "low": 2}[f["severity"]],
                f["id"],
            ),
        )[:2]
    )


@pytest.mark.parametrize("name", ["clean_orders.csv", "clean_ledger.json"])
def test_clean_datasets_have_zero_questions(name):
    t, c = load_case(name)
    assert run_checks(t, c)["all_findings"] == []


def test_findings_are_deterministic_and_input_is_unchanged():
    t, c = load_case("odd_values.csv")
    before = deepcopy(asdict(t))
    assert run_checks(t, c) == run_checks(t, c)
    assert asdict(t) == before


@pytest.mark.parametrize("factor", [10, 100, 1000])
def test_scale_hypotheses_at_each_supported_magnitude(factor):
    raw = "amount\n" + "\n".join(map(str, list(range(20, 30)) + [21 * factor, 23 * factor])) + "\n"
    t = ingest_bytes(raw.encode(), "any.csv", ImportOptions(header=True)).tables[0]
    f = check_unit_scale(Context(t))[0]
    assert f["evidence"]["candidate_scale"] == str(factor)
    assert f["evidence"]["higher_cluster"]["row_count"] == 2


def test_moderate_cluster_not_masked_by_wide_upper_quartile():
    values = list(range(100, 109)) + [300, 310, 320]
    t = ingest_bytes(
        ("amount\n" + "\n".join(map(str, values))).encode(), "a.csv", ImportOptions(header=True)
    ).tables[0]
    f = check_outliers(Context(t))[0]
    assert f["pattern"]["kind"] == "many_moderately_high_values"
    assert len(f["row_ids"]) == 3


def test_unusually_negative_money_is_asked_about_not_assumed_wrong():
    t = ingest_bytes(
        b"amount\n10\n11\n12\n13\n14\n-900\n", "a.csv", ImportOptions(header=True)
    ).tables[0]
    f = check_outliers(Context(t))[0]
    assert f["pattern"]["kind"] == "unusually_negative_values"
    assert f["answer_options"][0]["id"] == "keep"


def test_ambiguous_date_does_not_assume_future_under_one_format():
    t = ingest_bytes(b"date\n04/03/2032\n", "a.csv", ImportOptions(header=True)).tables[0]
    ctx = Context(t, CheckConfig(reference_date="2032-02-15", future_days=30))
    assert check_range_plausibility(ctx) == []
    assert check_mixed_formats(ctx)[0]["pattern"]["kind"] == "dates"


def test_timestamps_are_not_truncated_by_date_format_answer():
    t = ingest_bytes(
        b"date\n04/03/2032\n2032-03-04T09:00:00Z\n", "a.csv", ImportOptions(header=True)
    ).tables[0]
    f = check_mixed_formats(Context(t))[0]
    assert f["answer_options"][0]["candidate_steps"][0]["row_ids"] == ["r00000001"]


def test_mixed_source_numeric_strings_are_explicitly_questioned():
    t = ingest_bytes(b'[{"amount":12},{"amount":"13"}]', "a.json").tables[0]
    assert check_mixed_formats(Context(t))[0]["pattern"]["kind"] == "source_numeric_text"


def test_two_letter_initials_are_only_suggested_not_merged():
    t = ingest_bytes(b"place\nNorth Yard\nNY\n", "a.csv", ImportOptions(header=True)).tables[0]
    f = check_category_variants(Context(t))[0]
    assert f["evidence"]["pair_evidence"][0]["reason"] == "abbreviation"
    assert t.rows[1]["c0001"] == "NY"


def test_country_prefix_and_test_name_prefix_are_patterns_only():
    t = ingest_bytes(
        b"phone,user_id\n+44 7777777777,TestUser25\n", "a.csv", ImportOptions(header=True)
    ).tables[0]
    assert len(check_internal_patterns(Context(t))) == 2


@pytest.mark.parametrize(
    "kwargs",
    [
        {"near_keys": [[]]},
        {"roles": {"c0001": []}},
        {"category_similarity": "bad"},
        {"date_formats": {"c0001": "wrong"}},
        {
            "known_figures": [
                {"column": "c0001", "expected": "1", "interpretation": "raw", "row_ids": [[]]}
            ]
        },
    ],
)
def test_malformed_configuration_never_silently_skips_checks(kwargs):
    from analyst_engine.errors import EngineError

    t = ingest_bytes(b"a\n1\n", "a.csv", ImportOptions(header=True)).tables[0]
    with pytest.raises(EngineError):
        run_checks(t, CheckConfig(**kwargs))


def test_large_numeric_statistics_retain_precision():
    from decimal import Decimal

    raw = "amount\n" + ("\n".join(str(10**40 + i) for i in range(6))) + "\n" + str(10**44) + "\n"
    t = ingest_bytes(raw.encode(), "a.csv", ImportOptions(header=True)).tables[0]
    f = check_outliers(Context(t))[0]
    assert f["evidence"]["median"] == str(10**40 + 3)
    assert Decimal(f["evidence"]["values"][0]["value"]) == Decimal(10**44)


def test_impossible_dates_become_a_question_not_a_silent_parse_failure():
    t = ingest_bytes(b"date\n31/02/2032\n", "x.csv", ImportOptions(header=True)).tables[0]
    assert check_range_plausibility(Context(t))[0]["pattern"]["kind"] == "invalid_date"
