"""Ask your data: a plain question in, a checked answer out.

Every answer goes through the engine's own question path. The AI model only reads the question
into a plan (which confirmed measure, which grouping) and picks fixed sentence shapes for the
explanation; every number is computed locally, recomputed independently and checked before it is
shown. If a check fails, no number is shown.

Two things happen without a separate review screen, because the user has already reviewed and
confirmed their data before Ask opens:
- The first question sets up the measures the engine may use (quick start: plain totals and counts
  over all rows, no filters or currencies guessed). They are recorded in the audit log.
- Asking a question counts as approving the plan it produced. The reply always says how the
  question was read, so a wrong reading is visible.
"""

from decimal import Decimal, InvalidOperation

from ..analysis import quick
from ..analysis.verify import TOKEN
from ..errors import EngineError
from ..profiling import profile
from . import formatting as fmt

ALIAS = "data"
TABLE_ROWS = 50
CHART_MAX = 24
EVIDENCE_ROWS = 50
KEEP_EVIDENCE = 20
SUGGESTIONS = 4

ASK_OFF = (
    "Ask isn't switched on yet: no AI key has been added on the server. "
    "Insights and Dashboard work without it."
)
NOT_SURE = "I couldn't answer that safely, so I'm not showing a number."
VERIFY_FAILED = (
    "The checks on this answer didn't pass, so I'm not showing a number. "
    "Try asking it another way."
)
SET_UP_FAILED = "I couldn't set up this project for questions"
UNREACHABLE = "I couldn't reach the AI service just now. Nothing was changed; try again in a minute."
BUSY_WORDS = ("rate limited", "timed out", "timeout", "network", "returned HTTP")
PRELIMINARY = "This is preliminary: something that affects it is still open in your data review."


def reply(text, *, table=None, chart=None, label=None, evidence_url=None):
    return {"text": text, "table": table, "chart": chart, "label": label,
            "evidence_url": evidence_url}


def currency(p):
    """The currency the user picked in review, as insights uses it."""
    for q in p.get("questions", []):
        if q["id"] == "q_currency":
            return (q.get("answer") or {}).get("option_id") or "NONE"
    return "NONE"


# ------------------------------------------------------------------ setup


def link(engine, p, actor):
    """The engine analysis project for this BOBI project, set up for the verified version."""
    dataset, version = p["dataset_id"], p["verified_version"]
    current = p.get("analysis") or {}
    if current.get("dataset_id") != dataset:
        record = engine.create_project((p.get("name") or "BOBI project")[:200], {ALIAS: dataset}, actor)
        current = {"project": record["id"], "dataset_id": dataset}
        p["analysis"] = current
    if current.get("version") != version:
        result = quick.apply(engine, current["project"], actor, True, approve_versions=True)
        if result["failed"] and not result["applied"]:
            raise EngineError(result["failed"][0]["error"])
        current["version"] = version
    return current["project"]


def suggestions(engine, p):
    """Starter questions built from the verified columns, worded without engine aliases."""
    if "ask_suggestions" not in p:
        table = engine.read_table(p["dataset_id"], p["verified_version"])
        found = quick._question_items({ALIAS: profile(table)})
        p["ask_suggestions"] = [q.replace(f" in {ALIAS}?", "?") for q in found][:SUGGESTIONS]
    return p["ask_suggestions"]


# ------------------------------------------------------------------ answer


