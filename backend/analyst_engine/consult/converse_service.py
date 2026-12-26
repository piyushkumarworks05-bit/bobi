"""Run the conversation: keep the history, load the confirmed setup, answer one question at a time."""

from __future__ import annotations

from ..errors import EngineError
from . import compute, converse, links as linking, words
from .service import _now, _saved, _title

MAX_MESSAGES = 60
MAX_MESSAGE_CHARS = 500
_CACHE: dict = {}

QUOTES = {
    "summary": ("briefing", ["headline", "latest", "range"]),
    "trend": ("briefing", ["trend"]),
    "unusual": ("briefing", ["unusual"]),
    "customers": ("briefing", ["repeat", "retention", "customer_concentration"]),
    "customer_groups": ("patterns", ["rfm", "cohort"]),
    "seasonal": ("patterns", ["seasonal", "yoy", "weekday"]),
}


def _data(engine, project):
    with engine.lock:
        setup = _saved(engine, project, "briefing_setup")
        if not setup:
            return None
        context, mapping = setup["context"], setup["mapping"]
        p, tables, versions, _, _, _, _, approvals = engine._snapshot(project, True)
        if approvals:
            raise EngineError("A table version needs approval before questions can be answered.")
        dataset = p["tables"][mapping["table"]]
        if versions[dataset] != setup["version"]:
            raise EngineError(
                "The table changed after you confirmed the setup. Review the column choices again."
            )
        key = (
            project,
            tuple(sorted(versions.items())),
            setup.get("confirmed_at") or setup["version"],
        )
        if key in _CACHE:
            return _CACHE[key]
        rows = tables[mapping["table"]].rows
        if mapping["links"]:
            for alias, saved in setup.get("link_versions", {}).items():
                if versions[p["tables"][alias]] != saved:
                    raise EngineError(
                        f"The linked table '{alias}' changed after you confirmed the setup. Review the links again."
                    )
            rows, _ = linking.apply_links(rows, tables, mapping["links"])
        names = [_title(setup["columns"][c]) for c in mapping["dimensions"]]
    parsed, _left = compute.parse_rows(rows, mapping)
    periods, gran = [], None
    if parsed and mapping.get("date"):
        first, last = min(r[0] for r in parsed), max(r[0] for r in parsed)
        gran = compute.choose_granularity(first, last, context["period"])
        periods = compute.build_periods(parsed, gran)
    data = {
        "parsed": parsed,
        "periods": periods,
        "gran": gran,
        "names": names,
        "writer": words.Writer(context, mapping),
        "setup": setup,
    }
    if len(_CACHE) >= 4:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = data
    return data


def _record(engine, project, kind):
    with engine.lock:
        return _saved(engine, project, kind)


def history(engine, project):
    rec = _record(engine, project, "chat")
    return {"messages": (rec or {}).get("messages", [])}


def _reply(status, intent, message="", **extra):
    base = {
        "status": status,
        "intent": intent,
        "message": message,
        "findings": [],
        "withheld": [],
        "assumptions": [],
        "verification": None,
        "options": [],
        "action": None,
    }
    base.update(extra)
    return base


def _suggest(data, used=None):
    out = [
        {"label": "Give me the summary", "message": "Give me the summary"},
        {"label": "What is the trend?", "message": "What is the trend?"},
    ]
    if data and data["names"]:
        out.append(
            {"label": f"Top {data['names'][0]}", "message": f"Which {data['names'][0]} is highest?"}
        )
    return out[:3]


def _help(data):
    ex = ["What is happening in my business?", "What is the trend?"]
    if data and data["periods"]:
        cur = [p for p in data["periods"] if p["complete"]][-1:] or data["periods"][-1:]
        if cur and data["gran"] == "month":
            ex.insert(0, f"Why did {converse.MONTH_NAMES[cur[0]['start'].month - 1]} change?")
    if data and data["names"]:
        ex.append(f"Which {data['names'][0]} is highest?")
    return _reply(
        "cannot",
        "unknown",
        "I can answer questions about what changed and where, rankings, the trend, unusual changes, customers and seasonal patterns. For example: "
        + " / ".join(ex),
        options=[{"label": e, "message": e} for e in ex[:3]],
    )


