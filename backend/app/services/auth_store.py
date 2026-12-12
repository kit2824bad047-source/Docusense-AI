"""Local SQLite account and opaque-session storage."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status


PBKDF2_ITERATIONS = 200_000
SESSION_DAYS = 30


class AuthStore:
    def __init__(self, upload_dir: str) -> None:
        self.directory = Path(upload_dir)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.database_path = self.directory / "auth.sqlite3"
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            try:
                import os
                if os.name != "nt":
                    os.chmod(self.database_path, 0o600)
            except OSError:
                pass
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS rate_limit_hits (
                    endpoint TEXT NOT NULL,
                    client_key TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS rate_limit_lookup
                    ON rate_limit_hits(endpoint,client_key,occurred_at);
                """
            )

    def register(self, email: str, password: str, display_name: str) -> dict[str, Any]:
        email = email.strip().casefold()
        display_name = display_name.strip()
        if not email or len(email) > 254:
            raise HTTPException(status_code=422, detail="A valid email is required.")
        if not display_name or len(display_name) > 120:
            raise HTTPException(status_code=422, detail="A display name is required.")
        if len(password) < 10 or len(password) > 128:
            raise HTTPException(status_code=422, detail="Password must be between 10 and 128 characters.")

        with self._connect() as connection:
            existing = connection.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing:
                raise HTTPException(status_code=409, detail="Registration could not be completed.")
            first_user = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            salt = secrets.token_hex(16)
            password_hash = self._hash_password(password, salt)
            user_id = uuid.uuid4().hex
            now = datetime.now(timezone.utc).isoformat()
            connection.execute(
                "INSERT INTO users (id,email,display_name,password_salt,password_hash,created_at) VALUES (?,?,?,?,?,?)",
                (user_id, email, display_name, salt, password_hash, now),
            )
        return {"user_id": user_id, "email": email, "display_name": display_name, "first_user": first_user}

    def login(self, email: str, password: str) -> dict[str, Any]:
        email = email.strip().casefold()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id,email,display_name,password_salt,password_hash FROM users WHERE email = ?",
                (email,),
            ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Incorrect email or password.")
        candidate = self._hash_password(password, row["password_salt"])
        if not hmac.compare_digest(candidate, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Incorrect email or password.")
        return self.create_session(row["id"])

    def create_session(self, user_id: str) -> dict[str, Any]:
        token = secrets.token_urlsafe(48)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=SESSION_DAYS)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id,email,display_name FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=401, detail="User session is invalid.")
            connection.execute(
                "INSERT INTO sessions (token_hash,user_id,expires_at,created_at) VALUES (?,?,?,?)",
                (token_hash, user_id, expires.isoformat(), now.isoformat()),
            )
            connection.execute(
                "DELETE FROM sessions WHERE expires_at < ?",
                (now.isoformat(),),
            )
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": SESSION_DAYS * 24 * 60 * 60,
            "user": {"id": row["id"], "email": row["email"], "display_name": row["display_name"]},
        }

    def authenticate(self, token: str) -> dict[str, str]:
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required.")
        self.cleanup_sessions()
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT u.id,u.email,u.display_name,s.expires_at
                FROM sessions s JOIN users u ON u.id=s.user_id
                WHERE s.token_hash=? AND s.expires_at>?
                """,
                (token_hash, now),
            ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Session is missing or expired.")
        return {"id": row["id"], "email": row["email"], "display_name": row["display_name"]}

    def logout(self, token: str) -> None:
        if not token:
            return
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._connect() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))

    def revoke_all(self, user_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))

    def cleanup_sessions(self) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            return cursor.rowcount

    def check_rate_limit(
        self,
        endpoint: str,
        client_key: str,
        window_seconds: int,
        max_requests: int,
    ) -> tuple[bool, int]:
        now = datetime.now(timezone.utc)
        cutoff = (now - timedelta(seconds=window_seconds)).isoformat()
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM rate_limit_hits WHERE occurred_at <= ?",
                (cutoff,),
            )
            count = connection.execute(
                """
                SELECT COUNT(*) FROM rate_limit_hits
                WHERE endpoint=? AND client_key=? AND occurred_at>?
                """,
                (endpoint, client_key, cutoff),
            ).fetchone()[0]
            if count >= max_requests:
                oldest = connection.execute(
                    """
                    SELECT occurred_at FROM rate_limit_hits
                    WHERE endpoint=? AND client_key=? AND occurred_at>?
                    ORDER BY occurred_at ASC LIMIT 1
                    """,
                    (endpoint, client_key, cutoff),
                ).fetchone()
                retry_after = window_seconds
                if oldest:
                    occurred = datetime.fromisoformat(oldest["occurred_at"])
                    retry_after = max(1, int((occurred + timedelta(seconds=window_seconds) - now).total_seconds()))
                return False, retry_after
            connection.execute(
                "INSERT INTO rate_limit_hits(endpoint,client_key,occurred_at) VALUES (?,?,?)",
                (endpoint, client_key, now.isoformat()),
            )
            return True, 0

    @staticmethod
    def _hash_password(password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            PBKDF2_ITERATIONS,
        ).hex()
