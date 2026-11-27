import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from analyst_engine.api import create_app
from analyst_engine.checks import CheckConfig
from analyst_engine.errors import Conflict, EngineError
from analyst_engine.ingestion import ImportOptions
from analyst_engine.review import ReviewEngine

ROOT = Path(__file__).parent / "dev_bank"
HEADERS = {"X-Review-Intent": "local-review"}


@pytest.fixture
def engine(tmp_path):
    e = ReviewEngine(tmp_path / "state")
    yield e
    e.close()


def imported(e, name="internal_missing.csv", filename=None):
    return e.ingest((ROOT / name).read_bytes(), filename or name, ImportOptions(header=True))[
        "datasets"
    ][0]


def selected(e, ds, check="missing_values"):
    r = e.checks(ds["dataset_id"], CheckConfig(reference_date="2032-07-20"))
    return r, next(f for f in r["findings"] if f["check"] == check)


def snapshot(e, ds):
    return (
        e.read_table(ds["dataset_id"]),
        e.report(ds["dataset_id"])["version_id"],
        e.original(ds["dataset_id"])[0].read_bytes(),
        e.db.execute("SELECT count(*) FROM versions").fetchone()[0],
    )


def test_detection_is_cached_and_never_changes_data(engine):
    ds = imported(engine)
    before = snapshot(engine, ds)
    run, _ = selected(engine, ds)
    assert run["data_changes"] == 0 and snapshot(engine, ds) == before
    assert selected(engine, ds)[0]["run_id"] == run["run_id"]
    assert len(engine.history(ds["dataset_id"])) == 1


def test_answer_creates_preview_and_still_requires_original_approval(engine):
    ds = imported(engine)
    run, f = selected(engine, ds)
    before = snapshot(engine, ds)
    r = engine.record_answer(
        ds["dataset_id"], run["run_id"], f["id"], "zero", "Junior", note="Source confirmed zero"
    )
    assert (
        r["proposal"]["steps"][0]["step"]["op"] == "fill_missing"
        and r["status"] == "pending_approval"
    )
    assert snapshot(engine, ds) == before
    a = r["review"]["answer_history"][0]
    assert a["actor"] == "Junior" and a["recorded_at"].endswith("+00:00") and r["review"]["pending"]
    with pytest.raises(EngineError):
        engine.decide(r["proposal"]["proposal_id"], "apply", "Senior")
    engine.decide(r["proposal"]["proposal_id"], "apply", "Senior", confirmed=True)
    assert engine.read_table(ds["dataset_id"]).rows[-1][f["affected_columns"][0]] == "0"


def test_senior_keeps_dependent_results_pending(engine):
    ds = imported(engine)
    run, f = selected(engine, ds)
    before = snapshot(engine, ds)
    r = engine.record_answer(ds["dataset_id"], run["run_id"], f["id"], "ask_senior", "Junior")
    assert r["status"] == "pending_senior" and r["proposal"] is None
    assert engine.report(ds["dataset_id"])["dependent_result_status"] == "pending"
    assert snapshot(engine, ds) == before


def test_reuse_is_visible_requires_confirmation_and_matches_schema(engine):
    a = imported(engine, filename="first.csv")
    run, f = selected(engine, a)
    engine.record_answer(a["dataset_id"], run["run_id"], f["id"], "unknown", "Senior")
    b = imported(engine, filename="later.csv")
    before = snapshot(engine, b)
    run, f = selected(engine, b)
    assert f["state"] == "reused_pending_confirmation" and f["reused_answer"]["actor"] == "Senior"
    assert "Confirm it for this file" in f["reused_answer"]["notice"]
    r = engine.record_answer(b["dataset_id"], run["run_id"], f["id"], "unknown", "Junior")
    assert r["review"]["answer_history"][-1]["reused_from"] and snapshot(engine, b) == before
    raw = (ROOT / "internal_missing.csv").read_bytes().replace(b"opt_in", b"other_field")
    c = engine.ingest(raw, "changed.csv", ImportOptions(header=True))["datasets"][0]
    assert "reused_answer" not in selected(engine, c)[1]


def test_source_specific_values_are_not_reused_or_mutated(engine):
    ds = imported(engine, "odd_values.csv")
    run, f = selected(engine, ds, "outliers")
    steps = [
        {
            "op": "set_value",
            "column": f["affected_columns"][0],
            "row_ids": f["row_ids"],
            "args": {"value": "9"},
        }
    ]
    engine.record_answer(
        ds["dataset_id"], run["run_id"], f["id"], "correct_source", "Senior", {"steps": steps}
    )
    assert "reason" not in steps[0]
    b = imported(engine, "odd_values.csv", "new.csv")
    assert "reused_answer" not in selected(engine, b, "outliers")[1]


