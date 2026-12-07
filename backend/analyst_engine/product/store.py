"""Product projects as small JSON documents, kept apart from the engine's DuckDB.

The engine holds one lock while it checks a file; keeping project state here means status polls
answer immediately while that runs. Writes are atomic (temp file + rename).
"""

import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class ProjectStore:
    def __init__(self, directory):
        self.root = Path(directory).resolve() / "projects"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()

    def _path(self, project_id):
        if not re.fullmatch(r"p_[a-f0-9]{24}", project_id or ""):
            return None
        return self.root / f"{project_id}.json"

    def create(self, owner, **fields):
        project = {
            "project_id": "p_" + uuid.uuid4().hex[:24],
            "owner": owner,
            "created_at": now(),
            "updated_at": now(),
            "stage": "empty",
            "log": [],
            "error": None,
            **fields,
        }
        self.save(project)
        return project

    def get(self, project_id, owner):
        path = self._path(project_id)
        with self.lock:
            if path is None or not path.exists():
                return None
            project = json.loads(path.read_text(encoding="utf-8"))
        # Someone else's project is indistinguishable from a missing one.
        return project if project.get("owner") == owner else None

    def save(self, project):
        project["updated_at"] = now()
        path = self._path(project["project_id"])
        tmp = path.with_suffix(".tmp")
        with self.lock:
            tmp.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
        return project

    def delete(self, project_id, owner):
        path = self._path(project_id)
        with self.lock:
            if self.get(project_id, owner) is None:
                return False
            path.unlink(missing_ok=True)
        return True

    def list(self, owner):
        with self.lock:
            items = [json.loads(p.read_text(encoding="utf-8")) for p in self.root.glob("p_*.json")]
        mine = [p for p in items if p.get("owner") == owner]
        return sorted(mine, key=lambda p: p["updated_at"], reverse=True)
