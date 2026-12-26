"""Admission control for heavy work.

Imports, checks and analysis runs are CPU- and memory-heavy. Without a limit,
a handful of people clicking at once would run them all at the same time and
could use up the machine's memory. The gate lets a small number run together,
makes the rest wait in a short queue, and answers "busy, try again" instead of
piling on when the queue is full. It also stops one person from taking every
slot.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict
from contextlib import contextmanager


class Busy(Exception):
    def __init__(self, message, retry_after):
        super().__init__(message)
        self.retry_after = retry_after


def _int_env(name, default, minimum=1):
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def default_slots():
    from .ingestion import available_memory_bytes

    memory = available_memory_bytes() or 0
    cpus = os.cpu_count() or 1
    # One heavy job per ~1.5 GB, never more than the CPUs we have.
    return max(1, min(cpus, int(memory // 1_500_000_000) or 1))


class HeavyGate:
    def __init__(self, slots=None, queue=None, per_user=None, wait_seconds=None):
        self.slots = slots or _int_env("ANALYST_MAX_HEAVY", default_slots())
        self.queue = queue or _int_env("ANALYST_MAX_QUEUE", 8)
        self.per_user = per_user or _int_env("ANALYST_MAX_PER_USER", 2)
        self.wait_seconds = wait_seconds or _int_env("ANALYST_QUEUE_WAIT_SECONDS", 300)
        self._cond = threading.Condition()
        self._running = 0
        self._waiting = 0
        self._by_user = defaultdict(int)

    def status(self):
        with self._cond:
            return {"running": self._running, "waiting": self._waiting, "slots": self.slots}

    @contextmanager
    def slot(self, user="anonymous"):
        deadline = time.monotonic() + self.wait_seconds
        with self._cond:
            if self._by_user[user] >= self.per_user:
                raise Busy(
                    "You already have analyses running. Wait for one to finish, then try again.",
                    retry_after=10,
                )
            if self._running >= self.slots and self._waiting >= self.queue:
                raise Busy("The analyst is busy right now. Try again in a minute.", retry_after=30)
            self._by_user[user] += 1
            self._waiting += 1
            try:
                while self._running >= self.slots:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise Busy(
                            "Waited too long for a free slot. Try again in a minute.",
                            retry_after=30,
                        )
                    self._cond.wait(left)
                self._running += 1
            except BaseException:
                self._by_user[user] -= 1
                raise
            finally:
                self._waiting -= 1
        try:
            yield
        finally:
            with self._cond:
                self._running -= 1
                self._by_user[user] -= 1
                if not self._by_user[user]:
                    del self._by_user[user]
                self._cond.notify()


HEAVY_PATTERNS = (
    ("POST", "/api/import"),
    ("GET", "/findings"),
    ("POST", "/checks"),
    ("POST", "/execute"),
    ("POST", "/rerun"),
    ("POST", "/plan"),
    ("POST", "/ask"),
    ("POST", "/expansions"),
    ("POST", "/quick-start/apply"),
    ("POST", "/briefing/run"),
    ("POST", "/briefing/narrative"),
    ("POST", "/experiment/run"),
    ("POST", "/funnel/run"),
    ("POST", "/stats/run"),
    ("POST", "/briefing/patterns"),
    ("POST", "/chat"),
    ("POST", "/api/import-url"),
    ("POST", "/api/db/import"),
    ("POST", "/refresh"),
    ("POST", "/watches/run-due"),
)


def is_heavy(method, path):
    # Product chat already takes a slot for the verified owner in product.routes.
    # Taking a second slot here would block a single-worker server on itself.
    if path.startswith("/api/v1/projects/") and path.rstrip("/").endswith("/chat"):
        return False
    if not path.startswith("/api/"):
        return False
    for verb, marker in HEAVY_PATTERNS:
        if method == verb and (path == marker or marker in path):
            return True
    return False
