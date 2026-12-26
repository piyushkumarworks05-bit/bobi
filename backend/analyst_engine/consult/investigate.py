"""Funnels (where do people drop off?) and event dates (what else happened in that period?).

Funnel: each row is one user (or one visit); each step column says yes/no. A row counts at a step
only if it also passed every earlier step. Everything is counted exactly and re-checked in SQL.
Events: dates and labels the user supplies. They are shown next to a change for context only.
"""

from __future__ import annotations

import datetime as dt
from fractions import Fraction

import duckdb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..errors import EngineError
from . import words
from .experiment import MIN_READABLE, parse_value
from .service import _now, _saved

MAX_STEPS = 8
MAX_EVENTS = 200


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FunnelConfig(_M):
    table: str
    steps: list[str] = Field(min_length=2, max_length=MAX_STEPS)
    user: str | None = None
    number_style: str = Field(default="international", pattern="^(international|indian)$")


class Event(_M):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    label: str = Field(min_length=1, max_length=80)


class EventsBody(_M):
    events: list[Event] = Field(max_length=MAX_EVENTS)


def funnel(rows, steps, names, user=None):
    """Exact counts per step. Returns None for rows that cannot be read for a step."""
    people = {}
    unread = {s: 0 for s in steps}
    for i, row in enumerate(rows):
        key = (
            str(row.get(user)).strip() if user and row.get(user) is not None else ""
        ) or f"#row{i}"
        flags = []
        for s in steps:
            v = parse_value(row.get(s), "binary")
            if v is None:
                unread[s] += 1
            flags.append(bool(v))
        old = people.get(key)
        people[key] = flags if old is None else [a or b for a, b in zip(old, flags)]
    for s in steps:
        if Fraction(len(rows) - unread[s], len(rows) or 1) < MIN_READABLE:
            raise EngineError(f"Fewer than 95% of the values in '{names[s]}' are a clear yes/no.")
    counts, alive = [], list(people.values())
    for k in range(len(steps)):
        alive = [f for f in alive if f[k]]
        counts.append(len(alive))
    out = []
    for k, s in enumerate(steps):
        prev = counts[k - 1] if k else len(people)
        out.append(
            {
                "step": names[s],
                "users": counts[k],
                "of_previous": Fraction(counts[k], prev) if prev else None,
                "of_first": Fraction(counts[k], counts[0]) if counts[0] else None,
                "lost": prev - counts[k] if k else 0,
            }
        )
    return {
        "entered": len(people),
        "steps": out,
        "unread": {names[s]: unread[s] for s in steps},
        "_people": people,
    }


def verify_funnel(f, steps):
    people = f["_people"]
    con = duckdb.connect(":memory:")
    try:
        cols = ", ".join(f"s{i} BOOLEAN" for i in range(len(steps)))
        con.execute(f"CREATE TABLE p({cols})")
        con.executemany(
            f"INSERT INTO p VALUES ({', '.join('?' * len(steps))})",
            [tuple(v) for v in people.values()],
        )
        checks = [
            {
                "name": "People counted",
                "ok": con.execute("SELECT count(*) FROM p").fetchone()[0] == f["entered"],
                "expected": str(f["entered"]),
                "got": str(con.execute("SELECT count(*) FROM p").fetchone()[0]),
            }
        ]
        cond = []
        for k, s in enumerate(f["steps"]):
            cond.append(f"s{k}")
            got = con.execute(f"SELECT count(*) FROM p WHERE {' AND '.join(cond)}").fetchone()[0]
            checks.append(
                {
                    "name": f"Reached {s['step']}",
                    "ok": got == s["users"],
                    "expected": str(s["users"]),
                    "got": str(got),
                }
            )
        return checks
    finally:
        con.close()


def _pct(x, ctx):
    return (
        words.Writer(ctx, {}).percent(x * 100, 1)
        if hasattr(words.Writer, "percent")
        else f"{float(x) * 100:.1f}%"
    )


def compose_funnel(f, ctx):
    steps = f["steps"]
    facts = {"entered": str(f["entered"]), "first": steps[0]["step"]}
    out = []
    path = "; ".join(f"{s['step']} {s['users']}" for s in steps)
    pfacts = {"path": path}
    out.append(
        words.finding(
            "funnel_path",
            "The funnel",
            f"{f['entered']} people entered. Reached each step in order: {path}.",
            {**facts, **pfacts, "n": str(f["entered"])},
            ["funnel"],
        )
    )
    worst = None
    for k, s in enumerate(steps[1:], 1):
        if s["of_previous"] is not None and (
            worst is None or s["of_previous"] < worst["of_previous"]
        ):
            worst = s
            prev = steps[k - 1]
    if worst:
        lost = worst["lost"]
        wf = {
            "a": prev["step"],
            "b": worst["step"],
            "pct": _pct(1 - worst["of_previous"], ctx),
            "lost": str(lost),
        }
        out.append(
            words.finding(
                "funnel_worst",
                "Biggest drop-off",
                f"The biggest drop is from {prev['step']} to {worst['step']}: {wf['pct']} of people ({lost}) did not continue.",
                wf,
                ["funnel"],
                [
                    (
                        "Look at what happens between these two steps (page, form, price, error) and check one change at a time.",
                        ["funnel"],
                    )
                ],
            )
        )
    return words._checked(out)  # noqa: SLF001