def _quote(engine, project, intent, data):
    kind, ids = QUOTES[intent]
    rec = _record(engine, project, kind)
    if not rec:
        label = "briefing" if kind == "briefing" else "patterns"
        return _reply(
            "needs_action",
            intent,
            f"I need the {label} run first. It uses your confirmed setup and checks every number a second way.",
            action={"run": kind},
        )
    if rec.get("verification", {}).get("status") != "VERIFIED":
        return _reply(
            "blocked",
            intent,
            "That result did not pass its second check, so I am not showing it.",
            verification=rec.get("verification"),
        )
    got = [f for f in rec.get("findings", []) if f["id"] in ids]
    assumptions = [f"From the {kind} run at {rec.get('generated_at', '')[:16].replace('T', ' ')}."]
    if data and rec.get("source", {}).get("version") not in (None, data["setup"]["version"]):
        assumptions.append(
            "The table has changed since then; run the report again for current figures."
        )
    if not got:
        return _reply(
            "answered",
            intent,
            "That result is not available for this data (not enough history or a missing column).",
            assumptions=assumptions,
            verification=rec.get("verification"),
        )
    return _reply(
        "answered",
        intent,
        "",
        findings=got,
        assumptions=assumptions,
        verification={"status": "VERIFIED", "source": f"saved {kind} run"},
    )


def _period_pair(message, data, state, reuse):
    periods = [p for p in data["periods"]]
    complete = [p for p in periods if p["complete"]]
    found, problems, assumptions = converse.mentions_periods(message, periods, data["gran"])
    if problems:
        return None, None, problems, assumptions
    bad = [p for p in found if not p["complete"]]
    if bad:
        return (
            None,
            None,
            [
                f"{bad[0]['label']} is only partly covered by your data, so comparing it would mislead."
            ],
            assumptions,
        )
    if len(complete) < 2:
        return None, None, ["There are not two complete periods to compare yet."], assumptions
    t = converse._norm(message)  # noqa: SLF001
    if len(found) >= 2:
        pair = sorted(found[:2], key=lambda p: p["start"])
        return pair[0], pair[1], [], assumptions
    if len(found) == 1:
        cur = found[0]
        if converse.YEAR_AGO.search(t) and data["gran"] == "month":
            want = (cur["start"].year - 1, cur["start"].month)
            prev = next((p for p in complete if (p["start"].year, p["start"].month) == want), None)
            if prev is None:
                return (
                    None,
                    None,
                    [f"There is no complete {cur['label']} from a year earlier in your data."],
                    assumptions,
                )
            return prev, cur, [], assumptions
        i = complete.index(cur)
        if i == 0:
            return (
                None,
                None,
                [f"There is no complete period before {cur['label']} to compare with."],
                assumptions,
            )
        assumptions.append(
            f"I compared {cur['label']} with the period before it, {complete[i - 1]['label']}."
        )
        return complete[i - 1], cur, [], assumptions
    if reuse and state.get("cur") and state.get("prev"):
        labels = {p["label"]: p for p in complete}
        if state["cur"] in labels and state["prev"] in labels:
            return (
                labels[state["prev"]],
                labels[state["cur"]],
                [],
                [f"Same periods as before: {state['prev']} and {state['cur']}."],
            )
    prev, cur = complete[-2], complete[-1]
    return (
        prev,
        cur,
        [],
        [f"I compared your latest complete period, {cur['label']}, with {prev['label']}."],
    )


def _ask_dimension(intent, data, text):
    opts = [{"label": n, "message": f"{text} by {n}"} for n in data["names"]]
    return _reply("needs_input", intent, "Which column should I use?", options=opts)


