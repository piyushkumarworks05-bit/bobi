"""Running the engine for real: one-process lock, health checks, logging, backup and restore."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shutil
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .errors import EngineError

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

LOCK_NAME = ".analyst.lock"
MANIFEST = "MANIFEST.json"
BACKUP_FORMAT = "analyst-backup/1"
access_log = logging.getLogger("analyst.access")
app_log = logging.getLogger("analyst.app")


# ----- one process per data directory ------------------------------------------------------

# Windows locks byte ranges and stops other handles reading them, so lock one byte far past the
# process id written at the start of the file.
_LOCK_BYTE = 1 << 30


def _lock(handle):
    """Take the lock without waiting; raises OSError when another handle holds it."""
    if fcntl:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        os.lseek(handle.fileno(), _LOCK_BYTE, os.SEEK_SET)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)


def _unlock(handle):
    if fcntl:
        fcntl.flock(handle, fcntl.LOCK_UN)
    else:
        os.lseek(handle.fileno(), _LOCK_BYTE, os.SEEK_SET)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


class DataLock:
    """The database allows one writer. A second process on the same folder would corrupt nothing
    but would fail in confusing ways, so say so plainly and refuse to start."""

    def __init__(self, directory):
        self.path = Path(directory) / LOCK_NAME
        self._file = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+")  # noqa: SIM115 - held for the life of the process
        try:
            _lock(handle)
        except OSError as exc:
            handle.close()
            raise EngineError(
                "Another analyst-engine process is already using this data folder. Run one "
                "worker per data folder (use --workers 1) and stop other containers that share it."
            ) from exc
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        self._file = handle
        return self

    def release(self):
        if self._file:
            try:
                _unlock(self._file)
            finally:
                self._file.close()
                self._file = None


# ----- logging -----------------------------------------------------------------------------


class _StdoutHandler(logging.StreamHandler):
    """Always writes to the current stdout (containers collect it; tests can capture it)."""

    def __init__(self):
        super().__init__(sys.stdout)

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, value):
        pass


def configure_logging():
    """JSON lines on stdout, once. Never logs bodies, cookies, query strings or file contents."""
    level = os.getenv("ANALYST_LOG_LEVEL", "INFO").upper()
    for logger in (access_log, app_log):
        if any(isinstance(h, _StdoutHandler) for h in logger.handlers):
            continue
        handler = _StdoutHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(getattr(logging, level, logging.INFO))
        logger.propagate = False


def log_line(logger, level, **fields):
    fields = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **fields}
    logger.log(level, json.dumps(fields, ensure_ascii=False, default=str))


# ----- health ------------------------------------------------------------------------------


def free_megabytes(directory):
    return shutil.disk_usage(directory).free // 1_000_000


def readiness(directory, engine_probe, gate, version):
    checks = {}
    try:
        probe = Path(directory) / ".ready-probe"
        probe.write_text("ok")
        probe.unlink()
        checks["data_folder_writable"] = True
    except OSError:
        checks["data_folder_writable"] = False
    minimum = int(os.getenv("ANALYST_MIN_FREE_MB", "200") or 200)
    try:
        free = free_megabytes(directory)
        checks["disk_space_ok"] = free >= minimum
        checks["disk_free_mb"] = free
    except OSError:
        checks["disk_space_ok"] = False
    try:
        engine_probe()
        checks["database_answers"] = True
    except Exception:  # noqa: BLE001 - any failure means "not ready"
        checks["database_answers"] = False
    ok = all(v for k, v in checks.items() if k != "disk_free_mb")
    return ok, {
        "status": "ready" if ok else "not_ready",
        "version": version,
        "checks": checks,
        "queue": gate.status(),
    }


# ----- backup and restore ------------------------------------------------------------------


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _files(directory):
    root = Path(directory)
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise EngineError(f"Refusing to back up a symbolic link: {path.relative_to(root)}")
        if path.is_file() and path.name != LOCK_NAME:
            yield path, path.relative_to(root).as_posix()


def backup(data_dir, out_path):
    """Write a verified archive of the whole data folder. The server must be stopped."""
    data_dir, out_path = Path(data_dir), Path(out_path)
    if not data_dir.is_dir():
        raise EngineError("That data folder does not exist.")
    lock = DataLock(data_dir)
    try:
        lock.acquire()
    except EngineError as exc:
        raise EngineError(
            "Stop the server before taking a backup, so the files are consistent."
        ) from exc
    try:
        entries = {
            rel: {"sha256": _sha256(p), "bytes": p.stat().st_size} for p, rel in _files(data_dir)
        }
        manifest = {
            "format": BACKUP_FORMAT,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "files": entries,
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_name(out_path.name + ".partial")
        with tarfile.open(tmp, "w:gz") as tar:
            blob = json.dumps(manifest, indent=1).encode()
            info = tarfile.TarInfo(MANIFEST)
            info.size = len(blob)
            info.mtime = int(time.time())
            tar.addfile(info, io.BytesIO(blob))
            for path, rel in _files(data_dir):
                info = tar.gettarinfo(str(path), arcname=rel)
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                info.mode = 0o600
                with open(path, "rb") as f:
                    tar.addfile(info, f)
        os.replace(tmp, out_path)
        os.chmod(out_path, 0o600)
    finally:
        lock.release()
    return {
        "archive": str(out_path),
        "files": len(entries),
        "bytes": sum(e["bytes"] for e in entries.values()),
    }


def restore_backup(archive, data_dir, force=False):
    """Verify every file against the manifest, then put the folder in place atomically."""
    archive, data_dir = Path(archive), Path(data_dir)
    if not archive.is_file():
        raise EngineError("That backup file does not exist.")
    existing = data_dir.exists() and any(data_dir.iterdir())
    if existing and not force:
        raise EngineError(
            "The target data folder is not empty. Use --force to move it aside and restore."
        )
    parent = data_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".restore-", dir=parent))
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            names = {m.name for m in members}
            if MANIFEST not in names:
                raise EngineError("This is not a backup made by this engine (no manifest).")
            manifest = json.load(tar.extractfile(MANIFEST))
            if manifest.get("format") != BACKUP_FORMAT:
                raise EngineError("This backup was made by an incompatible version.")
            expected = manifest["files"]
            for m in members:
                if m.name == MANIFEST:
                    continue
                target = (staging / m.name).resolve()
                if (
                    m.name.startswith(("/", ".."))
                    or ".." in Path(m.name).parts
                    or not str(target).startswith(str(staging.resolve()) + os.sep)
                ):
                    raise EngineError("The backup contains an unsafe path and was not restored.")
                if not m.isfile():
                    raise EngineError(
                        "The backup contains something other than plain files and was not restored."
                    )
                if m.name not in expected:
                    raise EngineError(
                        f"The backup contains an unlisted file ({m.name}) and was not restored."
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.chmod(target, 0o600)
        for rel, meta in expected.items():
            path = staging / rel
            if not path.is_file() or _sha256(path) != meta["sha256"]:
                raise EngineError(
                    f"The backup is damaged: {rel} does not match its recorded fingerprint. Nothing was restored."
                )
        moved = None
        if existing:
            moved = data_dir.with_name(f"{data_dir.name}.before-restore-{int(time.time())}")
            os.rename(data_dir, moved)
        elif data_dir.exists():
            data_dir.rmdir()
        os.rename(staging, data_dir)
        os.chmod(data_dir, 0o700)
        staging = None
        return {
            "restored_files": len(expected),
            "previous_folder_kept_at": str(moved) if moved else None,
        }
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
