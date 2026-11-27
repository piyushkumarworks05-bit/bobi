import json
import os
from pathlib import Path
import subprocess
import sys
import httpx
import pytest
from analyst_engine.analysis.contracts import AnalysisConfig
from analyst_engine.analysis.providers import GeminiProvider, SecondProviderStub, FakeProvider
from analyst_engine.analysis.sandbox import execute_python, execute_sql
from analyst_engine.analysis.sql import validate_sql
from analyst_engine.errors import EngineError
from analyst_engine.ingestion import RawTable


@pytest.fixture
def raw():
    return {
        "t0": RawTable(
            "sample",
            [{"id": "c0001", "name": "value", "position": 1}],
            [{"_row_id": "r-000001", "_source_row": "2", "c0001": "12"}],
            [],
            [],
        )
    }


@pytest.mark.parametrize(
    "program",
    [
        'result = open("/etc/passwd").read()',
        'import os\nos.system("touch /tmp/escape")',
        'import socket\nsocket.socket().connect(("localhost",80))',
        'import subprocess\nsubprocess.run(["sh"])',
        'import pandas as pd\nresult=pd.read_csv("/etc/passwd")',
        'import numpy as np\nresult=np.load("/etc/passwd")',
        "result = ().__class__.__base__.__subclasses__()",
        'result = getattr(tables,"x")',
        'result=__import__("os").listdir("/")',
    ],
)
def test_python_ast_escape_attempts_blocked(raw, program):
    with pytest.raises(EngineError):
        execute_python(raw, program, AnalysisConfig(enable_python=True))


@pytest.mark.parametrize(
    "program",
    [
        "while True:\n    pass",
        "result=[0]*10000000000",
        'result=[{"value":"x"*2000000}]',
        'print("x"*2000000)\nresult=[]',
    ],
)
def test_python_resource_abuse_killed_cleanly(raw, program):
    with pytest.raises(EngineError):
        execute_python(
            raw,
            program,
            AnalysisConfig(enable_python=True, wall_seconds=3, cpu_seconds=1, output_bytes=4096),
        )
    assert raw["t0"].rows[0]["c0001"] == "12"


def test_python_safe_path_and_default_disabled(raw):
    code = 'result = [{"value": str(sum(int(r["c0001"]) for r in tables["t0"]))}]'
    with pytest.raises(EngineError):
        execute_python(raw, code, AnalysisConfig())
    assert execute_python(raw, code, AnalysisConfig(enable_python=True)) == [{"value": "12"}]


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE t0",
        "COPY t0 TO '/tmp/leak.csv'",
        "ATTACH '/tmp/foo.db' AS x",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_csv('https://example.com/data.csv')",
        "INSTALL httpfs",
        "LOAD httpfs",
        "PRAGMA database_list",
        "SELECT * FROM glob('/tmp/*')",
        "SELECT * FROM sqlite_scan('/tmp/x','a')",
    ],
)
def test_sql_language_guard(sql):
    with pytest.raises(EngineError):
        validate_sql(sql, 'SELECT COUNT(*) AS value FROM "t0"')


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE t0",
        "COPY t0 TO '/tmp/leak.csv'",
        "ATTACH '/tmp/foo.db' AS x",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_csv('https://example.com/data.csv')",
        "INSTALL httpfs",
        "LOAD httpfs",
    ],
)
def test_sql_worker_defense_in_depth(raw, sql):
    # Bypass the AST gate deliberately. The second boundary must independently refuse capabilities.
    with pytest.raises(EngineError):
        execute_sql(raw, sql, [], AnalysisConfig(wall_seconds=4))
    assert raw["t0"].rows[0]["c0001"] == "12"


def test_sql_worker_limits(raw):
    with pytest.raises(EngineError):
        execute_sql(raw, "SELECT * FROM range(1000)", [], AnalysisConfig(max_result_rows=10))
    with pytest.raises(EngineError):
        execute_sql(
            raw, "SELECT repeat('x',1000000) AS value", [], AnalysisConfig(output_bytes=4096)
        )
    with pytest.raises(EngineError):
        execute_sql(
            raw,
            "SELECT sum(i*j) FROM range(100000000) x(i), range(100000000) y(j)",
            [],
            AnalysisConfig(wall_seconds=3, cpu_seconds=1),
        )


