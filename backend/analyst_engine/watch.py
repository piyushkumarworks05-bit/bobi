"""Scheduled refresh "watches" and stored alerts.

A watch re-downloads a remembered link on a schedule (``run-watches`` from cron, or the
run-due endpoint) and stores an alert when something needs a person: the download failed,
the columns changed, or the row count moved by more than the chosen percentage. A refresh
only creates a NEW dataset; nothing is swapped into a project without a person confirming.
No email or webhook is sent: alerts are records the app shows.
"""

from __future__ import annotations

import datetime as dt
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import sources
from .errors import EngineError

SCOPE = "_watches"
MIN_HOURS, MAX_HOURS = 1, 24 * 31
MAX_PER_RUN = 5
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WatchBody(_M):
    dataset: str = Field(min_length=1, max_length=80)
    every_hours: int = Field(ge=MIN_HOURS, le=MAX_HOURS)
    alert_pct: float = Field(default=20, gt=0, le=1000)
    actor: str = Field(min_length=1, max_length=80)


def _audit(engine, dataset, event, actor, details):
    """Record in the dataset's own audit trail (watches belong to a dataset, not to a project)."""
    engine._event(dataset, engine._dataset(dataset)["current_version"], event, actor, details)


def _now(now=None):
    return (now or dt.datetime.now(dt.timezone.utc)).replace(microsecond=0)


def _iso(t):
    return t.isoformat()


def _parse(s):
    return dt.datetime.fromisoformat(s)


def set_watch(engine, body):
    try:
        w = WatchBody.model_validate(body)
    except ValidationError as exc:
        raise EngineError(
            "The watch setup is not valid.", details={"validation": str(exc)[:600]}
        ) from exc
    if not _ID.match(w.dataset):
        raise EngineError("That dataset id is not valid.")
    with engine.lock:
        engine._dataset(w.dataset)
        try:
            engine._get(f"srclink-{w.dataset}", "source_link")
        except EngineError as exc:
            raise EngineError(
                "Only datasets imported from a remembered link can be watched."
            ) from exc
        t = _now()
        rec = engine._put(
            "watch",
            SCOPE,
            {
                "dataset": w.dataset,
                "origin": w.dataset,
                "every_hours": w.every_hours,
                "alert_pct": w.alert_pct,
                "active": True,
                "created_by": w.actor.strip(),
                "created_at": _iso(t),
                "next_due": _iso(t + dt.timedelta(hours=w.every_hours)),
                "last_run": None,
                "last_status": None,
            },
            record_id=f"watch-{w.dataset}",
        )
        _audit(engine, w.dataset, "watch_set", w.actor, {"every_hours": w.every_hours})
    return rec


def stop_watch(engine, origin, actor):
    with engine.lock:
        rec = engine._get(f"watch-{origin}", "watch")
        rec["active"] = False
        engine._put("watch", SCOPE, rec, record_id=f"watch-{origin}")
        _audit(engine, rec["dataset"], "watch_stopped", actor, {})
    return rec


def list_watches(engine):
    with engine.lock:
        return engine._list(SCOPE, "watch")


def list_alerts(engine, open_only=True):
    with engine.lock:
        items = engine._list(SCOPE, "alert")
    items = [a for a in items if not (open_only and a.get("acknowledged_by"))]
    return sorted(items, key=lambda a: a["created_at"], reverse=True)


def acknowledge(engine, alert_id, actor):
    if not isinstance(actor, str) or not actor.strip():
        raise EngineError("A reviewer identity is required.")
    with engine.lock:
        a = engine._get(alert_id, "alert")
        a["acknowledged_by"], a["acknowledged_at"] = actor.strip(), _iso(_now())
        engine._put("alert", SCOPE, a, record_id=alert_id)
    return a


def _alert(engine, w, level, reason, detail, now):
    rec = engine._put(
        "alert",
        SCOPE,
        {
            "origin": w["origin"],
            "dataset": w["dataset"],
            "level": level,
            "reason": reason,
            "detail": detail,
            "created_at": _iso(now),
            "acknowledged_by": None,
        },
        record_id=f"alert-{w['origin']}-{int(now.timestamp())}",
    )
    return rec


def _check(w, r):
    """Decide whether a refresh result needs a person. Returns (level, reason, detail) or None."""
    if not r["same_columns"]:
        return (
            "review",
            "The columns changed.",
            {"added": r["columns_added"], "removed": r["columns_removed"]},
        )
    before, after = r["rows_before"], r["rows_after"]
    if before:
        pct = abs(after - before) * 100 / before
        if pct > w["alert_pct"]:
            return (
                "review",
                f"The row count moved by {pct:.1f}% (limit {w['alert_pct']:g}%).",
                {"rows_before": before, "rows_after": after},
            )
    elif after:
        return (
            "review",
            "The table was empty before and now has rows.",
            {"rows_before": before, "rows_after": after},
        )
    return None


def run_due(engine, now=None, run_all=False):
    """Refresh every watch that is due (at most MAX_PER_RUN per call). Never raises for one bad link."""
    now = _now(now)
    done = []
    with engine.lock:
        watches = [w for w in engine._list(SCOPE, "watch") if w["active"]]
    due = [w for w in watches if run_all or _parse(w["next_due"]) <= now][:MAX_PER_RUN]
    for w in due:
        status, alert = "ok", None
        try:
            r = sources.refresh(engine, w["dataset"])
        except EngineError as exc:
            status = "failed"
            with engine.lock:
                alert = _alert(
                    engine,
                    w,
                    "problem",
                    "The scheduled refresh failed.",
                    {"message": str(exc)[:300]},
                    now,
                )
        except Exception as exc:  # noqa: BLE001 - one broken link must not stop the others
            status = "failed"
            with engine.lock:
                alert = _alert(
                    engine,
                    w,
                    "problem",
                    "The scheduled refresh failed.",
                    {"message": type(exc).__name__},
                    now,
                )
        else:
            verdict = _check(w, r)
            if r["unchanged_file"]:
                status = "unchanged"
            if verdict and not r["unchanged_file"]:
                status = "needs_review"
                with engine.lock:
                    alert = _alert(engine, w, *verdict, now)
            w = {**w, "dataset": r["new_dataset_id"]}
        with engine.lock:
            w = {
                **w,
                "last_run": _iso(now),
                "last_status": status,
                "next_due": _iso(now + dt.timedelta(hours=w["every_hours"])),
            }
            engine._put("watch", SCOPE, w, record_id=f"watch-{w['origin']}")
            _audit(engine, w["dataset"], "watch_run", "scheduler", {"status": status})
        done.append(
            {"origin": w["origin"], "status": status, "alert": alert["id"] if alert else None}
        )
    return {
        "ran": done,
        "waiting": max(
            0, len([x for x in watches if run_all or _parse(x["next_due"]) <= now]) - len(done)
        ),
    }
