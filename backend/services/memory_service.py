"""Memory service — Phase 1 (SQLite). Phase 5 replaces storage with pgvector + embeddings."""

from __future__ import annotations

from database.db import get_connection, init_db

VALID_CATEGORIES = {"personal", "conversational", "preferences", "educational", "instructions", "decisions"}


def add_memory(category: str, content: str, source: str | None = None) -> dict:
    init_db()
    category = category if category in VALID_CATEGORIES else "personal"
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO memories (category, content, source) VALUES (?, ?, ?)",
            (category, content.strip(), source),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def list_memories(category: str | None = None, limit: int = 100) -> list[dict]:
    init_db()
    with get_connection() as conn:
        if category:
            rows = conn.execute(
                "SELECT * FROM memories WHERE category = ? ORDER BY id DESC LIMIT ?",
                (category, limit),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM memories ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def delete_memory(memory_id: int) -> bool:
    init_db()
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        conn.commit()
        return cur.rowcount > 0
