import pytest
from fastapi.testclient import TestClient

from analyst_engine.api import create_app
from analyst_engine.consult import experiment, stats
from analyst_engine.errors import EngineError

H = {"X-Review-Intent": "local-review"}


def test_probability_functions_match_scipy():
    sp = pytest.importorskip("scipy.stats")
    for z in (0.0, 0.5, 1.96, 3.3, 6.0):
        assert stats.norm_two_sided_p(z) == pytest.approx(2 * sp.norm.sf(z), rel=1e-9, abs=1e-15)
    for df in (1, 2, 3, 5, 9):
        for x in (0.01, 0.5, 1.0, 3.84, 10.0, 25.0, 80.0):
            assert stats.chi2_sf(x, df) == pytest.approx(sp.chi2.sf(x, df), rel=1e-8, abs=1e-14)


def test_two_proportion_equals_uncorrected_chi_square():
    sp = pytest.importorskip("scipy.stats")
    r = stats.two_proportion(100, 1000, 140, 1000)
    chi = sp.chi2_contingency([[100, 900], [140, 860]], correction=False)
    assert r["p"] == pytest.approx(chi.pvalue, rel=1e-6) and r["diff"] == pytest.approx(0.04)
    assert r["low"] < 0.04 < r["high"]


def build(control=(1000, 100), treat=(1000, 140), refund=(50, 120), extra=""):
    rows = ["user_id,variant,converted,refund,revenue,day,platform"]
    uid = 0
    for name, (n, conv), ref in (("control", control, refund[0]), ("treatment", treat, refund[1])):
        for i in range(n):
            uid += 1
            plat = "ios" if i % 2 else "android"
            day = f"2026-03-{1 + (i % 28):02d}"
            rows.append(
                f"u{uid},{name},{1 if i < conv else 0},{1 if i < ref else 0},{10 + (i % 7) + (3 if name == 'treatment' and i < conv else 0)},{day},{plat}"
            )
    return ("\n".join(rows) + "\n" + extra).encode()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        yield c


def readout(client, data, **over):
    r = client.post(
        "/api/import",
        headers=H,
        files={"file": ("t.csv", data)},
        data={"options": '{"header":true}'},
    )
    assert r.status_code == 200, r.text
    ds = r.json()["datasets"][0]["dataset_id"]
    p = client.post(
        "/api/analysis/projects", headers=H, json={"name": "T", "tables": {"t": ds}, "actor": "P"}
    ).json()["id"]
    s = client.get(f"/api/analysis/projects/{p}/experiment/setup").json()
    col = {c["name"]: c["id"] for c in s["tables"][0]["columns"]}
    cfg = {
        "table": "t",
        "group": col["variant"],
        "control": "control",
        "user": col["user_id"],
        "primary": {"column": col["converted"], "kind": "binary", "better": "higher"},
        "guardrails": [{"column": col["refund"], "kind": "binary", "better": "lower"}],
    }
    cfg.update(over.pop("cfg", {}))
    r = client.post(
        f"/api/analysis/projects/{p}/experiment/run",
        headers=H,
        json={
            "actor": "P",
            "confirmed": over.pop("confirmed", True),
            "approve_versions": True,
            "config": cfg,
        },
    )
    return r, col, p, s


def text(e):
    return " ".join(f["text"] for f in e["findings"])


def test_setup_describes_columns(client):
    r, col, p, s = readout(client, build())
    by = {c["name"]: c for c in s["tables"][0]["columns"]}
    assert by["variant"]["group_like"] and by["variant"]["group_hint"] and by["converted"]["binary"]
    assert by["revenue"]["number"] and by["user_id"]["user_hint"]


def test_clear_win_with_a_worse_guardrail(client):
    r, *_ = readout(client, build())
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["verification"]["status"] == "VERIFIED" and e["health"] == []
    assert e["verdict"]["kind"] == "better" and e["verdict"]["guardrails_worse"] == [
        ["refund", "treatment"]
    ]
    t = text(e)
    assert (
        "statistically clear" in t
        and "looks better than control" in t
        and "Guardrail clearly worse: refund" in t
    )
    assert "consistent with the planned split" in t
    m = e["metrics"][0]
    assert m["groups"]["control"]["users"] == 1000 and m["comparisons"][0]["reading"] == "better"
    assert any("two ways" in c["name"] for c in e["verification"]["checks"])


def test_no_difference_is_called_unclear(client):
    r, *_ = readout(client, build(treat=(1000, 102), refund=(50, 50)))
    e = r.json()
    assert e["verdict"]["kind"] == "unclear" and "not statistically clear" in text(e)
    assert any("Run the test longer" in o["text"] for f in e["findings"] for o in f["options"])


def test_a_split_not_as_planned_blocks_any_win(client):
    r, *_ = readout(client, build(control=(1000, 100), treat=(700, 140)))
    e = r.json()
    assert e["split"]["flag"] and "split_not_as_planned" in e["health"]
    assert e["verdict"]["kind"] == "unreliable" and "No reliable result" in text(e)
    assert "looks better" not in text(e)
    # a planned 60/40 split is fine
    r, *_ = readout(
        client,
        build(control=(1000, 100), treat=(667, 94)),
        cfg={"expected": {"control": 60, "treatment": 40}},
    )
    assert not r.json()["split"]["flag"]


