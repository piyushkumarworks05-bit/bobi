"""One read-only SQLite query against a private copy of a reviewed table."""
from contextlib import closing
import re
import sqlite3
import time

from analyst_engine.product.service import ApiFailure


FUNCTIONS = frozenset("""abs avg count min max sum total round coalesce nullif ifnull
lower upper substr length trim ltrim rtrim date time datetime strftime julianday
unixepoch like glob instr typeof iif rank dense_rank row_number lag lead""".split())


def authorize(op, first, second, database, source):
    if op == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if op == sqlite3.SQLITE_READ and first in ("data","lookup") and database in ("main", None):
        return sqlite3.SQLITE_OK
    if op == sqlite3.SQLITE_FUNCTION and second in FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def column_names(table):
    columns, seen = [], set()
    for col in table.columns:
        base = col["name"].replace(chr(0), "").strip()[:128] or col["id"]
        name, index = base, 1
        while name.casefold() in seen:
            index += 1
            name = f"{base}_{index}"
        seen.add(name.casefold())
        columns.append(name)
    return columns


def populate(db, alias, table):
    columns = column_names(table)
    fields = ",".join('"' + name.replace('"','""') + '" TEXT' for name in columns)
    db.execute(f"CREATE TABLE {alias} ({fields})")
    keys = [col["id"] for col in table.columns]
    db.executemany(f"INSERT INTO {alias} VALUES (" + ",".join("?" for _ in keys) + ")",
                   ([row.get(key) for key in keys] for row in table.rows))


def query(table, statement="", lookup=None, *, explain=False):
    columns = column_names(table)
    if not statement:
        return {"columns": columns, "count": len(table.rows)}
    if not re.match(r"\s*(select|with)\b", statement, re.I):
        raise ApiFailure(422, "Use one read-only SELECT query against data.")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA trusted_schema=OFF")
        populate(db, "data", table)
        if lookup is not None:
            populate(db, "lookup", lookup)
        db.execute("PRAGMA query_only=ON")
        for key, limit in [("LENGTH", 262144), ("COLUMN", 160), ("EXPR_DEPTH", 32),
                           ("COMPOUND_SELECT", 3), ("VDBE_OP", 10000), ("VARIABLE_NUMBER", 0),
                           ("LIKE_PATTERN_LENGTH", 128), ("ATTACHED", 0)]:
            db.setlimit(getattr(sqlite3, "SQLITE_LIMIT_" + key), limit)
        db.set_authorizer(authorize)
        deadline = time.monotonic() + 2
        budget = 5000

        def stop():
            nonlocal budget
            budget -= 1
            return budget <= 0 or time.monotonic() >= deadline

        db.set_progress_handler(stop, 1000)
        try:
            cursor = db.execute(("EXPLAIN QUERY PLAN " if explain else "")+statement)
            labels = [c[0] for c in cursor.description]
            rows, size = [], 0
            for record in cursor:
                if len(rows) == 500:
                    return {"columns": labels, "rows": rows, "truncated": True}
                row = ["NULL" if value is None else str(value) for value in record]
                size += sum(len(v.encode("utf8")) + 4 for v in row)
                if size > 500000:
                    raise ApiFailure(422, "Result too large. Select fewer columns or rows.")
                rows.append(row)
            return {"columns": labels, "rows": rows, "truncated": False}
        except (sqlite3.Error, MemoryError, UnicodeError) as exc:
            if str(exc) == "interrupted":
                raise ApiFailure(422, "Query exceeded its work limit. Try a smaller query.") from exc
            raise ApiFailure(422, "Check your SELECT query. " + str(exc)[:180]) from exc