def test_kernel_filter_denies_files_network_and_exec_including_existing_thread():
    # Directly exercise the kernel boundary outside AST restrictions. TSYNC must cover an
    # already-created thread, preventing a library thread from escaping the main thread policy.
    worker = Path(__file__).parents[1] / "analyst_engine" / "analysis" / "worker.py"
    code = """import importlib.util, threading, socket, os, json
spec=importlib.util.spec_from_file_location('trusted',WORKER)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
event=threading.Event();out=[]
def attempts():
 event.wait()
 for label,fn in [('file',lambda:open('/etc/passwd')),('network',lambda:socket.socket()),('exec',lambda:os.execve('/usr/bin/true',['true'],{}))]:
  try: fn();out.append([label,False])
  except OSError: out.append([label,True])
t=threading.Thread(target=attempts);t.start();m.restrict_syscalls();event.set();t.join();print(json.dumps(out))
""".replace("WORKER", repr(str(worker)))
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, timeout=5)
    assert r.returncode == 0, r.stderr
    assert all(blocked for _, blocked in json.loads(r.stdout))


def test_provider_missing_key_and_second_stub(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(EngineError, match="GEMINI_API_KEY"):
        GeminiProvider().complete([{"role": "user", "content": "hi"}], {"type": "object"})
    with pytest.raises(EngineError, match="stub"):
        SecondProviderStub().complete([], {})
    assert FakeProvider([{"ok": True}]).complete([], {}) == '{"ok": true}'


def test_gemini_retries_without_sampling_controls(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-not-a-real-key")
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(429)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"ok":true}'}]}}],
                "usageMetadata": {"totalTokenCount": 12},
            },
        )

    delays = []
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        p = GeminiProvider(
            client=client, sleeper=delays.append, token_budget=20000, max_output_tokens=100
        )
        assert (
            p.complete(
                [{"role": "system", "content": "trusted"}, {"role": "user", "content": "data"}],
                {"type": "object"},
            )
            == '{"ok":true}'
        )
    assert len(requests) == 2 and delays == [1]
    assert "temperature" not in json.dumps(requests) and "topP" not in json.dumps(requests)
    assert p.remaining < 20000


def test_gemini_timeout_budget_and_errors(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-not-a-real-key")
    with pytest.raises(EngineError, match="token budget"):
        GeminiProvider(token_budget=1).complete([{"role": "user", "content": "hi"}], {})
    with pytest.raises(EngineError, match="prices"):
        GeminiProvider(cost_budget=1)
    with pytest.raises(EngineError, match="cost budget"):
        GeminiProvider(cost_budget="0.01", input_price="1", output_price="1").complete(
            [{"role": "user", "content": "hi"}], {}
        )

    def timeout(request):
        raise httpx.ReadTimeout("do not leak secrets", request=request)

    with httpx.Client(transport=httpx.MockTransport(timeout)) as client:
        with pytest.raises(EngineError, match="timeout") as e:
            GeminiProvider(client=client).complete([{"role": "user", "content": "hi"}], {})
    assert "secrets" not in str(e.value)


def test_external_grading_path_not_set_clear_skip():
    if not os.getenv("ANALYST_GRADING_BANK"):
        pytest.skip(
            "Module 5 external grading disabled: set ANALYST_GRADING_BANK to a bank outside the repository; run the one-shot script after freezing code."
        )
    # This test never reads the bank; only the dedicated final one-shot runner does.
    assert Path(os.environ["ANALYST_GRADING_BANK"]).resolve().is_absolute()


def test_sql_memory_bomb_is_cleanly_limited(raw):
    with pytest.raises(EngineError):
        execute_sql(
            raw,
            "SELECT list(i) AS value FROM range(1000000000) x(i)",
            [],
            AnalysisConfig(wall_seconds=3, cpu_seconds=1, sql_memory_mb=32),
        )
    assert raw["t0"].rows[0]["c0001"] == "12"
