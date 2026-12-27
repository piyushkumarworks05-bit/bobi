"""Windows-only transport for the engine's approved, compiler-generated SQL."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import FunctionType


def execute_approved(engine, question_id, actor, provider, *, replay=False):
    if sys.platform != "win32":
        return engine.execute(question_id, actor, True, provider)

    from analyst_engine.errors import EngineError
    from analyst_engine.analysis.sql import validate_sql
    from analyst_engine.analysis.sandbox import execute_sql

    # Bind dependencies only to this call. Never patch shared engine modules.
    def bind(fn, **dependencies):
        if not dependencies.keys() <= set(fn.__code__.co_names):
            raise EngineError("Unexpected engine SQL interface.")
        return FunctionType(fn.__code__, {**fn.__globals__, **dependencies},
                            fn.__name__, fn.__defaults__, fn.__closure__)

    def worker(request, config):
        payload = json.dumps({**request, "limits": config.model_dump()}, allow_nan=False).encode()
        if len(payload) > 25_000_000:
            raise EngineError("Query input too large.")
        with tempfile.TemporaryDirectory() as root:
            env = {"SystemRoot": os.environ["SystemRoot"], "TEMP": root, "TMP": root,
                   "OPENBLAS_NUM_THREADS": "1"}
            try:
                result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve())],
                                        input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        cwd=root, env=env, timeout=config.wall_seconds, check=True)
                return json.loads(result.stdout)
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                raise EngineError("SQL worker failed or exceeded its limits.") from exc

    def sql(tables, code, params, config):
        # Never send generated text to this worker, even when AST-equivalent.
        record=engine._get(question_id,"question")
        if record.get("module")==6:
            canonical=next((q["sql"] for q in record["queries"]
                            if q["parameters"]==params and validate_sql(q["sql"],q["sql"])==code),None)
            if canonical is None:
                raise EngineError("Unexpected comparison SQL.")
        else:
            canonical=record["canonical_sql"]
        validate_sql(code, canonical)
        return bind(execute_sql, run_worker=worker)(tables, canonical, params, config)

    def reject_python(*args):
        raise EngineError("This worker supports SQL only.")

    from analyst_engine.analysis.service import AnalysisEngine
    if engine._get(question_id, "question").get("module") == 6:
        from analyst_engine.analysis.broad_service import AnalysisEngine as Broad
        if replay:
            return bind(Broad.rerun,execute_sql=sql)(engine,question_id,actor)
        return bind(Broad.execute,execute_sql=sql)(engine,question_id,actor,True,provider)
    execute = bind(AnalysisEngine.execute, execute_sql=sql, execute_python=reject_python)
    return execute(engine, question_id, actor, True, provider)


def main():
    import duckdb
    request = json.load(sys.stdin)
    limits = request["limits"]
    with duckdb.connect(request["database"], read_only=True, config={
        "enable_external_access": "false", "allow_unsigned_extensions": "false",
        "autoinstall_known_extensions": "false", "autoload_known_extensions": "false",
        "threads": "1", "max_temp_directory_size": "0B",
        "memory_limit": str(min(limits["sql_memory_mb"], limits["memory_mb"] // 3)) + "MB",
    }) as db:
        db.execute("SET lock_configuration = true")
        cursor = db.execute(request["code"], request["parameters"])
        names = [col[0] for col in cursor.description]
        rows = cursor.fetchmany(limits["max_result_rows"] + 1)
        if len(rows) > limits["max_result_rows"]:
            raise ValueError("Row limit")
        output = json.dumps([dict(zip(names, row)) for row in rows], default=str, allow_nan=False)
        if len(output) > limits["output_bytes"]:
            raise ValueError("Output limit")
        sys.stdout.write(output)


if __name__ == "__main__":
    main()
