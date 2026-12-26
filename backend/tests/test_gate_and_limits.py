import threading
import time

import pytest
from fastapi.testclient import TestClient

from analyst_engine import ingestion
from analyst_engine.api import create_app
from analyst_engine.gate import Busy, HeavyGate, is_heavy
from analyst_engine.ingestion import Limits

H = {"X-Review-Intent": "local-review"}


def test_cell_cap_is_read_from_environment(monkeypatch):
    monkeypatch.setenv("ANALYST_MAX_CELLS", "1_000_000")
    assert Limits.from_env().max_cells == 1_000_000
    monkeypatch.setenv("ANALYST_MAX_CELLS", "0")
    with pytest.raises(Exception):
        Limits.from_env()


@pytest.mark.parametrize(
    "memory,expected",
    [
        (2_000_000_000, 2_125_000),
        (1_000_000_000, 875_000),
        (200_000_000, 250_000),
        (64e9, 4_000_000),
    ],
)
def test_default_cap_follows_memory(monkeypatch, memory, expected):
    monkeypatch.delenv("ANALYST_MAX_CELLS", raising=False)
    monkeypatch.setattr(ingestion, "available_memory_bytes", lambda: int(memory))
    assert Limits.from_env().max_cells == expected


def test_unknown_memory_keeps_ceiling(monkeypatch):
    monkeypatch.delenv("ANALYST_MAX_CELLS", raising=False)
    monkeypatch.setattr(ingestion, "available_memory_bytes", lambda: None)
    assert Limits.from_env().max_cells == 4_000_000


def test_gate_limits_running_and_queue():
    gate = HeavyGate(slots=1, queue=1, per_user=5, wait_seconds=5)
    release = threading.Event()
    started = threading.Event()

    def hold():
        with gate.slot("a"):
            started.set()
            release.wait(5)

    t1 = threading.Thread(target=hold)
    t1.start()
    started.wait(2)
    t2 = threading.Thread(target=hold)  # waits in the queue
    t2.start()
    time.sleep(0.2)
    assert gate.status() == {"running": 1, "waiting": 1, "slots": 1}
    with pytest.raises(Busy):  # queue is full
        with gate.slot("b"):
            pass
    release.set()
    t1.join()
    t2.join()
    assert gate.status() == {"running": 0, "waiting": 0, "slots": 1}


def test_gate_one_user_cannot_take_everything():
    gate = HeavyGate(slots=4, queue=8, per_user=2, wait_seconds=5)
    with gate.slot("a"), gate.slot("a"):
        with pytest.raises(Busy):
            with gate.slot("a"):
                pass
        with gate.slot("b"):
            pass


def test_gate_wait_times_out_and_cleans_up():
    gate = HeavyGate(slots=1, queue=3, per_user=5, wait_seconds=1)
    with gate.slot("a"):
        with pytest.raises(Busy):
            with gate.slot("b"):
                pass
    assert gate.status()["waiting"] == 0
    with gate.slot("b"):
        pass


def test_which_requests_are_heavy():
    assert is_heavy("POST", "/api/import")
    assert is_heavy("GET", "/api/datasets/x/findings")
    assert is_heavy("POST", "/api/analysis/questions/q/execute")
    assert not is_heavy("GET", "/api/datasets")
    assert not is_heavy("GET", "/api/datasets/x/profile")
    assert not is_heavy("GET", "/module4.js")


def test_busy_answer_over_http(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_MAX_PER_USER", "1")
    with TestClient(create_app(str(tmp_path))) as client:
        gate = client.app.state.gate
        with gate.slot(__import__("hashlib").sha256(b"testclient").hexdigest()[:16]):
            response = client.post(
                "/api/import",
                headers=H,
                files={"file": ("a.csv", b"a,b\n1,2\n")},
            )
        assert response.status_code == 429
        assert response.json()["busy"] is True
        assert "Retry-After" in response.headers
        ok = client.post(
            "/api/import",
            headers=H,
            files={"file": ("a.csv", b"a,b\n1,2\n3,4\n")},
            data={"options": '{"header":true}'},
        )
        assert ok.status_code == 200


def test_product_chat_only_takes_the_owner_slot():
    assert not is_heavy("POST", "/api/v1/projects/p_example/chat")
    assert is_heavy("POST", "/api/chat")
