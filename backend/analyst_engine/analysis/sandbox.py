"""Disposable copies and capped processes. Original DuckDB handles never enter a worker."""

from __future__ import annotations
import ast
import json
import os
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import duckdb
from ..errors import EngineError
from .sql import ident

IMPORTS = {"pandas", "numpy", "math", "statistics", "datetime"}
METHODS = {
    "DataFrame",
    "array",
    "sum",
    "mean",
    "min",
    "max",
    "count",
    "groupby",
    "agg",
    "to_dict",
    "sort_values",
    "reset_index",
    "head",
    "astype",
    "fillna",
    "items",
    "get",
    "append",
    "sqrt",
    "median",
    "date",
    "fromisoformat",
    "isoformat",
}


def validate_python(code):
    if len(code) > 24000:
        raise EngineError("Python code exceeds the limit.")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise EngineError("Invalid Python syntax.") from exc
    for node in ast.walk(tree):
        if isinstance(
            node,
            (
                ast.ClassDef,
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.Lambda,
                ast.With,
                ast.AsyncWith,
                ast.Try,
                ast.Raise,
                ast.Delete,
                ast.Global,
                ast.Nonlocal,
                ast.Yield,
                ast.Await,
            ),
        ):
            raise EngineError("Unsupported Python construct.")
        if isinstance(node, ast.Name) and (
            node.id.startswith("_")
            or node.id
            in {
                "open",
                "eval",
                "exec",
                "compile",
                "getattr",
                "setattr",
                "globals",
                "locals",
                "vars",
                "dir",
                "help",
                "input",
                "breakpoint",
                "memoryview",
                "type",
                "object",
            }
        ):
            raise EngineError("Python capability is not allowed.")
        if isinstance(node, ast.Attribute) and node.attr not in METHODS:
            raise EngineError("Python attribute is not on the allow-list.")
        if isinstance(node, ast.Import) and any(
            a.name not in IMPORTS or (a.asname or "").startswith("_") for a in node.names
        ):
            raise EngineError("Python import is not on the allow-list.")
        if isinstance(node, ast.ImportFrom):
            raise EngineError("Use explicit allow-listed module imports.")
    return tree


def run_worker(request, config, *, directory=None):
    request = {**request, "limits": config.model_dump()}
    payload = json.dumps(request, allow_nan=False).encode()
    if len(payload) > 25000000:
        raise EngineError("Worker input exceeds the local payload limit.")
    with tempfile.TemporaryDirectory(prefix="analysis-worker-", dir=directory) as temporary:
        env = {
            "PATH": "/usr/bin:/bin",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "MALLOC_ARENA_MAX": "1",
            "PYTHONHASHSEED": "0",
            "TZ": "UTC",
            "TMPDIR": temporary,
        }
        process = subprocess.Popen(
            [sys.executable, "-I", str(Path(__file__).with_name("worker.py"))],
            cwd=temporary,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        start = time.monotonic()
        streams = selectors.DefaultSelector()
        for stream, event, label in (
            (process.stdin, selectors.EVENT_WRITE, "input"),
            (process.stdout, selectors.EVENT_READ, "output"),
            (process.stderr, selectors.EVENT_READ, "error"),
        ):
            os.set_blocking(stream.fileno(), False)
            streams.register(stream, event, label)
        position, output, errors = 0, bytearray(), bytearray()
        try:
            while streams.get_map():
                if time.monotonic() - start > config.wall_seconds:
                    raise EngineError("Sandbox wall-time limit exceeded; worker killed.")
                for key, event in streams.select(timeout=0.05):
                    if key.data == "input":
                        try:
                            position += os.write(
                                key.fileobj.fileno(), payload[position : position + 65536]
                            )
                        except BrokenPipeError:
                            position = len(payload)
                        if position >= len(payload):
                            streams.unregister(key.fileobj)
                            key.fileobj.close()
                    else:
                        part = os.read(key.fileobj.fileno(), 65536)
                        if not part:
                            streams.unregister(key.fileobj)
                            key.fileobj.close()
                        else:
                            buffer = output if key.data == "output" else errors
                            buffer.extend(part)
                            if len(output) + len(errors) > config.output_bytes:
                                raise EngineError("Sandbox output limit exceeded; worker killed.")
            process.wait(timeout=max(0.01, config.wall_seconds - (time.monotonic() - start)))
            if process.returncode != 0:
                raise EngineError(
                    "Sandbox rejected or terminated the computation.",
                    details={
                        "worker_exit": process.returncode,
                        "diagnostic": output.decode(errors="replace")[:300],
                    },
                )
            try:
                value = json.loads(output)
            except (ValueError, TypeError) as exc:
                raise EngineError("Sandbox returned an invalid result.") from exc
            if "error" in value:
                raise EngineError("Sandbox computation failed.", details=value)
            return value["result"]
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=2)
            streams.close()
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream and not stream.closed:
                    stream.close()


def execute_sql(tables, code, parameters, config):
    with tempfile.TemporaryDirectory(prefix="analysis-copy-") as temporary:
        path = str(Path(temporary) / "approved.duckdb")
        connection = duckdb.connect(path, config={"threads": "1"})
        try:
            for alias, table in tables.items():
                columns = ["_row_id"] + [c["id"] for c in table.columns]
                connection.execute(
                    "CREATE TABLE "
                    + ident(alias)
                    + "("
                    + ",".join('"' + c + '" VARCHAR' for c in columns)
                    + ")"
                )
                if table.rows:
                    connection.executemany(
                        "INSERT INTO "
                        + ident(alias)
                        + " VALUES ("
                        + ",".join("?" for _ in columns)
                        + ")",
                        [[r.get(c) for c in columns] for r in table.rows],
                    )
        finally:
            connection.close()
        return run_worker(
            {"language": "sql", "database": path, "code": code, "parameters": parameters}, config
        )


def execute_python(tables, code, config):
    if not config.enable_python:
        raise EngineError("Python is disabled by default; SQL supports this plan.")
    validate_python(code)
    data = {
        a: [{k: v for k, v in r.items() if k != "_source_row"} for r in t.rows]
        for a, t in tables.items()
    }
    return run_worker({"language": "python", "code": code, "tables": data}, config)