def test_revised_answer_supersedes_old_unapproved_preview(engine):
    ds = imported(engine)
    run, f = selected(engine, ds)
    first = engine.record_answer(ds["dataset_id"], run["run_id"], f["id"], "zero", "Junior")
    second = engine.record_answer(ds["dataset_id"], run["run_id"], f["id"], "unknown", "Senior")
    assert engine.proposal(first["proposal"]["proposal_id"])["state"] == "reject"
    assert second["proposal"] is None and len(second["review"]["answer_history"]) == 2


def test_stale_cross_dataset_and_invalid_answers_fail(engine):
    ds = imported(engine)
    other = imported(engine)
    run, f = selected(engine, ds)
    with pytest.raises(EngineError):
        engine.record_answer(other["dataset_id"], run["run_id"], f["id"], "unknown", "Senior")
    with pytest.raises(EngineError):
        engine.record_answer(ds["dataset_id"], run["run_id"], f["id"], "made_up", "Senior")
    p = engine.propose(
        ds["dataset_id"],
        ds["version_id"],
        [{"op": "trim", "column": "c0006", "args": {}, "reason": "Explicit reviewer request"}],
    )
    engine.decide(p["proposal_id"], "apply", "Senior", confirmed=True)
    with pytest.raises(Conflict):
        engine.record_answer(ds["dataset_id"], run["run_id"], f["id"], "unknown", "Senior")


def test_answer_proposal_and_audit_roll_back_together(engine, monkeypatch):
    ds = imported(engine)
    run, f = selected(engine, ds)
    before = snapshot(engine, ds)

    def fail(*args):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(engine, "_event", fail)
    with pytest.raises(RuntimeError):
        engine.record_answer(ds["dataset_id"], run["run_id"], f["id"], "zero", "Senior")
    assert engine.finding_run(run["run_id"])["answer_history"] == []
    assert engine.db.execute("SELECT count(*) FROM proposals").fetchone()[0] == 0
    assert snapshot(engine, ds) == before


def test_answers_survive_restart(tmp_path):
    path = tmp_path / "state"
    e = ReviewEngine(path)
    ds = imported(e)
    run, f = selected(e, ds)
    e.record_answer(ds["dataset_id"], run["run_id"], f["id"], "unknown", "Senior")
    e.close()
    e = ReviewEngine(path)
    try:
        assert e.finding_run(run["run_id"])["answer_history"][0]["actor"] == "Senior"
        assert selected(e, imported(e))[1]["state"] == "reused_pending_confirmation"
    finally:
        e.close()


def test_findings_api_and_answers_preview(tmp_path):
    with TestClient(create_app(tmp_path / "db")) as c:
        r = c.post(
            "/api/import",
            headers=HEADERS,
            files={"file": ("new.csv", (ROOT / "internal_missing.csv").read_bytes())},
            data={"options": json.dumps({"header": True})},
        )
        ds = r.json()["datasets"][0]["dataset_id"]
        r = c.get(f"/api/datasets/{ds}/findings?reference_date=2032-07-20&question_cap=1")
        assert r.status_code == 200 and r.json()["held_back_count"] > 0
        run = c.post(
            f"/api/datasets/{ds}/checks",
            headers=HEADERS,
            json={"config": {"reference_date": "2032-07-20"}},
        ).json()
        f = next(f for f in run["findings"] if f["check"] == "missing_values")
        r = c.post(
            f"/api/datasets/{ds}/findings/{f['id']}/answers",
            headers=HEADERS,
            json={"run_id": run["run_id"], "option_id": "zero", "actor": "Reviewer"},
        )
        assert r.status_code == 200 and r.json()["proposal"] and r.json()["data_changes"] == 0
        assert c.get(f"/api/datasets/{ds}/profile").json()["dependent_result_status"] == "pending"
        assert (
            c.post(
                f"/api/datasets/{ds}/checks", headers=HEADERS, json={"config": {"unknown": True}}
            ).status_code
            == 422
        )


def test_dev_metrics_and_zero_unrequested_changes():
    from scripts.evaluate_dev_bank import evaluate

    r = evaluate()
    assert all(s["recall"] >= 0.95 and s["precision"] == 1 for s in r["checks"].values())
    assert all(f["data_changes"] == 0 for f in r["files"])
    assert all(f["questions"] == 0 for f in r["files"] if f["file"].startswith("clean_"))
