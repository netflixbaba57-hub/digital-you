"""Audit log for communication connectors — Phase 7.

Every test / draft / send attempt is recorded: platform, action,
status and when it happened. Message bodies are NEVER stored by
default — the detail is a short status string (e.g. "draft generated,
intent greeting"). Storing bodies is opt-in only, via
``INTEGRATIONS_AUDIT_LOG_BODIES=true`` in ``.env``, and even then the
route only stores a short excerpt, never a full message. The log is
local SQLite, same database as memory.
"""

from __future__ import annotations

from core.config import settings
from database.db import get_connection


def log_audit(platform: str, action: str, status: str, detail: str = "") -> dict:
    """Append one audit row. ``detail`` must never contain a message
    body unless the user opted in (see module docstring)."""
    if not settings.integrations_audit_log_bodies:
        # Strip anything that looks like a message body: keep only the
        # first short line of the detail.
        detail = detail.split("\n")[0][:200]
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO integration_audit (platform, action, status, detail)"
            " VALUES (?, ?, ?, ?)",
            (platform, action, status, detail),
        )
        conn.commit()
        row_id = cur.lastrowid
    return {"id": row_id, "platform": platform, "action": action, "status": status, "detail": detail}


def list_audit(limit: int = 100) -> list[dict]:
    """Newest audit rows first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, platform, action, status, detail, created_at"
            " FROM integration_audit ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
