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

from core.config import settings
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
    keys = row.keys()
    return {"id": row["id"], "username": row["username"],
            "display_name": row["display_name"], "created_at": row["created_at"],
            "role": row["role"] if "role" in keys else "user",
            "status": row["status"] if "status" in keys else "approved"}


def registration_mode() -> str:
    mode = (settings.registration_mode or "").strip().lower()
    if mode in ("open", "invite", "closed"):
        return mode
    return "invite" if settings.auth_required else "open"


def register(username: str, password: str, display_name: str = "",
             invite_code: str = "") -> dict:
    """Create an account. First account = owner, always approved.
    Invite mode: valid invite code approves now, otherwise the account
    is pending until the owner approves it (no token yet).
    Closed mode: no new accounts. Raises ValueError on bad input."""
    init_db()
    username = username.strip().lower()
    if not _USERNAME_RE.match(username):
        raise ValueError("Username must be 3-32 characters: a-z, 0-9, _ . -")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    mode = registration_mode()
    with get_connection() as conn:
        if conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            raise ValueError("This username is already taken.")
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        first = count == 0
        if mode == "closed" and not first:
            raise ValueError("Registration is closed. Ask the owner, Yasir, for an account.")
        invite_ok = (bool(settings.invite_code)
                     and hmac.compare_digest(invite_code.strip(), settings.invite_code))
        # Owner-username squatting: registering "yasir" first-come in
        # open/invite mode would seize super-admin or lock the real
        # owner out (pending forever, nobody can approve). After the
        # very first account, the owner name needs the invite code.
        if (username == settings.owner_username.strip().lower()
                and not first and not invite_ok and mode != "open"):
            raise ValueError("This username is reserved for the owner. "
                             "Ask Yasir for an account with another name.")
        approved = first or mode == "open" or invite_ok
        # Super admin is ONLY the configured owner username (yasir).
        # Registering first, or any role value, never makes a super admin.
        role = "owner" if username == settings.owner_username.strip().lower() else "family"
        status = "approved" if approved else "pending"
        cur = conn.execute(
            "INSERT INTO users (username, display_name, password_hash, role, status)"
            " VALUES (?, ?, ?, ?, ?)",
            (username, display_name.strip()[:60] or username,
             _hash_password(password), role, status),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    if status == "pending":
        return {"user": _public(row), "token": None, "pending": True,
                "message": "Account created. Please wait — the owner, Yasir, "
                           "must approve it before you can log in."}
    return {"user": _public(row), "token": _new_session(row["id"]), "pending": False}


def is_super_admin(user_id: int) -> bool:
    """ONLY the configured owner username (default: yasir) is super
    admin. Server-side check on every admin endpoint; role column or
    registration order can never grant it."""
    if not user_id:
        return False
    return username_for(user_id).lower() == settings.owner_username.strip().lower()


def is_admin(user_id: int) -> bool:
    return is_super_admin(user_id)


def pending_users() -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM users WHERE status = 'pending' ORDER BY id").fetchall()
    return [_public(r) for r in rows]


def set_user_status(user_id: int, status: str) -> bool:
    if status not in ("approved", "rejected"):
        return False
    init_db()
    with get_connection() as conn:
        # Approving the owner account must be possible (pending owner
        # would otherwise be locked out forever); rejecting it is not.
        if status == "rejected":
            cur = conn.execute("UPDATE users SET status = ? WHERE id = ? AND role != 'owner'",
                               (status, user_id))
        else:
            cur = conn.execute("UPDATE users SET status = ? WHERE id = ?",
                               (status, user_id))
        conn.commit()
        if status == "rejected":
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            conn.commit()
        return cur.rowcount > 0


def login(username: str, password: str) -> dict | None:
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username.strip().lower(),)
        ).fetchone()
    if row is None or not _check_password(password, row["password_hash"]):
        return None
    if "status" in row.keys() and row["status"] != "approved":
        raise PermissionError(
            "Your account is waiting for approval from the owner, Yasir.")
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
            "WHERE s.token_hash = ?"
            " AND s.created_at >= datetime('now', '-90 days')",
            (_token_hash(token),),
        ).fetchone()
    if row is None or ("status" in row.keys() and row["status"] != "approved"):
        return None
    return _public(row)


def logout(token: str) -> bool:
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),)
        )
        conn.commit()
        return cur.rowcount > 0


ROLES = ("owner", "family", "limited", "kids")
# What each role may do. Owner: everything. Family: normal use, no
# admin/keys. Limited: chat, memory, dictionary, reminders only.
ROLE_PERMISSIONS = {
    "owner": {"chat", "memory", "dictionary", "reminders", "research",
              "video", "documents", "integrations", "ai_keys", "admin",
              "nettools", "vision"},
    "family": {"chat", "memory", "dictionary", "reminders", "research",
               "video", "documents", "nettools", "vision",
               "integrations", "ai_keys"},
    "limited": {"chat", "memory", "dictionary", "reminders"},
    # Kids mode: safe study only — no apps, keys, tools, research web.
    "kids": {"chat", "dictionary", "memory"},
}


def user_role(user_id: int) -> str:
    if is_super_admin(user_id):
        return "owner"
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    role = row["role"] if row else "family"
    return role if role in ROLES else "family"


def can(user_id: int, permission: str) -> bool:
    if user_id == 0:
        return True  # legacy/local no-login mode
    return permission in ROLE_PERMISSIONS.get(user_role(user_id), set())


def set_role(user_id: int, role: str) -> bool:
    if role not in ROLES:
        return False
    if role == "owner" and not is_super_admin(user_id):
        return False  # owner/super admin is yasir only, never assignable
    init_db()
    with get_connection() as conn:
        cur = conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        conn.commit()
        return cur.rowcount > 0


def list_users() -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY id").fetchall()
    return [_public(r) for r in rows]


def username_for(user_id: int) -> str:
    """Current account's username ('' for legacy/no-login)."""
    if not user_id:
        return ""
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT username FROM users WHERE id = ?",
                           (user_id,)).fetchone()
    return row["username"] if row else ""
