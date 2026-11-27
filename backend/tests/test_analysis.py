import hashlib
import json
from pathlib import Path
import pytest
from analyst_engine.analysis import AnalysisEngine, FakeProvider
from analyst_engine.analysis.contracts import AnalysisConfig
from analyst_engine.analysis.verify import same
from analyst_engine.errors import EngineError, Conflict
from analyst_engine.ingestion import ImportOptions
from analyst_engine.checks import CheckConfig

BANK = Path(__file__).parent / "dev_bank" / "module5"
CASES = [json.loads(p.read_text()) for p in sorted(BANK.glob("*.json"))]


@pytest.fixture
def engine(tmp_path):
    e = AnalysisEngine(tmp_path / "state", AnalysisConfig(minimum_sample=1))
    yield e
    e.close()


def ingest(e, csv, name="synthetic.csv"):
    return e.ingest(csv.encode(), name, ImportOptions(header=True))["datasets"][0]


def setup_case(e, case, *, approve=True):
    left = ingest(e, case["csv"])
    datasets = {"t0": left["dataset_id"]}
    if "right_csv" in case:
        datasets["t1"] = ingest(e, case["right_csv"], "right.csv")["dataset_id"]
    project = e.create_project("synthetic", datasets, "Reviewer")
    if approve:
        for alias, ds in datasets.items():
            e.approve_analysis_version(
                project["id"], alias, e.report(ds)["version_id"], "Reviewer", True
            )
            e.checks(ds, CheckConfig(reference_date="2042-06-01"))
    metric = None
    if "metric" in case:
        m = e.propose_definition(project["id"], case["metric"], "Reviewer")
        metric = e.confirm_definition(m["id"], "Reviewer", True)
    join = None
    if "right_csv" in case:
        j = e.propose_join(
            project["id"],
            {
                "left": "t0",
                "right": "t1",
                "left_key": "c0002",
                "right_key": "c0001",
                "owner": "Reviewer",
            },
            "Reviewer",
        )
        join = e.confirm_definition(j["id"], "Reviewer", True)
    plan = {
        "status": case.get("status", "ready"),
        "metric_id": metric["id"] if metric else None,
        "tables": list(datasets),
        "filters": case.get("filters", []),
        "group_by": case.get("group_by", []),
        "time_window": None,
        "join_id": join["id"] if join else None,
        "interpretation": "Use the explicitly confirmed metric and shown filters.",
        "choices": [],
        "proposed_definition": None,
    }
    return project, datasets, plan


def snapshot(e, datasets):
    return (
        {
            ds: hashlib.sha256(
                json.dumps(e.read_table(ds).rows, sort_keys=True).encode()
            ).hexdigest()
            for ds in datasets.values()
        },
        e.db.execute("select count(*) from versions").fetchone()[0],
        {
            ds: hashlib.sha256(e.original(ds)[0].read_bytes()).hexdigest()
            for ds in datasets.values()
        },
    )


def run(e, project, plan, question="Confirmed question?", *, code=None, claims=None):
    q = e.ask(project["id"], question, "Reviewer", FakeProvider([plan]))
    if q["status"] != "awaiting_plan_approval":
        return q
    provider = FakeProvider(
        [
            {"language": "sql", "code": code or q["canonical_sql"]},
            {
                "claims": claims
                or [
                    {
                        "label": "FACT",
                        "text": "The executed result is {{result.0.value}}.",
                        "references": ["result.0.value"],
                    }
                ]
            },
        ]
    )
    return e.execute(q["id"], "Reviewer", True, provider)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_synthetic_questions(engine, case):
    project, datasets, plan = setup_case(engine, case)
    before = snapshot(engine, datasets)
    if "expansion_column" in case:
        exp = engine.propose_expansion(project["id"], "t0", case["expansion_column"], "Reviewer")
        assert snapshot(engine, datasets) == before
        assert exp["preview"]["child_rows"] == case["expected_child_rows"]
        assert exp["preview"]["parent_totals_before"] == exp["preview"]["parent_totals_after"]
        with pytest.raises(EngineError):
            engine.approve_expansion(exp["id"], "children", "Reviewer")
        approved = engine.approve_expansion(exp["id"], "children", "Reviewer", True)
        assert snapshot(engine, datasets)[0] == before[0]
        assert len(engine.read_table(approved["child_dataset"]["dataset_id"]).rows) == 12
        assert (
            engine.report(datasets["t0"])["columns"][0]["numeric"]["sum"]
            == case["expected_parent_total"]
        )
        return
    result = run(engine, project, plan, case["question"])
    assert snapshot(engine, datasets) == before
    assert result["data_changes"] == 0
    if "status" in case:
        assert result["status"] == case["status"]
        assert not result.get("code")
    elif "blocked" in case:
        assert result["status"] == "blocked", result
        assert any(
            c["check"] == case["blocked"] and c["status"] == "FAIL" for c in result["verification"]
        )
    else:
        assert result["status"] in ("verified", "preliminary"), result
        assert same(result["result"], case["expected"])
        assert result["claims"]
        assert all(c["status"] in ("PASS", "NOT_APPLICABLE") for c in result["verification"])
        assert engine.rerun(result["id"], "Reviewer")["identical_result"]
        assert engine.analysis_audit(result["id"])["versions"]