def _number(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _measure(record):
    used = (record.get("definitions_used") or [{}])[0].get("spec") or {}
    name = str(used.get("name") or "Value").replace(f" · {ALIAS}", "")
    return name, used.get("aggregate") == "count"


def _formatter(record, cur):
    _, whole = _measure(record)

    def show(value):
        n = _number(value)
        if n is None:
            return "(blank)" if value is None else str(value)
        return fmt.count(n, cur) if whole else fmt.plain(n, 2, cur)

    return show


def _group(value):
    return "(blank)" if value in (None, "") else str(value)


def _fact(ref, value, show, cur):
    if ref.startswith("accounting."):
        n = _number(value)
        return fmt.count(n, cur) if n is not None else str(value)
    if ref.endswith(".value"):
        return show(value)
    return _group(value)


def _claims(record, show, cur):
    facts = record.get("facts") or {}
    template = (record.get("explanation_template") or {}).get("claims") or []
    out = []
    for claim in template:
        text = TOKEN.sub(lambda m: _fact(m[1], facts.get(m[1]), show, cur), claim["text"])
        out.append((claim["label"], text))
    if not out:
        out = [(c["label"], c["text"]) for c in record.get("claims") or []]
    return out


def _group_names(record, table):
    names = {c["id"]: c["name"] for c in table.columns}
    plan = record.get("plan") or {}
    return [names.get(g.split(".", 1)[-1], g.split(".", 1)[-1]) for g in plan.get("group_by", [])]


def _evidence(p, record, table):
    accounting = record.get("row_accounting") or {}
    wanted = []
    for group in accounting.get("lineage") or []:
        for ids in group.get("row_ids") or []:
            rid = ids.get(ALIAS) if isinstance(ids, dict) else ids
            if rid is not None:
                wanted.append(rid)
    if not wanted:
        return None
    live = {r["_row_id"]: r for r in table.rows}
    rows = [live[r] for r in dict.fromkeys(wanted) if r in live]
    if not rows:
        return None
    key = f"ask_{record['id']}"
    evidence = p.setdefault("evidence", {})
    evidence[key] = {
        "columns": [c["name"] for c in table.columns],
        "rows": [["" if r[c["id"]] is None else str(r[c["id"]]) for c in table.columns]
                 for r in rows[:EVIDENCE_ROWS]],
        "note": f"Rows behind: {record['question']}"
        + (f" (first {EVIDENCE_ROWS} of {fmt.count(len(rows))} shown)" if len(rows) > EVIDENCE_ROWS else ""),
    }
    asked = [k for k in evidence if k.startswith("ask_")]
    for old in asked[:-KEEP_EVIDENCE]:
        del evidence[old]
    return f"/api/v1/projects/{p['project_id']}/evidence/{key}"


def _blocked(record):
    error = str(record.get("error") or "")
    if "API_KEY is missing" in error:
        return ASK_OFF
    if any(w in error for w in BUSY_WORDS):
        return UNREACHABLE
    failed = {c["check"]: c for c in record.get("verification") or [] if c.get("status") == "FAIL"}
    if "sample_size" in failed:
        return ("Some of the groups in that answer have too few rows to report safely, so I'm not "
                "showing a number. Try a broader question.")
    if failed and set(failed) != {"execution"} and set(failed) != {"plan_validation"}:
        return VERIFY_FAILED
    return NOT_SURE


def failure(exc):
    """A plain reply for an engine error raised before a question record exists."""
    return reply(_blocked({"error": str(exc)}))


def answer(engine, p, record):
    """Turn a finished engine question record into a chat reply."""
    status = record["status"]
    plan = record.get("plan") or {}
    reading = str(plan.get("interpretation") or "").strip()
    if status == "needs_interpretation":
        options = "; ".join(plan.get("choices") or [])
        return reply(f"Your question could mean more than one thing: {options}. "
                     "Ask again and say which one you mean.")
    if status in ("needs_definition", "cannot_answer"):
        return reply("I can't answer that from the measures in this file. "
                     + (f"I read it as: {reading} " if reading else "")
                     + "Try asking for a total or a count, optionally split by one of your columns.")
    if status not in ("verified", "preliminary"):
        return reply(_blocked(record))

    cur = currency(p)
    show = _formatter(record, cur)
    dataset = p["dataset_id"]
    table = engine.read_table(dataset, (record.get("versions") or {}).get(dataset) or p["verified_version"])
    claims = _claims(record, show, cur)
    groups = _group_names(record, table)
    measure, _ = _measure(record)
    rows = record.get("result") or []

    text = " ".join(t for _, t in claims) or "Here is the result."
    if reading:
        text += f"\n\nHow I read your question: {reading}"
    if status == "preliminary":
        text += f"\n\n{PRELIMINARY}"
    labels = {label for label, _ in claims}
    label = "hypothesis" if "HYPOTHESIS" in labels else "fact"

    shown = None
    if groups and rows:
        body = [[_group(r.get(f"g{i}")) for i in range(len(groups))] + [show(r.get("value"))]
                for r in rows[:TABLE_ROWS]]
        shown = {"columns": [*groups, measure], "rows": body}
        if len(rows) > TABLE_ROWS:
            text += f"\n\nThe table shows the first {TABLE_ROWS} of {fmt.count(len(rows))} rows."
    elif rows:
        shown = {"columns": [measure], "rows": [[show(rows[0].get("value"))]]}

    chart = None
    values = [_number(r.get("value")) for r in rows]
    if groups and 2 <= len(rows) <= CHART_MAX and all(v is not None for v in values):
        x = [" · ".join(_group(r.get(f"g{i}")) for i in range(len(groups))) for r in rows]
        _, whole = _measure(record)
        chart = {
            "id": f"ask_{record['id']}",
            "title": f"{measure} by {', '.join(groups)}",
            "type": "bar",
            "x": x,
            "series": [{"name": measure, "values": [fmt.chart_number(v) for v in values],
                        "labels": [show(v) for v in values]}],
            "y_ticks": fmt.axis_ticks(values, show, whole=whole),
        }

    return reply(text, table=shown, chart=chart, label=label, evidence_url=_evidence(p, record, table))