def _answer(engine, project, message, state):
    data = _data(engine, project)
    if data is None:
        return _reply(
            "needs_action",
            "setup",
            "I need your business details and column choices first. Confirm them in the Briefing panel, then ask again.",
            action={"open": "setup"},
        ), None
    intent = converse.understand(message, state)
    kind = intent["intent"]
    reuse = False
    if kind == "follow_up":
        kind, reuse = state["intent"], True
        intent = {**state.get("flags", {}), "intent": kind}
    if kind == "empty":
        return _reply("cannot", "empty", "Type a question about your data."), None
    if kind == "relationship":
        return _reply(
            "needs_action",
            kind,
            "Testing relationships, A/B tests and funnels needs you to choose the columns. Use the statistics and A/B panels; each result is checked a second way.",
            action={"open": "stats"},
        ), {"intent": kind}
    if kind == "unknown":
        return _help(data), None
    if kind in QUOTES:
        return _quote(engine, project, kind, data), {"intent": kind}
    w, names = data["writer"], data["names"]
    named = converse.pick_dimensions(message, names)
    if kind == "ranking":
        if not names:
            return _reply(
                "cannot",
                kind,
                "Your confirmed setup has no grouping columns, such as region or product, so there is nothing to rank.",
            ), None
        idx = (
            named[0]
            if named
            else (0 if len(names) == 1 else (state.get("dimension") if reuse else None))
        )
        if idx is None:
            return _ask_dimension(
                kind, data, "Which is highest" if not intent.get("low") else "Which is lowest"
            ), {"intent": kind, "flags": {"low": bool(intent.get("low"))}}
        found, problems, assumptions = converse.mentions_periods(
            message, data["periods"], data["gran"]
        )
        period = found[0] if found else None
        if problems:
            return _reply("cannot", kind, problems[0]), None
        if period and not period["complete"]:
            return _reply(
                "cannot",
                kind,
                f"{period['label']} is only partly covered by your data, so ranking it would mislead.",
            ), None
        parsed = converse.in_range(data["parsed"], period) if period else data["parsed"]
        res = converse.rank_dimension(parsed, idx, bool(intent.get("low")))
        checks = converse.verify_rank(res, parsed, len(names), idx, period)
        done = converse.compose_rank(w, names[idx], res, period, bool(intent.get("low")))
        return _finish(
            kind,
            done,
            checks,
            assumptions + ([] if named or len(names) == 1 else [f"I used {names[idx]}."]),
            data,
        ), {"intent": kind, "dimension": idx, "flags": {"low": bool(intent.get("low"))}}
    # change
    prev, cur, problems, assumptions = _period_pair(message, data, state, reuse)
    if problems:
        return _reply("cannot", "change", problems[0], assumptions=assumptions), None
    only = named or list(range(min(len(names), 3)))
    res = converse.explain_change(data["parsed"], names, prev, cur, only)
    checks = converse.verify_change(res, data["parsed"], len(names))
    done = converse.compose_change(
        w, res, names, bool(intent.get("asked_down")), bool(intent.get("asked_up"))
    )
    if not named and len(names) > 3:
        assumptions.append(f"I looked at the first three grouping columns of {len(names)}.")
    return _finish("change", done, checks, assumptions, data), {
        "intent": "change",
        "prev": prev["label"],
        "cur": cur["label"],
        "dimension": (only or [None])[0],
        "flags": {
            "asked_down": bool(intent.get("asked_down")),
            "asked_up": bool(intent.get("asked_up")),
        },
    }


def _finish(kind, done, checks, assumptions, data):
    ok = all(c["ok"] for c in checks)
    if not ok:
        return _reply(
            "blocked",
            kind,
            "I could not confirm these figures a second way, so I am not showing them.",
            verification={"status": "BLOCKED", "checks": checks},
        )
    return _reply(
        "answered",
        kind,
        "",
        findings=done["findings"],
        withheld=done["withheld"],
        assumptions=assumptions,
        verification={"status": "VERIFIED", "checks": checks},
        options=_suggest(data),
    )


def chat(engine, project, actor, message):
    message = (message or "").strip()[:MAX_MESSAGE_CHARS]
    rec = _record(engine, project, "chat") or {"messages": [], "state": {}}
    state = rec.get("state") or {}
    reply, new_state = _answer(engine, project, message, state)
    msgs = rec["messages"] + [
        {"role": "user", "text": message, "actor": actor, "at": _now()},
        {"role": "assistant", "reply": reply, "at": _now()},
    ]
    with engine.lock:
        engine._put(
            "chat",
            project,
            {
                "messages": msgs[-MAX_MESSAGES:],
                "state": new_state if new_state is not None else state,
            },
            record_id=f"chat-{project}",
        )
        engine._log(
            project, "chat_question", actor, {"intent": reply["intent"], "status": reply["status"]}
        )
    return reply


def clear(engine, project, actor):
    with engine.lock:
        engine._put("chat", project, {"messages": [], "state": {}}, record_id=f"chat-{project}")
        engine._log(project, "chat_cleared", actor, {})
    return {"messages": []}
