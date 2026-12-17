import json
import logging
import os
import tarfile
import threading

import pytest
from fastapi.testclient import TestClient

from analyst_engine import __version__, ops
from analyst_engine.api import create_app
from analyst_engine.errors import EngineError

H = {"X-Review-Intent": "local-review"}


def test_health_and_readiness(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        assert c.get("/healthz").json() == {"status": "alive", "version": __version__}
        r = c.get("/readyz")
        body = r.json()
        assert r.status_code == 200 and body["status"] == "ready"
        assert body["checks"]["database_answers"] and body["checks"]["data_folder_writable"]
        assert "queue" in body and str(tmp_path) not in r.text


def test_not_ready_when_disk_is_short(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_MIN_FREE_MB", "999999999")
    with TestClient(create_app(str(tmp_path))) as c:
        r = c.get("/readyz")
        assert r.status_code == 503 and r.json()["checks"]["disk_space_ok"] is False


def test_health_works_without_signing_in(tmp_path):
    with TestClient(create_app(str(tmp_path), require_login=True)) as c:
        assert c.get("/healthz").status_code == 200
        assert c.get("/readyz").status_code == 200
        assert c.get("/api/datasets").status_code == 401


def test_second_process_on_same_folder_is_refused(tmp_path):
    first = ops.DataLock(tmp_path).acquire()
    try:
        with pytest.raises(EngineError, match="already using this data folder"):
            ops.DataLock(tmp_path).acquire()
        with pytest.raises(EngineError, match="already using"):
            with TestClient(create_app(str(tmp_path))):
                pass
    finally:
        first.release()
    with TestClient(create_app(str(tmp_path))):
        pass  # free again after release


def test_request_id_and_log_line_without_secrets(tmp_path, capsys):
    with TestClient(create_app(str(tmp_path))) as c:
        r = c.get("/api/datasets?secret=abc", headers={"X-Request-ID": "abcdef123456"})
        assert r.headers["x-request-id"] == "abcdef123456"
        bad = c.get("/api/datasets", headers={"X-Request-ID": "bad id with spaces!"})
        assert bad.headers["x-request-id"] != "bad id with spaces!"
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    entry = next(x for x in lines if x["id"] == "abcdef123456")
    assert (
        entry["path"] == "/api/datasets"
        and entry["status"] == 200
        and "secret" not in json.dumps(entry)
    )


def test_unexpected_error_is_hidden_from_the_client(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))

    @app.get("/boom")
    def boom():
        raise RuntimeError("database password is hunter2")

    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/boom")
        assert r.status_code == 500 and "hunter2" not in r.text and r.json()["request_id"]
        assert r.headers["x-request-id"] == r.json()["request_id"]


def test_security_headers(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_COOKIE_SECURE", "1")
    with TestClient(create_app(str(tmp_path))) as c:
        h = c.get("/").headers
        assert h["referrer-policy"] == "no-referrer" and "strict-transport-security" in h
        assert "frame-ancestors 'none'" in h["content-security-policy"]


def make_data(tmp_path):
    folder = tmp_path / "data"
    with TestClient(create_app(str(folder))) as c:
        r = c.post(
            "/api/import",
            headers=H,
            files={"file": ("a.csv", b"a,b\n1,2\n3,4\n")},
            data={"options": '{"header":true}'},
        )
        assert r.status_code == 200
        return folder, r.json()["datasets"][0]["dataset_id"]


def test_backup_and_restore_round_trip(tmp_path):
    folder, dataset = make_data(tmp_path)
    archive = tmp_path / "b.tar.gz"
    info = ops.backup(folder, archive)
    assert info["files"] >= 2
    if os.name == "posix":  # Windows has no owner-only mode bits
        assert (archive.stat().st_mode & 0o777) == 0o600
    target = tmp_path / "restored"
    assert ops.restore_backup(archive, target)["restored_files"] == info["files"]
    with TestClient(create_app(str(target))) as c:
        assert [d["dataset_id"] for d in c.get("/api/datasets").json()] == [dataset]
        assert c.get(f"/api/datasets/{dataset}/profile").json()["row_count"] == 2


def test_backup_refuses_while_server_runs(tmp_path):
    folder = tmp_path / "data"
    with TestClient(create_app(str(folder))):
        with pytest.raises(EngineError, match="Stop the server"):
            ops.backup(folder, tmp_path / "b.tar.gz")


def test_restore_never_overwrites_without_force_and_keeps_the_old_folder(tmp_path):
    folder, _ = make_data(tmp_path)
    archive = tmp_path / "b.tar.gz"
    ops.backup(folder, archive)
    with pytest.raises(EngineError, match="not empty"):
        ops.restore_backup(archive, folder)
    result = ops.restore_backup(archive, folder, force=True)
    assert (
        result["previous_folder_kept_at"]
        and (tmp_path / result["previous_folder_kept_at"].split("/")[-1]).exists()
    )


def _tamper(src, dst, edit):
    with tarfile.open(src) as a, tarfile.open(dst, "w:gz") as b:
        for m in a.getmembers():
            data = a.extractfile(m).read() if m.isfile() else b""
            data = edit(m.name, data)
            m.size = len(data)
            import io

            b.addfile(m, io.BytesIO(data))


def test_damaged_backup_is_detected_and_nothing_is_restored(tmp_path):
    folder, _ = make_data(tmp_path)
    archive = tmp_path / "b.tar.gz"
    ops.backup(folder, archive)
    bad = tmp_path / "bad.tar.gz"
    _tamper(archive, bad, lambda name, data: data + b"x" if name.endswith(".duckdb") else data)
    target = tmp_path / "t"
    with pytest.raises(EngineError, match="damaged"):
        ops.restore_backup(bad, target)
    assert not target.exists() and not list(tmp_path.glob(".restore-*"))


def test_unsafe_or_foreign_archives_are_refused(tmp_path):
    evil = tmp_path / "evil.tar.gz"
    import io

    manifest = json.dumps(
        {"format": ops.BACKUP_FORMAT, "files": {"../x": {"sha256": "0", "bytes": 1}}}
    ).encode()
    with tarfile.open(evil, "w:gz") as t:
        for name, data in ((ops.MANIFEST, manifest), ("../x", b"1")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    with pytest.raises(EngineError, match="unsafe"):
        ops.restore_backup(evil, tmp_path / "t")
    plain = tmp_path / "plain.tar.gz"
    with tarfile.open(plain, "w:gz") as t:
        info = tarfile.TarInfo("a")
        info.size = 1
        t.addfile(info, io.BytesIO(b"1"))
    with pytest.raises(EngineError, match="no manifest"):
        ops.restore_backup(plain, tmp_path / "u")
    assert not (tmp_path / "t").exists()


def test_cli_backup_and_restore(tmp_path, capsys):
    from analyst_engine.cli import main

    folder, _ = make_data(tmp_path)
    main(["--data-dir", str(folder), "backup", "--out", str(tmp_path / "x.tar.gz")])
    main(["--data-dir", str(tmp_path / "r"), "restore-backup", str(tmp_path / "x.tar.gz")])
    assert "restored_files" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--data-dir", str(tmp_path / "r"), "restore-backup", str(tmp_path / "x.tar.gz")])


def test_logging_setup_is_idempotent():
    ops.configure_logging()
    ops.configure_logging()
    assert sum(
        isinstance(h, ops._StdoutHandler) for h in ops.access_log.handlers
    ) == 1 and ops.access_log.level in (
        logging.INFO,
        logging.DEBUG,
    )


def test_gate_and_probe_do_not_deadlock_under_threads(tmp_path):
    with TestClient(create_app(str(tmp_path))) as c:
        results = []
        threads = [
            threading.Thread(target=lambda: results.append(c.get("/healthz").status_code))
            for _ in range(8)
        ]
        [t.start() for t in threads]
        [t.join(10) for t in threads]
        assert results == [200] * 8
