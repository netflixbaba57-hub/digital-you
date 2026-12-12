"""Multi-user login + per-user data isolation.

Each user has a separate account (username + password, PBKDF2 hash).
Login returns a random session token; only its SHA-256 hash is stored.
The auth middleware resolves the Bearer token and sets ``current_user_id``
for the request; data services scope every query to that user, so one
login can never see another user's memories, personality samples,
videos, documents, tasks or reminders.

User 0 is the legacy/shared space: the seeded educational corpus
(source ``corpus:...``) is shared read-only knowledge for every user,
while legacy personal rows (user_id=0, non-corpus) stay invisible to
registered users.
"""

from __future__ import annotations

import contextvars
import hashlib
import hmac
import re
import secrets

from database.db import get_connection, init_db

current_user_id: contextvars.ContextVar[int] = contextvars.ContextVar(
    "current_user_id", default=0
)

_USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
_PBKDF2_ROUNDS = 240_000


def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), _PBKDF2_ROUNDS
    ).hex()
    return f"pbkdf2${salt}${digest}"


def _check_password(password: str, stored: str) -> bool:
    try:
        _, salt, _ = stored.split("$", 2)
    except ValueError:
        return False
    return hmac.compare_digest(_hash_password(password, salt), stored)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _public(row) -> dict:
    return {"id": row["id"], "username": row["username"],
            "display_name": row["display_name"], "created_at": row["created_at"]}


def register(username: str, password: str, display_name: str = "") -> dict:
    """Create an account + session. Raises ValueError on bad input/taken name."""
    init_db()
    username = username.strip().lower()
    if not _USERNAME_RE.match(username):
        raise ValueError("username 3-32 characters ho: a-z, 0-9, _ . -")
    if len(password) < 6:
        raise ValueError("password kam se kam 6 characters ka ho")
    with get_connection() as conn:
        if conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            raise ValueError("ye username pehle se liya hua hai")
        cur = conn.execute(
            "INSERT INTO users (username, display_name, password_hash) VALUES (?, ?, ?)",
            (username, display_name.strip() or username, _hash_password(password)),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {"user": _public(row), "token": _new_session(row["id"])}


def login(username: str, password: str) -> dict | None:
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username.strip().lower(),)
        ).fetchone()
    if row is None or not _check_password(password, row["password_hash"]):
        return None
    return {"user": _public(row), "token": _new_session(row["id"])}


def _new_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id) VALUES (?, ?)",
            (_token_hash(token), user_id),
        )
        conn.commit()
    return token


def user_for_token(token: str) -> dict | None:
    if not token:
        return None
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ?",
            (_token_hash(token),),
        ).fetchone()
    return _public(row) if row else None


def logout(token: str) -> bool:
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),)
        )
        conn.commit()
        return cur.rowcount > 0