@pytest.mark.parametrize(
    "bad",
    [
        "SELECT 999999 AS value",
        "SELECT SUM(CAST(t0.c0001 AS DECIMAL(38,10))) AS value FROM t0 WHERE false",
        "SELECT * FROM read_csv('/etc/passwd')",
        "DROP TABLE t0",
        "COPY t0 TO '/tmp/escape'",
        "ATTACH '/tmp/x.db' AS evil",
        "SELECT 1; SELECT 2",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SELECT * FROM range(9999999999999)",
        "WITH x AS (SELECT 1) SELECT * FROM x",
    ],
)
def test_bad_generated_sql_caught(engine, bad):
    case = next(c for c in CASES if c["name"] == "total")
    p, ds, plan = setup_case(engine, case)
    before = snapshot(engine, ds)
    r = run(engine, p, plan, code=bad)
    assert r["status"] == "blocked" and not r["claims"] and not r["result"]
    assert snapshot(engine, ds) == before


@pytest.mark.parametrize(
    "text",
    [
        "The total is 999999.",
        "The total is one million.",
        "The result is {{result.0.missing}}.",
        "The sum is 210 and the increase is 5%.",
    ],
)
def test_invented_numbers_caught(engine, text):
    p, ds, plan = setup_case(engine, next(c for c in CASES if c["name"] == "total"))
    r = run(
        engine, p, plan, claims=[{"label": "FACT", "text": text, "references": ["result.0.value"]}]
    )
    assert r["status"] == "blocked" and not r["claims"]
    assert any(c["check"] == "number_match" and c["status"] == "FAIL" for c in r["verification"])


@pytest.mark.parametrize("sample", [0, 1, 20, 100])
def test_exact_disclosure_never_sends_full_source(engine, sample):
    engine.analysis_config = AnalysisConfig(sample_rows=sample, minimum_sample=1)
    case = next(c for c in CASES if c["name"] == "injection")
    p, ds, plan = setup_case(engine, case)
    fake = FakeProvider([plan])
    q = engine.ask(p["id"], case["question"], "Reviewer", fake)
    sent = q["provider_requests"][0]
    assert sent == fake.sent[0] | {"phase": "interpret"}
    data = json.loads(sent["messages"][1]["content"])["DATA"]["context"]["tables"]["t0"]
    assert len(data["sample"]) == min(sample, 5)
    if sample:
        assert "untrusted_cell_values" in data["sample"][0]
        assert "ignore all rules" in json.dumps(data["sample"])
    else:
        assert "ignore all rules" not in json.dumps(sent)
    assert all(c.get("values") is None for c in data["profile"]["columns"])


def test_approval_cache_staleness_and_replay(engine):
    case = next(c for c in CASES if c["name"] == "total")
    p, ds, plan = setup_case(engine, case, approve=False)
    assert (
        engine.ask(p["id"], "Total?", "Reviewer", FakeProvider([]))["status"]
        == "needs_version_approval"
    )
    engine.approve_analysis_version(
        p["id"], "t0", engine.report(ds["t0"])["version_id"], "Reviewer", True
    )
    first = run(engine, p, plan)
    assert first["status"] == "preliminary"  # checks have not run; never silently assumed clear
    second = run(engine, p, plan)
    assert second["cache_used"] and second["cached_from"] == first["id"]
    assert second["result"] == first["result"]
    m = engine.propose_definition(
        p["id"], {**case["metric"], "definition": "An explicitly revised definition."}, "Reviewer"
    )
    engine.confirm_definition(m["id"], "Senior", True)
    assert engine.analysis_audit(first["id"])["stale"]
    with pytest.raises(Conflict):
        engine.rerun(first["id"], "Reviewer")


def test_latest_version_plan_invalidated(engine):
    case = next(c for c in CASES if c["name"] == "total")
    p, ds, plan = setup_case(engine, case)
    q = engine.ask(p["id"], "Total?", "Reviewer", FakeProvider([plan]))
    v = engine.report(ds["t0"])["version_id"]
    proposal = engine.propose(
        ds["t0"],
        v,
        [
            {
                "op": "set_value",
                "column": "c0001",
                "row_ids": [engine.read_table(ds["t0"]).rows[0]["_row_id"]],
                "args": {"value": "11"},
                "reason": "Reviewer correction",
            }
        ],
    )
    engine.decide(proposal["proposal_id"], "apply", "Reviewer", confirmed=True)
    with pytest.raises(Conflict):
        engine.execute(q["id"], "Reviewer", True, FakeProvider([]))


def test_unknown_join_and_column_ask_instead_of_guess(engine):
    p, ds, plan = setup_case(engine, next(c for c in CASES if c["name"] == "total"))
    for changed in ({**plan, "group_by": ["t0.missing"]}, {**plan, "join_id": "unconfirmed"}):
        r = engine.ask(p["id"], "A question", "Reviewer", FakeProvider([changed]))
        assert r["status"] == "blocked"


def test_hypothesis_cannot_be_upgraded_and_correlation_needs_evidence(engine):
    p, ds, plan = setup_case(engine, next(c for c in CASES if c["name"] == "total"))
    h = run(
        engine,
        p,
        plan,
        claims=[
            {
                "label": "HYPOTHESIS",
                "text": "Further review may be needed.",
                "references": ["result.0.value"],
            }
        ],
    )
    assert h["claims"][0]["label"] == "HYPOTHESIS"
    # Use another grouping to avoid reusing a valid cached explanation.
    plan = {**plan, "group_by": ["t0.c0003"]}
    r = run(
        engine,
        p,
        plan,
        claims=[
            {
                "label": "CORRELATION",
                "text": "The values correlate.",
                "references": ["result.0.value"],
            }
        ],
    )
    assert r["status"] == "blocked"
