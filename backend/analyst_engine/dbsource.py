"""Read-only import of one table from a PostgreSQL database that the HOST has set up.

Passwords never pass through this engine's API, the browser, or the data folder. The person who runs
the server defines connections as environment variables named ``ANALYST_DB_<NAME>`` whose value is a
connection URL (``postgresql://user:password@host:5432/dbname?sslmode=require``). Users only pick a
connection by name and a table from a list. There is no free-form SQL: the engine builds
``SELECT * FROM "schema"."table" LIMIT n`` itself from a validated name, inside a read-only
transaction with a statement timeout. Use a database role that can only SELECT the tables you want.
"""

from __future__ import annotations

import csv
import io
import os
import re
from urllib.parse import urlsplit

from .errors import EngineError
from .ingestion import Limits

PREFIX = "ANALYST_DB_"
NAME = re.compile(r"^[A-Z0-9_]{1,40}$")
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$ ]{0,62}$")
MAX_TABLES = 300


def _max_rows():
    try:
        return max(1, min(int(os.environ.get("ANALYST_DB_MAX_ROWS", "200000")), 2_000_000))
    except ValueError:
        return 200000


def _timeout_ms():
    try:
        return max(1000, min(int(os.environ.get("ANALYST_DB_TIMEOUT_SECONDS", "30")), 300)) * 1000
    except ValueError:
        return 30000


def connections():
    """Names only. Never the URL, never the password."""
    return sorted(
        k[len(PREFIX) :]
        for k, v in os.environ.items()
        if k.startswith(PREFIX) and v.strip() and NAME.match(k[len(PREFIX) :])
    )


def _dsn(name):
    if not isinstance(name, str) or not NAME.match(name) or name not in connections():
        raise EngineError("That database connection is not set up on this server.")
    url = os.environ[PREFIX + name].strip()
    parts = urlsplit(url)
    if parts.scheme not in ("postgresql", "postgres") or not parts.hostname:
        raise EngineError(
            "That connection is not a valid PostgreSQL address. Ask the person who runs the server."
        )
    return url


def _connect(name):
    try:
        import psycopg2
    except ImportError as exc:
        raise EngineError(
            "Database support is not installed on this server (pip install 'analyst-engine[database]')."
        ) from exc
    try:
        con = psycopg2.connect(
            _dsn(name), connect_timeout=10, application_name="analyst-engine-readonly"
        )
        con.set_session(readonly=True, autocommit=False)
        cur = con.cursor()
        cur.execute("SET LOCAL statement_timeout = %s", (_timeout_ms(),))
        return con
    except EngineError:
        raise
    except Exception as exc:  # message may contain the host; never the password
        raise EngineError(
            "Could not connect to the database. Check the connection with the person who runs the server."
        ) from exc


def tables(name):
    con = _connect(name)
    try:
        cur = con.cursor()
        cur.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_type IN ('BASE TABLE','VIEW') AND table_schema NOT IN ('pg_catalog','information_schema') "
            "AND has_table_privilege(quote_ident(table_schema) || '.' || quote_ident(table_name), 'SELECT') "
            "ORDER BY 1, 2 LIMIT %s",
            (MAX_TABLES,),
        )
        return [{"schema": s, "table": t} for s, t in cur.fetchall()]
    finally:
        con.rollback()
        con.close()


def _quote(part):
    if not isinstance(part, str) or not IDENT.match(part):
        raise EngineError("That table name is not allowed.")
    return '"' + part.replace('"', '""') + '"'


def fetch(name, schema, table, max_bytes):
    """Return (csv_bytes, filename, truncated). Stops at the row cap or the size limit."""
    cap = _max_rows()
    con = _connect(name)
    try:
        cur = con.cursor()
        cur.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s "
            "AND has_table_privilege(quote_ident(table_schema) || '.' || quote_ident(table_name), 'SELECT')",
            (schema, table),
        )
        if cur.fetchone() is None:
            raise EngineError("That table was not found, or this connection may not read it.")
        cur.execute(f"SELECT * FROM {_quote(schema)}.{_quote(table)} LIMIT {cap + 1}")  # noqa: S608
        header = [d[0] for d in cur.description]
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(header)
        n = 0
        truncated = False
        while True:
            rows = cur.fetchmany(2000)
            if not rows:
                break
            for r in rows:
                if n >= cap:
                    truncated = True
                    break
                w.writerow(["" if v is None else v for v in r])
                n += 1
            if truncated:
                break
            if buf.tell() > max_bytes:
                raise EngineError(
                    "That table is larger than the upload limit. Import a smaller table or view."
                )
        data = buf.getvalue().encode("utf-8")
        if len(data) > max_bytes:
            raise EngineError(
                "That table is larger than the upload limit. Import a smaller table or view."
            )
        return data, f"{table}.csv", truncated
    except EngineError:
        raise
    except Exception as exc:
        raise EngineError(
            "The database could not return that table (it may have timed out)."
        ) from exc
    finally:
        con.rollback()
        con.close()


def import_table(engine, name, schema, table, options, remember=False):
    from . import sources

    data, filename, truncated = fetch(name, schema, table, Limits.from_env().max_bytes)
    result = engine.ingest(data, filename, options, True)
    if remember:
        with engine.lock:
            for item in result["datasets"]:
                engine._put(
                    sources.LINK,
                    item["dataset_id"],
                    {"db": name, "schema": schema, "table": table, "fetched_at": sources._now()},
                    record_id=f"srclink-{item['dataset_id']}",
                )
    result["source"] = {
        "database": name,
        "table": f"{schema}.{table}",
        "remembered": bool(remember),
        "row_cap_reached": truncated,
    }
    if truncated:
        result["source"]["note"] = (
            f"Only the first {_max_rows()} rows were read (the server's row cap)."
        )
    return result
