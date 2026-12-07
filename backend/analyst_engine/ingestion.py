"""Parse without cleaning. All scalar cells remain lossless text (or genuine null).

JSON object paths use RFC 6901 escaping; arrays stay in their original parent row.
CSV whitespace, leading zeroes, NA-like strings, blank records and duplicate headers
are retained. Numeric/date interpretations belong to later, approved steps.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook

from .errors import ClarificationRequired, EngineError


@dataclass(frozen=True)
class ImportOptions:
    encoding: str | None = None
    delimiter: str | None = None
    header: bool | None = None
    header_row: int = 1
    sheets: tuple[str, ...] | None = None
    record_path: str = ""  # JSON Pointer, e.g. /payload/records

    def __post_init__(self):
        if self.header is not None and type(self.header) is not bool:
            raise EngineError("header must be true, false or null, never a string.")
        if type(self.header_row) is not int or self.header_row < 1:
            raise EngineError("header_row must be an integer of at least 1.")
        for value in (self.encoding, self.delimiter):
            if value is not None and not isinstance(value, str):
                raise EngineError("encoding and delimiter must be strings or null.")
        if not isinstance(self.record_path, str):
            raise EngineError("record_path must be a string.")
        if self.sheets is not None and (
            not isinstance(self.sheets, (tuple, list))
            or not all(isinstance(s, str) for s in self.sheets)
        ):
            raise EngineError("sheets must be a list or tuple of sheet names.")


@dataclass(frozen=True)
class Limits:
    """Import caps. Defaults can be raised with ANALYST_MAX_* environment variables.

    Parsing holds every cell in memory, so the caps protect the server rather than being a
    product promise; see docs/LIMITS.md for measured memory/time at each default.
    """

    max_bytes: int = 100_000_000
    max_expanded_bytes: int = 400_000_000
    max_rows: int = 500_000
    max_columns: int = 1_000
    max_cells: int = 4_000_000  # rows x columns; memory scales with cells, not rows alone
    max_json_depth: int = 40

    @classmethod
    def from_env(cls):
        import os

        values = {}
        for name in (
            "max_bytes",
            "max_expanded_bytes",
            "max_rows",
            "max_columns",
            "max_cells",
            "max_json_depth",
        ):
            raw = os.getenv("ANALYST_" + name.upper())
            if raw is None or not raw.strip():
                continue
            try:
                number = int(raw.replace("_", ""))
            except ValueError as exc:
                raise EngineError(f"ANALYST_{name.upper()} must be a whole number.") from exc
            if number < 1:
                raise EngineError(f"ANALYST_{name.upper()} must be at least 1.")
            values[name] = number
        if "max_cells" not in values:
            values["max_cells"] = memory_safe_cells(cls.max_cells)
        return cls(**values)


# Measured on the 0.4.0 scale run: peak memory is about 440 bytes per cell
# (1.74 GB at 4,000,000 cells), with roughly 0.3 GB of fixed overhead. The
# default cap budgets 800 bytes per cell so one analysis leaves room for
# other users on the same machine.
BYTES_PER_CELL_BUDGET = 800
FIXED_OVERHEAD_BYTES = 300_000_000
MIN_SAFE_CELLS = 250_000


def available_memory_bytes():
    """Memory this process may use: the container limit if any, else the machine."""
    import os

    best = None
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            raw = open(path).read().strip()
        except OSError:
            continue
        if raw.isdigit() and 0 < int(raw) < 1 << 50:
            best = int(raw)
            break
    try:
        machine = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        machine = None
    candidates = [v for v in (best, machine) if v]
    return min(candidates) if candidates else None


def memory_safe_cells(ceiling):
    available = available_memory_bytes()
    if not available:
        return ceiling
    usable = max(available - FIXED_OVERHEAD_BYTES, 0)
    return max(MIN_SAFE_CELLS, min(ceiling, usable // BYTES_PER_CELL_BUDGET))


@dataclass
class RawTable:
    name: str
    columns: list[dict]
    rows: list[dict]
    interpretations: list[str] = field(default_factory=list)
    structural_flags: list[dict] = field(default_factory=list)


@dataclass
class ImportBundle:
    filename: str
    sha256: str
    options: dict
    tables: list[RawTable]


def _encoding_details(data: bytes) -> dict:
    """Offer each plausible encoding with a short preview so the person can pick by sight."""
    previews = {}
    for name in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data[:4000].decode(name, errors="strict")
        except UnicodeError:
            continue
        lines = [line[:120] for line in text.splitlines()[:3]]
        if lines and not any(ord(ch) < 9 for ch in text):
            previews[name] = lines
    # Windows exports are far more often cp1252 than anything else when UTF-8 fails.
    default = next((n for n in ("cp1252", "latin-1") if n in previews), None)
    return {
        "question": "encoding",
        "suggestions": ["utf-8-sig", "cp1252", "latin-1"],
        "suggested_default": default,
        "previews": previews,
        "looks_binary": not previews,
    }


def _decode(data: bytes, encoding: str | None) -> tuple[str, str]:
    if encoding is None:
        encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        return data.decode(encoding, errors="strict"), encoding
    except (UnicodeError, LookupError) as exc:
        raise ClarificationRequired(
            "The encoding is uncertain. Choose the source encoding; no replacement characters used.",
            details=_encoding_details(data),
        ) from exc


def require_rows(bundle):
    """Product-level rule: a file with no data rows is refused with a plain message.

    The parser itself still returns empty tables so the core can reason about them.
    """
    if bundle is None or not any(table.rows for table in bundle.tables):
        raise EngineError(
            "The file has no data rows. Upload a file with column names and at least one row of data."
        )


def _delimiter_details(text: str) -> dict:
    """Rank candidate delimiters by how consistently they split the first lines."""
    sample = [line for line in text[:20000].splitlines() if line.strip()][:40]
    ranked = []
    for d in (",", ";", "\t", "|"):
        counts = [line.count(d) for line in sample]
        if not counts or max(counts) == 0:
            continue
        common = max(set(counts), key=counts.count)
        agree = counts.count(common) / len(counts)
        ranked.append((agree, common, d))
    ranked.sort(reverse=True)
    previews = {}
    for agree, common, d in ranked[:3]:
        previews[d] = [line[:120].replace(d, " | ") for line in sample[:3]]
    return {
        "question": "delimiter",
        "suggestions": [",", ";", "\t", "|"],
        "suggested_default": ranked[0][2] if ranked and ranked[0][0] >= 0.6 else None,
        "previews": previews,
    }


def _columns(names: list[str | None], kinds: list[set] | None = None) -> list[dict]:
    return [
        {
            "id": f"c{i + 1:04d}",
            "name": n,
            "position": i + 1,
            "source_kinds": sorted(kinds[i]) if kinds else ["text"],
            "declared_type": "raw",
        }
        for i, n in enumerate(names)
    ]


def _header_flags(names):
    flags = []
    if any(n is None or not n.strip() for n in names):
        flags.append(
            {"code": "blank_headers", "message": "Blank names preserved using internal IDs."}
        )
    if len(names) != len(set(names)):
        flags.append({"code": "duplicate_headers", "message": "Duplicate names have distinct IDs."})
    return flags


_DIGIT = re.compile(r"\d")
_LETTER = re.compile(r"[^\W\d_]")


def _shape(text):
    """Pattern of a value: digits become 9, letters become a (T00190 -> a99999)."""
    return _LETTER.sub("a", _DIGIT.sub("9", text.strip()))


def _header_data_like(header, rows, sample=200):
    """Names in the selected header row that look like ordinary data values.

    A real header (txn_id, amount) rarely repeats as a value in its own column or shares the
    pattern of the values below it. A data row used as the header (T00190, U042, 1000) does.
    This only reports a clue; it never changes or rejects the import.
    """
    rows = rows[:sample]
    if len(rows) < 3:
        return [], 0
    suspects, nonblank = [], 0
    for i, cell in enumerate(header):
        text = "" if cell is None else str(cell).strip()
        if not text:
            continue
        nonblank += 1
        values = [str(r[i]).strip() for r in rows if r[i] is not None and str(r[i]).strip()]
        if len(values) < 3:
            continue
        repeats = any(v == text for v in values)
        same_shape = (
            any(ch.isdigit() for ch in text)
            and sum(_shape(v) == _shape(text) for v in values) / len(values) >= 0.5
        )
        if repeats or same_shape:
            suspects.append(text)
    return suspects, nonblank


def _check_cells(rows, columns, limits):
    if rows * columns > limits.max_cells:
        raise EngineError(
            f"Cell limit exceeded ({rows:,} rows x {columns:,} columns). "
            "Raise ANALYST_MAX_CELLS if the server has the memory, or import fewer columns."
        )


def _tabular(name, records, source_rows, options, limits, interpretations):
    if options.header is None:
        raise ClarificationRequired(
            "Does the selected row contain column names? Confirm before importing.",
            details={
                "question": "header",
                "suggested_default": True,
                "preview": records[:5],
                "table": name,
            },
        )
    if not records:
        return RawTable(name, [], [], interpretations, [{"code": "empty_table"}])
    width = max(len(r) for r in records)
    if width > limits.max_columns:
        raise EngineError("Column limit exceeded.")
    # CSV ragged records are rejected before this function; Excel trailing cells are null.
    padded = [r + [None] * (width - len(r)) for r in records]
    extra_flags = []
    skipped = options.header_row - 1
    if skipped > 0:
        extra_flags.append(
            {
                "code": "leading_rows_skipped",
                "message": f"{skipped} row(s) above the selected first row were not imported. "
                "Confirm that none of them is data.",
                "skipped_rows": skipped,
            }
        )
    if options.header:
        suspects, nonblank = _header_data_like(padded[0], padded[1:])
        if len(suspects) >= 2 and len(suspects) >= 0.4 * nonblank:
            extra_flags.append(
                {
                    "code": "header_looks_like_data",
                    "message": "The selected header row looks like data, not column names: "
                    f"{', '.join(repr(x) for x in suspects[:4])} also look like ordinary values "
                    "in their columns. If the real column names are on an earlier row, "
                    "re-import with the first row set to that row.",
                    "values": suspects[:10],
                }
            )
        names = [None if c is None else str(c) for c in padded[0]]
        padded, source_rows = padded[1:], source_rows[1:]
    else:
        names = [f"column_{i + 1}" for i in range(width)]
    if len(padded) > limits.max_rows:
        raise EngineError("Row limit exceeded.")
    _check_cells(len(padded), width, limits)
    cols = _columns(names)
    rows = [
        {
            "_row_id": f"r{i + 1:08d}",
            "_source_row": str(src),
            **{c["id"]: value for c, value in zip(cols, row)},
        }
        for i, (row, src) in enumerate(zip(padded, source_rows))
    ]
    return RawTable(name, cols, rows, interpretations, _header_flags(names) + extra_flags)


def _csv(data, options, limits):
    text, encoding = _decode(data, options.encoding)
    delimiter = options.delimiter
    if delimiter is not None and (len(delimiter) != 1 or delimiter in '\r\n"'):
        raise EngineError("Choose one delimiter character other than a quote or newline.")
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:65536], delimiters=",;\t|").delimiter
        except csv.Error as exc:
            if any(d in text for d in ",;\t|"):
                raise ClarificationRequired(
                    "The delimiter is uncertain. Select it explicitly.",
                    details=_delimiter_details(text),
                ) from exc
            delimiter = ","
    records, source_rows = [], []
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        for record in reader:
            source_rows.append(reader.line_num)  # last physical line for a multiline record
            records.append(record)
            if len(records) > limits.max_rows + options.header_row:
                raise EngineError("Row limit exceeded.")
    except csv.Error as exc:
        raise EngineError(f"Malformed CSV at physical line {reader.line_num}: {exc}") from exc
    if records and options.header_row > len(records):
        raise EngineError("The selected first row is beyond the end of the file.")
    records, source_rows = records[options.header_row - 1 :], source_rows[options.header_row - 1 :]
    if records:
        expected = len(records[0])
        bad = [src for row, src in zip(records, source_rows) if len(row) != expected]
        if bad:
            raise ClarificationRequired(
                "Some records have different field counts. No rows were skipped or padded.",
                details={
                    "question": "ragged_records",
                    "source_rows": bad,
                    "expected_fields": expected,
                    "suggested_default": "repair source or delimiter",
                },
            )
    return [
        _tabular(
            "data",
            records,
            source_rows,
            options,
            limits,
            [
                f"Encoding: {encoding}; delimiter: {delimiter!r}; header: {options.header}; "
                f"first selected row: {options.header_row}. Empty fields remain empty strings; "
                "NA, N/A and NULL remain literal text; whitespace is preserved."
            ],
        )
    ]


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EngineError(f"Duplicate JSON key {key!r}; refusing to discard either value.")
        result[key] = value
    return result


def _pointer_token(token):
    return str(token).replace("~", "~0").replace("/", "~1")


def _json_text(value):
    # Decimal stays a JSON number, including in arrays. No float conversion.
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return "[" + ",".join(_json_text(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k) + ":" + _json_text(v) for k, v in value.items()) + "}"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _flatten(value, limits, prefix="", depth=0):
    if depth > limits.max_json_depth:
        raise EngineError("JSON nesting limit exceeded.")
    if isinstance(value, dict) and value:
        result = {}
        for key, child in value.items():
            result.update(_flatten(child, limits, prefix + "/" + _pointer_token(key), depth + 1))
        return result
    return {prefix: value}


def _check_depth(value, limit, depth=0):
    if depth > limit:
        raise EngineError("JSON nesting limit exceeded.")
    if isinstance(value, (dict, list)):
        for v in value.values() if isinstance(value, dict) else value:
            _check_depth(v, limit, depth + 1)


def _json(data, options, limits):
    text, encoding = _decode(data, options.encoding)
    try:
        obj = json.loads(
            text,
            parse_float=Decimal,
            object_pairs_hook=_unique_object,
            parse_constant=lambda x: (_ for _ in ()).throw(
                EngineError(f"Nonstandard JSON number: {x}")
            ),
        )
        _check_depth(obj, limits.max_json_depth)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise EngineError(f"Invalid or excessively nested JSON: {exc}") from exc
    if options.record_path:
        if not options.record_path.startswith("/"):
            raise EngineError("record_path must be a JSON Pointer beginning with /.")
        try:
            for token in options.record_path[1:].split("/"):
                token = token.replace("~1", "/").replace("~0", "~")
                obj = obj[int(token)] if isinstance(obj, list) else obj[token]
        except (KeyError, ValueError, IndexError, TypeError) as exc:
            raise EngineError("record_path does not exist.") from exc
    is_collection = isinstance(obj, list)
    if isinstance(obj, dict):
        records = [obj]
    elif isinstance(obj, list) and all(isinstance(x, dict) for x in obj):
        records = obj
    else:
        raise ClarificationRequired(
            "Select an object or list of objects with record_path.",
            details={"question": "record_path"},
        )
    sources = [
        options.record_path + "/" + str(i) if is_collection else options.record_path or "$"
        for i in range(len(records))
    ]
    return [
        _json_table(
            records,
            sources,
            limits,
            f"Encoding: {encoding}; selected JSON Pointer: {options.record_path!r}. "
            "Objects flattened using escaped JSON Pointer names. Arrays preserved as JSON "
            "in the parent row, never exploded. Missing fields and JSON null are null; "
            "their original distinction remains in the original file. Source row is a "
            "JSON Pointer to the record ($ denotes the root object).",
        )
    ]


def _json_table(records, sources, limits, interpretation):
    if len(records) > limits.max_rows:
        raise EngineError("Row limit exceeded.")
    flattened = [_flatten(r, limits) for r in records]
    paths = list(dict.fromkeys(k for row in flattened for k in row))
    if len(paths) > limits.max_columns:
        raise EngineError("Column limit exceeded.")
    _check_cells(len(records), len(paths), limits)
    kinds = [set() for _ in paths]
    rows = []
    for i, row in enumerate(flattened):
        cells = {}
        for j, path in enumerate(paths):
            v = row.get(path)
            kind = (
                "null"
                if v is None
                else "structured"
                if isinstance(v, (dict, list))
                else "boolean"
                if isinstance(v, bool)
                else "number"
                if isinstance(v, (Decimal, int))
                else "text"
            )
            kinds[j].add(kind)
            cells[f"c{j + 1:04d}"] = (
                None if v is None else v if isinstance(v, str) else _json_text(v)
            )
        rows.append({"_row_id": f"r{i + 1:08d}", "_source_row": sources[i], **cells})
    return RawTable("data", _columns(paths, kinds), rows, [interpretation])


def _jsonl(data, options, limits):
    """One JSON object per line (JSONL / NDJSON). Blank lines are skipped, never invalid ones."""
    text, encoding = _decode(data, options.encoding)
    records, sources = [], []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(
                line,
                parse_float=Decimal,
                object_pairs_hook=_unique_object,
                parse_constant=lambda x: (_ for _ in ()).throw(
                    EngineError(f"Nonstandard JSON number: {x}")
                ),
            )
            _check_depth(value, limits.max_json_depth)
        except (json.JSONDecodeError, RecursionError) as exc:
            raise EngineError(f"Invalid JSON on line {number}: {exc}") from exc
        if not isinstance(value, dict):
            raise EngineError(f"Line {number} is not a JSON object; no rows were skipped.")
        records.append(value)
        sources.append(f"line {number}")
        if len(records) > limits.max_rows:
            raise EngineError("Row limit exceeded.")
    if not records:
        return [RawTable("data", [], [], [], [{"code": "empty_table"}])]
    return [
        _json_table(
            records,
            sources,
            limits,
            f"Encoding: {encoding}; JSON Lines, one object per non-blank line. Objects flattened "
            "using escaped JSON Pointer names. Arrays preserved as JSON in the row. Source row "
            "is the physical line number.",
        )
    ]


def _excel(data, options, limits):
    try:
        with ZipFile(io.BytesIO(data)) as z:
            if sum(x.file_size for x in z.infolist()) > limits.max_expanded_bytes:
                raise EngineError("Expanded workbook exceeds the size limit.")
        wb = load_workbook(io.BytesIO(data), read_only=False, data_only=False, keep_links=False)
    except (BadZipFile, OSError, ValueError, KeyError) as exc:
        raise EngineError(f"Cannot read workbook: {exc}") from exc
    try:
        selected = options.sheets if options.sheets is not None else tuple(wb.sheetnames)
        if len(set(selected)) != len(selected) or any(n not in wb.sheetnames for n in selected):
            raise EngineError("Select unique, existing sheet names.")
        if not selected:
            raise EngineError("Select at least one sheet.")
        tables = []
        for name in selected:
            ws = wb[name]
            if options.header_row > ws.max_row:
                raise EngineError("The selected first row is beyond the end of the sheet.")
            if (
                ws.max_row > limits.max_rows + options.header_row
                or ws.max_column > limits.max_columns
            ):
                raise EngineError("Workbook sheet dimensions exceed limits.")
            records, src, formula_cells, numeric_cells = [], [], [], []
            for row in ws.iter_rows(min_row=options.header_row):
                values = []
                for cell in row:
                    v = cell.value
                    if cell.data_type == "f":
                        formula_cells.append(cell.coordinate)
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        numeric_cells.append(cell.coordinate)
                    values.append(
                        None
                        if v is None
                        else v.isoformat()
                        if isinstance(v, (date, datetime, time))
                        else str(v)
                    )
                records.append(values)
                src.append(row[0].row)
            table = _tabular(
                name,
                records,
                src,
                options,
                limits,
                [
                    f"Sheet {name!r}, state {ws.sheet_state}, header: {options.header}, "
                    f"first selected row: {options.header_row}. Excel underlying values used; "
                    "display number formats do not change values. Formulas kept as text, "
                    "never evaluated. Merged ranges are not filled down."
                ],
            )
            if formula_cells:
                table.structural_flags.append(
                    {
                        "code": "excel_formulas",
                        "cells": formula_cells,
                        "message": "Formulas are unresolved text, not results.",
                    }
                )
            if numeric_cells:
                table.structural_flags.append(
                    {
                        "code": "excel_numeric_display",
                        "message": "Numeric cells use underlying values; "
                        "Excel display formats (e.g. 0000) are not applied.",
                    }
                )
            if ws.merged_cells.ranges:
                table.structural_flags.append(
                    {"code": "merged_cells", "ranges": [str(r) for r in ws.merged_cells.ranges]}
                )
            tables.append(table)
        return tables
    finally:
        wb.close()


def _xls(data, options, limits):
    """Legacy binary .xls. Values only: formulas are never available, only their last results."""
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise EngineError("This file is not a legacy .xls workbook; check the extension.")
    try:
        import xlrd

        wb = xlrd.open_workbook(file_contents=data, on_demand=True, formatting_info=False)
    except Exception as exc:  # xlrd raises several unrelated error types for bad files
        raise EngineError(f"Cannot read legacy workbook: {exc}") from exc
    try:
        names = wb.sheet_names()
        selected = options.sheets if options.sheets is not None else tuple(names)
        if len(set(selected)) != len(selected) or any(n not in names for n in selected):
            raise EngineError("Select unique, existing sheet names.")
        if not selected:
            raise EngineError("Select at least one sheet.")
        tables = []
        for name in selected:
            ws = wb.sheet_by_name(name)
            if options.header_row > ws.nrows:
                raise EngineError("The selected first row is beyond the end of the sheet.")
            if ws.nrows > limits.max_rows + options.header_row or ws.ncols > limits.max_columns:
                raise EngineError("Workbook sheet dimensions exceed limits.")
            records, src, error_cells = [], [], []
            for r in range(options.header_row - 1, ws.nrows):
                values = []
                for c in range(ws.ncols):
                    cell = ws.cell(r, c)
                    t, v = cell.ctype, cell.value
                    if t in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        values.append(None)
                    elif t == xlrd.XL_CELL_DATE:
                        try:
                            values.append(
                                xlrd.xldate.xldate_as_datetime(v, wb.datemode).isoformat()
                            )
                        except (xlrd.xldate.XLDateError, OverflowError, ValueError):
                            values.append(str(v))
                    elif t == xlrd.XL_CELL_BOOLEAN:
                        values.append("True" if v else "False")
                    elif t == xlrd.XL_CELL_ERROR:
                        error_cells.append(f"{xlrd.formula.colname(c)}{r + 1}")
                        values.append(xlrd.error_text_from_code.get(v, "#ERROR"))
                    elif t == xlrd.XL_CELL_NUMBER:
                        values.append(
                            str(int(v)) if float(v).is_integer() and abs(v) < 1e15 else repr(v)
                        )
                    else:
                        values.append(str(v))
                records.append(values)
                src.append(r + 1)
            table = _tabular(
                name,
                records,
                src,
                options,
                limits,
                [
                    f"Legacy .xls sheet {name!r}, header: {options.header}, first selected row: "
                    f"{options.header_row}. Stored cell values used; display formats are not "
                    "applied. Merged ranges are not filled down."
                ],
            )
            table.structural_flags.append(
                {
                    "code": "xls_values_only",
                    "message": "Legacy .xls provides stored values only; formulas, if any, cannot "
                    "be inspected. Convert to .xlsx if formula text matters.",
                }
            )
            if error_cells:
                table.structural_flags.append({"code": "excel_error_cells", "cells": error_cells})
            tables.append(table)
        return tables
    finally:
        wb.release_resources()


def _parquet(data, options, limits):
    """Parquet via DuckDB. Every scalar is stored as its exact text form; nested values as JSON."""
    import os
    import tempfile

    import duckdb

    if data[:4] != b"PAR1":
        raise EngineError("This file is not a Parquet file; check the extension.")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "in.parquet")
        with open(path, "wb") as handle:
            handle.write(data)
        con = duckdb.connect(":memory:")
        try:
            count = con.execute("SELECT count(*) FROM read_parquet(?)", [path]).fetchone()[0]
            described = con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [path]).fetchall()
            if count > limits.max_rows:
                raise EngineError("Row limit exceeded.")
            if len(described) > limits.max_columns:
                raise EngineError("Column limit exceeded.")
            names = [d[0] for d in described]
            quoted = ", ".join('CAST("' + n.replace('"', '""') + '" AS VARCHAR)' for n in names)
            result = con.execute(f"SELECT {quoted} FROM read_parquet(?)", [path]).fetchall()
        except duckdb.Error as exc:
            raise EngineError(f"Cannot read Parquet file: {exc}") from exc
        finally:
            con.close()
    records = [list(row) for row in result]
    options = ImportOptions(**{**asdict(options), "header": True, "header_row": 1})
    table = _tabular(
        "data",
        [names, *records],
        list(range(1, len(records) + 2)),
        options,
        limits,
        [
            "Parquet file; column names come from the schema. Values are their exact text "
            "form; nested structures are text. Nulls remain null."
        ],
    )
    # The schema header is authoritative, so a data-like header warning would be noise.
    table.structural_flags = [
        f for f in table.structural_flags if f.get("code") != "header_looks_like_data"
    ]
    return [table]


def ingest_bytes(
    data: bytes, filename: str, options: ImportOptions | None = None, limits: Limits | None = None
) -> ImportBundle:
    options, limits = options or ImportOptions(), limits or Limits.from_env()
    if len(data) > limits.max_bytes:
        raise EngineError("File exceeds the upload size limit.")
    if options.header_row < 1:
        raise EngineError("header_row must be at least 1.")
    suffix = Path(filename).suffix.lower()
    handlers = {
        ".csv": _csv,
        ".tsv": _csv,
        ".json": _json,
        ".jsonl": _jsonl,
        ".ndjson": _jsonl,
        ".xlsx": _excel,
        ".xlsm": _excel,
        ".xls": _xls,
        ".parquet": _parquet,
    }
    if suffix not in handlers:
        raise EngineError(
            "Supported files: CSV, TSV, JSON, JSONL/NDJSON, XLSX, XLSM, XLS and Parquet."
        )
    tables = handlers[suffix](data, options, limits)
    return ImportBundle(
        Path(filename).name, hashlib.sha256(data).hexdigest(), asdict(options), tables
    )


def ingest_file(path: str | Path, options=None, limits=None) -> ImportBundle:
    path = Path(path)
    limits = limits or Limits.from_env()
    if path.stat().st_size > limits.max_bytes:
        raise EngineError("File exceeds the upload size limit.")
    return ingest_bytes(path.read_bytes(), path.name, options, limits)
