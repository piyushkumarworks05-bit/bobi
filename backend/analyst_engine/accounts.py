"""Accounts, sessions and per-user data directories for the optional login mode.

Local single-user use needs none of this. With login required, every account gets its own
engine and data directory (data/users/<id>), so datasets, audit history and saved analyses
cannot be reached through another account's API calls.

Passwords are stored as salted scrypt hashes. Session tokens are random, stored only as SHA-256
digests and expire. Nothing here sends email or resets passwords; an operator manages accounts
with the CLI (create-user, set-password, delete-user, list-users).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import shutil
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from .errors import EngineError

USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,39}")
MIN_PASSWORD = 10
SESSION_SECONDS = 12 * 3600
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
# A real hash of a throwaway password, verified on unknown usernames so timing does not reveal
# which accounts exist.
_DUMMY_SALT = bytes(16)


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, maxmem=64 * 1024 * 1024, **_SCRYPT)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AccountStore:
    def __init__(self, directory):
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True)
        self.users_dir = self.root / "users"
        self.users_dir.mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.root / "accounts.db", check_same_thread=False)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users(
              id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL COLLATE NOCASE,
              salt BLOB NOT NULL, hash BLOB NOT NULL, created REAL NOT NULL,
              disabled INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS sessions(
              digest TEXT PRIMARY KEY, user_id TEXT NOT NULL, created REAL NOT NULL,
              expires REAL NOT NULL);
            """
        )
        self.failures: dict[str, list[float]] = {}

    def close(self):
        self.db.close()

    # ---- accounts ---------------------------------------------------------------------
    def create_user(self, username: str, password: str) -> dict:
        if not USERNAME.fullmatch(username or ""):
            raise EngineError(
                "Username must be 3-40 characters: letters, digits, dot, dash or underscore."
            )
        self._check_password(password)
        salt = secrets.token_bytes(16)
        user_id = "u" + uuid.uuid4().hex[:20]
        with self.lock:
            try:
                self.db.execute(
                    "INSERT INTO users VALUES (?,?,?,?,?,0)",
                    [user_id, username, salt, _hash(password, salt), time.time()],
                )
                self.db.commit()
            except sqlite3.IntegrityError as exc:
                raise EngineError("That username is already taken.") from exc
        self.data_dir(user_id).mkdir(parents=True, exist_ok=True)
        return {"id": user_id, "username": username}

    @staticmethod
    def _check_password(password):
        if not isinstance(password, str) or len(password) < MIN_PASSWORD:
            raise EngineError(f"Password must be at least {MIN_PASSWORD} characters.")
        if len(password) > 200:
            raise EngineError("Password is too long.")

    def set_password(self, username: str, password: str):
        self._check_password(password)
        salt = secrets.token_bytes(16)
        with self.lock:
            row = self.db.execute("SELECT id FROM users WHERE username=?", [username]).fetchone()
            if not row:
                raise EngineError("No such user.")
            self.db.execute(
                "UPDATE users SET salt=?, hash=? WHERE id=?",
                [salt, _hash(password, salt), row[0]],
            )
            self.db.execute("DELETE FROM sessions WHERE user_id=?", [row[0]])
            self.db.commit()

    def delete_user(self, username: str, purge: bool = False) -> str:
        with self.lock:
            row = self.db.execute("SELECT id FROM users WHERE username=?", [username]).fetchone()
            if not row:
                raise EngineError("No such user.")
            self.db.execute("DELETE FROM sessions WHERE user_id=?", [row[0]])
            self.db.execute("DELETE FROM users WHERE id=?", [row[0]])
            self.db.commit()
        if purge:
            shutil.rmtree(self.data_dir(row[0]), ignore_errors=True)
        return row[0]

    def list_users(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT id, username, created, disabled FROM users ORDER BY created"
            ).fetchall()
        return [
            {"id": r[0], "username": r[1], "created": r[2], "disabled": bool(r[3])} for r in rows
        ]

    def has_users(self) -> bool:
        with self.lock:
            return self.db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

    def data_dir(self, user_id: str) -> Path:
        if not re.fullmatch(r"u[0-9a-f]{20}", user_id):
            raise EngineError("Invalid account id.")
        return self.users_dir / user_id

    # ---- login ------------------------------------------------------------------------
    def _throttled(self, key: str) -> bool:
        now = time.time()
        recent = [t for t in self.failures.get(key, []) if now - t < 300]
        self.failures[key] = recent
        return len(recent) >= 5

    def login(self, username: str, password: str, client: str = "") -> tuple[str, dict]:
        key = f"{(username or '').lower()}|{client}"
        if self._throttled(key):
            raise EngineError("Too many failed sign-in attempts. Wait a few minutes and retry.")
        with self.lock:
            row = self.db.execute(
                "SELECT id, username, salt, hash, disabled FROM users WHERE username=?",
                [username or ""],
            ).fetchone()
        salt = row[2] if row else _DUMMY_SALT
        candidate = _hash(password if isinstance(password, str) else "", salt)
        good = bool(row) and not row[4] and hmac.compare_digest(candidate, row[3])
        if not good:
            self.failures.setdefault(key, []).append(time.time())
            raise EngineError("Incorrect username or password.")
        self.failures.pop(key, None)
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE expires < ?", [now])
            self.db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?)",
                [_digest(token), row[0], now, now + SESSION_SECONDS],
            )
            self.db.commit()
        return token, {"id": row[0], "username": row[1]}

    def resolve(self, token: str | None) -> dict | None:
        if not token:
            return None
        with self.lock:
            row = self.db.execute(
                "SELECT u.id, u.username, s.expires, u.disabled FROM sessions s "
                "JOIN users u ON u.id = s.user_id WHERE s.digest=?",
                [_digest(token)],
            ).fetchone()
        if not row or row[3] or row[2] < time.time():
            return None
        return {"id": row[0], "username": row[1]}

    def logout(self, token: str | None):
        if token:
            with self.lock:
                self.db.execute("DELETE FROM sessions WHERE digest=?", [_digest(token)])
                self.db.commit()
