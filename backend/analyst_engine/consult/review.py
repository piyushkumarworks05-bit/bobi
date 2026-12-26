"""Reviewer sign-off: one person asks for a briefing to be checked, a DIFFERENT person approves or sends it back.

The sign-off belongs to one exact briefing (its generated_at). Running the briefing again makes the
old sign-off 'stale'. The engine can only compare the names it is given: behind another app's
sign-in, that app must send the real signed-in person as the actor.
"""

from __future__ import annotations

from ..errors import EngineError
from .service import _now, _saved


def _name(actor):
    if not isinstance(actor, str) or not actor.strip() or len(actor.strip()) > 80:
        raise EngineError("A reviewer identity is required.")
    return actor.strip()


def _briefing(engine, project):
    b = _saved(engine, project, "briefing")
    if not b:
        raise EngineError("Run the briefing first.")
    return b


def _current(engine, project, b):
    r = _saved(engine, project, "briefing_review")
    if r and r["briefing"] != b["generated_at"]:
        return {**r, "status": "stale"}
    return r


def status(engine, project):
    with engine.lock:
        b = _saved(engine, project, "briefing")
        if not b:
            return {"status": "no_briefing"}
        r = _current(engine, project, b)
    return r or {"status": "not_requested", "briefing": b["generated_at"]}


def request(engine, project, actor, note=""):
    actor = _name(actor)
    with engine.lock:
        b = _briefing(engine, project)
        if b["verification"]["status"] != "VERIFIED":
            raise EngineError("Only a VERIFIED briefing can be sent for sign-off.")
        rec = engine._put(
            "briefing_review",
            project,
            {
                "status": "requested",
                "briefing": b["generated_at"],
                "requested_by": actor,
                "requested_at": _now(),
                "request_note": str(note)[:500],
                "decided_by": None,
            },
            record_id=f"review-{project}",
        )
        engine._log(project, "review_requested", actor, {})
    return rec


def decide(engine, project, actor, approve, note=""):
    actor = _name(actor)
    if not isinstance(approve, bool):
        raise EngineError("Say clearly whether you approve or send it back.")
    with engine.lock:
        b = _briefing(engine, project)
        r = _current(engine, project, b)
        if not r or r["status"] == "stale":
            raise EngineError("Ask for a sign-off on this version of the briefing first.")
        if r["status"] != "requested":
            raise EngineError("This sign-off request has already been decided.")
        if actor.casefold() == r["requested_by"].casefold():
            raise EngineError(
                "A second person must decide: you cannot approve a briefing you asked to have checked."
            )
        if not approve and not str(note).strip():
            raise EngineError("Say what needs to change when sending a briefing back.")
        rec = engine._put(
            "briefing_review",
            project,
            {
                **r,
                "status": "approved" if approve else "changes_requested",
                "decided_by": actor,
                "decided_at": _now(),
                "decision_note": str(note)[:500],
            },
            record_id=f"review-{project}",
        )
        engine._log(project, "review_decided", actor, {"approved": approve})
    return rec
