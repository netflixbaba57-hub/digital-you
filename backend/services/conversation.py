"""Persistent chat history + auto-remember (per user).

History survives app reopen / new session: every turn is stored, the
last turns + a rolling summary go into the brain context, and clear
facts the user states (name, work, preferences, decisions, network
details, "remember this") are saved to personal memory automatically.
"""
from __future__ import annotations
import re
from database.db import get_connection, init_db
from services.auth_users import current_user_id
from services.memory_service import add_memory

def _ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
        role TEXT NOT NULL, content TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS conversation_summaries (
        user_id INTEGER PRIMARY KEY, summary TEXT NOT NULL DEFAULT '',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")

def save_turn(role: str, content: str) -> None:
    if not content.strip():
        return
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        conn.execute("INSERT INTO conversations (user_id, role, content) VALUES (?,?,?)",
                     (current_user_id.get(), role, content[:8000]))
        conn.commit()
    _maybe_summarize()

def recent_history(limit: int = 20) -> list[dict]:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        rows = conn.execute(
            "SELECT role, content FROM conversations WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (current_user_id.get(), limit)).fetchall()
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]

def clear_history() -> int:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        cur = conn.execute("DELETE FROM conversations WHERE user_id=?", (current_user_id.get(),))
        conn.execute("DELETE FROM conversation_summaries WHERE user_id=?", (current_user_id.get(),))
        conn.commit()
        return cur.rowcount

def get_summary() -> str:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        row = conn.execute("SELECT summary FROM conversation_summaries WHERE user_id=?",
                           (current_user_id.get(),)).fetchone()
    return row[0] if row else ""

def _maybe_summarize() -> None:
    """Rolling summary: when >60 turns, summarise oldest user facts."""
    init_db()
    uid = current_user_id.get()
    with get_connection() as conn:
        _ensure(conn)
        count = conn.execute("SELECT COUNT(*) FROM conversations WHERE user_id=?", (uid,)).fetchone()[0]
        if count <= 60:
            return
        rows = conn.execute(
            "SELECT id, role, content FROM conversations WHERE user_id=? ORDER BY id ASC LIMIT ?",
            (uid, count - 40)).fetchall()
        user_lines = [r[2] for r in rows if r[1] == "user"]
        summary = "Earlier conversation: " + " | ".join(user_lines[-20:])[:2000]
        conn.execute(
            "INSERT INTO conversation_summaries (user_id, summary) VALUES (?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET summary=excluded.summary, updated_at=CURRENT_TIMESTAMP",
            (uid, summary))
        conn.executemany("DELETE FROM conversations WHERE id=?", [(r[0],) for r in rows])
        conn.commit()

_PATTERNS = [
    (r"\b(?:my name is|mera naam|mera name)\s+([A-Za-z][\w ]{1,40})", "personal", "User's name is {}"),
    (r"\b(?:i live in|main rehta hun|mein rehta hun|mera sheher)\s+([A-Za-z][\w ]{1,40})", "personal", "User lives in {}"),
    (r"\b(?:i work as|i am a|main ek|mera kaam|my job is|i work in)\s+([A-Za-z][\w /-]{2,60})", "personal", "User's work: {}"),
    (r"\b(?:i like|i love|mujhe pasand hai|meri pasand)\s+([A-Za-z][\w ]{2,60})", "preferences", "User likes {}"),
    (r"\b(?:i don'?t like|mujhe pasand nahi)\s+([A-Za-z][\w ]{2,60})", "preferences", "User does not like {}"),
    (r"\b(?:remember this|remember that|yaad rakho|yaad rakhna|note kar lo)[:\s]+(.{4,200})", "personal", "{}"),
    (r"\b(?:we decided|i decided|decision hai|final hai|tay ho gaya)[:\s]+(.{4,200})", "decisions", "Decision: {}"),
    (r"\b((?:mikrotik|pfsense|esxi|server|router|nvr|camera|vm)\b[^.]{0,80}?\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?)", "personal", "Network detail: {}"),
    (r"^(?:no|nahi|wrong|galat)[,.!\s]+(?:the correct (?:answer )?is|sahi ye hai|sahi hai)[:\s]+(.{4,300})", "personal", "Corrected knowledge: {}"),
]

def auto_remember(message: str) -> list[str]:
    """Extract clear facts and save to personal memory. Returns notes."""
    try:
        from services.brain_profile import learning_enabled
        if not learning_enabled():
            return []
    except Exception:
        pass
    saved = []
    low = message.strip()
    for pattern, category, template in _PATTERNS:
        m = re.search(pattern, low, re.IGNORECASE)
        if not m:
            continue
        fact = template.format(m.group(1).strip(" .")).strip()
        if len(fact) < 8:
            continue
        try:
            add_memory(category, fact, source="auto-chat")
            saved.append(fact)
        except Exception:
            pass
    return saved