def test_users_in_both_groups_are_left_out_and_counted(client):
    extra = "".join(
        f"u{i},treatment,1,0,10,2026-03-02,ios\n" for i in range(1, 41)
    )  # control users also in treatment
    r, *_ = readout(
        client,
        build(),
    )
    r, *_ = readout(client, build() + extra.encode())
    e = r.json()
    assert e["notes"]["contaminated_users"] == 40 and "users_in_both_groups" in e["health"]
    assert e["verdict"][
        "kind"
    ] == "unreliable" and "40 users appeared in more than one group" in text(e)


def test_too_few_users_is_unreliable(client):
    r, *_ = readout(client, build(control=(60, 6), treat=(60, 15), refund=(1, 1)))
    assert "too_few_users" in r.json()["health"] and r.json()["verdict"]["kind"] == "unreliable"


def test_numeric_metric_and_power_note(client):
    r, col, p, _ = readout(client, build())
    cfg = {
        "table": "t",
        "group": col["variant"],
        "control": "control",
        "user": col["user_id"],
        "primary": {"column": col["revenue"], "kind": "number", "better": "higher"},
        "guardrails": [],
    }
    e = client.post(
        f"/api/analysis/projects/{p}/experiment/run",
        headers=H,
        json={"actor": "P", "confirmed": True, "approve_versions": True, "config": cfg},
    ).json()
    assert (
        e["metrics"][0]["comparisons"][0]["test"].startswith("Welch")
        and e["verification"]["status"] == "VERIFIED"
    )
    assert any(f["id"] == "power" and "could reliably detect" in f["text"] for f in e["findings"])


def test_effect_that_fades_is_flagged_and_segments_are_exploratory(client):
    rows = ["user_id,variant,converted,refund,revenue,day,platform"]
    for i in range(1200):
        for name in ("control", "treatment"):
            early = i < 600
            conv = (
                (i % 10 == 0)
                if name == "control"
                else ((i % 10 in (0, 1, 2)) if early else (i % 10 == 0))
            )
            rows.append(
                f"{name[0]}{i},{name},{int(conv)},0,10,2026-03-{(1 if early else 20):02d},{'ios' if i % 2 else 'android'}"
            )
    r, col, p, _ = readout(
        client, ("\n".join(rows) + "\n").encode(), cfg={"guardrails": [], "date": None}
    )
    col_date = col["day"]
    seg = col["platform"]
    cfg = {
        "table": "t",
        "group": col["variant"],
        "control": "control",
        "user": col["user_id"],
        "date": col_date,
        "date_format": "iso",
        "segment": seg,
        "primary": {"column": col["converted"], "kind": "binary", "better": "higher"},
        "guardrails": [],
    }
    e = client.post(
        f"/api/analysis/projects/{p}/experiment/run",
        headers=H,
        json={"actor": "P", "confirmed": True, "approve_versions": True, "config": cfg},
    ).json()
    t = text(e)
    assert "shrank or reversed" in t and "exploratory" in t


def test_bad_inputs_are_refused_with_reasons(client):
    r, col, p, _ = readout(client, build(), confirmed=False)
    assert r.status_code >= 400 and "confirm" in r.text.lower()
    r, *_ = readout(client, build(), cfg={"control": "nope"})
    assert r.status_code >= 400 and "control group" in r.text
    r, *_ = readout(client, build(), cfg={"guardrails": [{"column": "c999", "kind": "binary"}]})
    assert r.status_code >= 400
    messy = (
        build() + "".join(f"u9{i},control,maybe,0,10,2026-03-02,ios\n" for i in range(300)).encode()
    )
    r, *_ = readout(client, messy)
    assert r.status_code >= 400 and "95%" in r.text


def test_tampered_numbers_fail_the_independent_check():
    rows = [
        {"g": "a" if i % 2 else "b", "y": str(i % 3 == 0 and 1 or 0), "u": f"u{i}"}
        for i in range(400)
    ]
    cfg = {
        "group": "g",
        "control": "a",
        "expected": None,
        "user": "u",
        "date": None,
        "date_format": None,
        "segment": None,
        "primary": {"column": "y", "kind": "binary", "better": "higher", "name": "y"},
        "guardrails": [],
    }
    r = experiment.analyse(rows, cfg)
    assert all(c["ok"] for c in experiment.verify(r))
    r["metrics"][0]["summary"]["b"]["sum"] += 1
    assert not all(c["ok"] for c in experiment.verify(r))


def test_html_report_escapes():
    e = {
        "verification": {"status": "VERIFIED"},
        "findings": [{"title": "<script>x</script>", "text": "a & b", "options": []}],
        "note": "n",
    }
    out = experiment.html_report(e)
    assert "<script>" not in out and "&amp;" in out
    with pytest.raises(EngineError):
        experiment.analyse(
            [{"g": "a"}],
            {
                "group": "g",
                "control": "a",
                "user": None,
                "date": None,
                "segment": None,
                "primary": {"column": "g", "kind": "binary", "better": "higher", "name": "g"},
                "guardrails": [],
                "expected": None,
            },
        )
