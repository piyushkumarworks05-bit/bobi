import json

from analyst_engine.cli import main


def test_cli_import_profile_and_list(tmp_path, capsys):
    data = tmp_path / "raw.csv"
    data.write_bytes(b"a,b\n001,0.1\n002,0.2\n")
    base = ["--data-dir", str(tmp_path / "state")]
    assert main([*base, "ingest", str(data), "--header", "yes"]) == 0
    ds = json.loads(capsys.readouterr().out)["datasets"][0]
    assert main([*base, "profile", ds["dataset_id"]]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["columns"][1]["numeric"]["sum"] == "0.3"
    assert main([*base, "list"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 1


def test_cli_returns_actionable_error_when_header_is_unknown(tmp_path, capsys):
    data = tmp_path / "raw.csv"
    data.write_bytes(b"a,b\n001,0.1\n")
    assert main(["--data-dir", str(tmp_path / "state"), "ingest", str(data)]) == 2
    assert json.loads(capsys.readouterr().err)["details"]["question"] == "header"