def run_funnel(engine, project, actor, confirmed, config, approve_versions=False):
    if confirmed is not True:
        raise EngineError("Review the steps and confirm them explicitly.")
    try:
        cfg = FunnelConfig.model_validate(config)
    except ValidationError as exc:
        raise EngineError(
            "The funnel setup is not valid.", details={"validation": str(exc)[:600]}
        ) from exc
    with engine.lock:
        p, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        if approvals:
            if not approve_versions:
                raise EngineError(
                    "The latest version of a table has not been approved for analysis. Review its profile, then tick the approval box."
                )
            for entry in approvals:
                engine.approve_analysis_version(
                    project, entry["table"], entry["version"], actor, True
                )
            p, tables, versions, *_ = engine._snapshot(project, True)
        if cfg.table not in tables:
            raise EngineError("That table is not in this project.")
        table = tables[cfg.table]
        names = {c["id"]: c["name"] for c in table.columns}
        used = [*cfg.steps, *([cfg.user] if cfg.user else [])]
        if any(u not in names for u in used):
            raise EngineError("A chosen column was not found in this table.")
        if len(set(used)) != len(used):
            raise EngineError("Each column can be used once.")
        rows, dataset = table.rows, p["tables"][cfg.table]
        version = versions[dataset]
    if not rows:
        raise EngineError("The table has no rows.")
    f = funnel(rows, cfg.steps, names, cfg.user)
    checks = verify_funnel(f, cfg.steps)
    ok = all(c["ok"] for c in checks)
    done = compose_funnel(f, {"number_style": cfg.number_style})
    payload = {
        "kind": "funnel",
        "created_at": _now(),
        "created_by": actor,
        "entered": f["entered"],
        "unread": f["unread"],
        "steps": [
            {
                **s,
                "of_previous": None if s["of_previous"] is None else float(s["of_previous"]),
                "of_first": None if s["of_first"] is None else float(s["of_first"]),
            }
            for s in f["steps"]
        ],
        "findings": done["findings"] if ok else [],
        "withheld": done["withheld"],
        "verification": {"status": "VERIFIED" if ok else "BLOCKED", "checks": checks},
        "source": {"table": cfg.table, "dataset": dataset, "version": version, "rows": len(rows)},
        "honesty": [
            "Each row is treated as one person; with a user column, one person's rows are combined.",
            "A person counts at a step only if they also passed every earlier step.",
        ],
    }
    with engine.lock:
        engine._put("funnel", project, payload, record_id=f"funnel-{project}")
        engine._log(
            project,
            "funnel_run",
            actor,
            {"table": cfg.table, "status": payload["verification"]["status"]},
        )
    return payload


def latest_funnel(engine, project):
    with engine.lock:
        return _saved(engine, project, "funnel") or {"exists": False}


# ---------- event dates ----------


def save_events(engine, project, actor, body):
    try:
        data = EventsBody.model_validate(body)
    except ValidationError as exc:
        raise EngineError(
            "The events are not valid.", details={"validation": str(exc)[:600]}
        ) from exc
    events = []
    for e in data.events:
        try:
            dt.date.fromisoformat(e.date)
        except ValueError as exc:
            raise EngineError(f"'{e.date}' is not a real date.") from exc
        events.append({"date": e.date, "label": e.label.strip()})
    events.sort(key=lambda e: (e["date"], e["label"]))
    with engine.lock:
        engine._put(
            "events",
            project,
            {"events": events, "saved_by": actor, "saved_at": _now()},
            record_id=f"events-{project}",
        )
        engine._log(project, "events_saved", actor, {"count": len(events)})
    return {"events": events}


def get_events(engine, project):
    with engine.lock:
        return _saved(engine, project, "events") or {"events": []}


def investigate(engine, project):
    """Put the user's event dates next to the latest briefing's change, for context only."""
    with engine.lock:
        briefing = _saved(engine, project, "briefing")
        events = (_saved(engine, project, "events") or {}).get("events", [])
    if not briefing or not briefing.get("change"):
        raise EngineError("Run a briefing with at least two complete periods first.")
    change = briefing["change"]
    prev, cur = change["previous"], change["current"]
    inside = {"previous": [], "current": []}
    for e in events:
        for name, per in (("previous", prev), ("current", cur)):
            if per["start"] <= e["date"] <= per["end"]:
                inside[name].append(e)
    out = []
    if events:

        def line(items):
            return "; ".join(f"{e['label']} ({e['date']})" for e in items) or "none"

        facts = {
            "cur": cur["label"],
            "prev": prev["label"],
            "c": line(inside["current"]),
            "p": line(inside["previous"]),
        }
        text = (
            f"Events you listed in {cur['label']}: {facts['c']}. Events you listed in {prev['label']}: {facts['p']}. "
            "These are shown for context. The data does not show whether any of them caused the change."
        )
        out.append(
            words.finding("events", "What else happened in these periods?", text, facts, ["events"])
        )
    done = words._checked(out)  # noqa: SLF001
    return {
        "change": {"previous": prev["label"], "current": cur["label"], "pct": change.get("pct")},
        "events_listed": len(events),
        "inside": inside,
        "findings": done["findings"],
        "withheld": done["withheld"],
        "honesty": ["Events are typed in by you and are not checked against the data."],
    }


def funnel_report(f):
    import html

    from . import charts

    x = html.escape
    out = ["<!doctype html><meta charset='utf-8'><title>Funnel</title><body style='font-family:sans-serif;max-width:760px;margin:2em auto'>",
           f"<h1>Funnel</h1><p>Numbers: <b>{x(f['verification']['status'])}</b></p>"]
    if f.get("steps"):
        out.append(charts.svg(charts.funnel_spec(f)))
    for item in f.get("findings", []):
        out.append(f"<h3>{x(item['title'])}</h3><p>{x(item['text'])}</p>")
        for o in item["options"]:
            out.append(f"<p><i>{x(o['label'])}:</i> {x(o['text'])}</p>")
    out.extend(f"<p style='color:#555'>{x(h)}</p>" for h in f.get("honesty", []))
    return "".join(out)
