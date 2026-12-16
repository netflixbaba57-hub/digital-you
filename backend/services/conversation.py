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
    conn.execute("""CREATE TABLE IF NOT EXISTS conversation_threads (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
        title TEXT NOT NULL DEFAULT 'New chat', summary TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    cols=[r[1] for r in conn.execute("PRAGMA table_info(conversations)")]
    if "conversation_id" not in cols:
        conn.execute("ALTER TABLE conversations ADD COLUMN conversation_id INTEGER")
    # legacy turns -> default thread per user
    row=conn.execute("SELECT id FROM conversation_threads WHERE user_id=? ORDER BY id LIMIT 1",(current_user_id.get(),)).fetchone()
    if row is None:
        cur=conn.execute("INSERT INTO conversation_threads (user_id,title) VALUES (?,'My chat')",(current_user_id.get(),))
        tid=cur.lastrowid
    else:
        tid=row[0]
    conn.execute("UPDATE conversations SET conversation_id=? WHERE user_id=? AND conversation_id IS NULL",(tid,current_user_id.get()))
    return tid

def default_thread_id() -> int:
    init_db()
    with get_connection() as conn:
        tid=_ensure(conn); conn.commit(); return tid

def resolve_thread(conversation_id=None) -> int:
    init_db()
    with get_connection() as conn:
        tid=_ensure(conn)
        if conversation_id:
            row=conn.execute("SELECT id FROM conversation_threads WHERE id=? AND user_id=?",(conversation_id,current_user_id.get())).fetchone()
            if row: return row[0]
        conn.commit(); return tid

def list_threads() -> list[dict]:
    init_db()
    with get_connection() as conn:
        _ensure(conn); conn.commit()
        rows=conn.execute("SELECT id,title,created_at,updated_at FROM conversation_threads WHERE user_id=? ORDER BY updated_at DESC,id DESC",(current_user_id.get(),)).fetchall()
    return [{"id":r[0],"title":r[1],"created_at":str(r[2]),"updated_at":str(r[3])} for r in rows]

def create_thread(title="New chat") -> dict:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        cur=conn.execute("INSERT INTO conversation_threads (user_id,title) VALUES (?,?)",(current_user_id.get(),(title or "New chat")[:80]))
        conn.commit(); tid=cur.lastrowid
    return {"id":tid,"title":(title or "New chat")[:80]}

def rename_thread(conversation_id,title) -> bool:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        cur=conn.execute("UPDATE conversation_threads SET title=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=?",((title or "New chat")[:80],conversation_id,current_user_id.get()))
        conn.commit(); return cur.rowcount>0

def delete_thread(conversation_id) -> bool:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        cur=conn.execute("DELETE FROM conversation_threads WHERE id=? AND user_id=?",(conversation_id,current_user_id.get()))
        if cur.rowcount:
            conn.execute("DELETE FROM conversations WHERE conversation_id=? AND user_id=?",(conversation_id,current_user_id.get()))
        conn.commit(); return cur.rowcount>0

def save_turn(role: str, content: str, conversation_id=None) -> int:
    if not content.strip():
        return
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        tid=_ensure(conn)
        if conversation_id:
            row=conn.execute("SELECT id FROM conversation_threads WHERE id=? AND user_id=?",(conversation_id,current_user_id.get())).fetchone()
            if row: tid=row[0]
        conn.execute("INSERT INTO conversations (user_id, role, content, conversation_id) VALUES (?,?,?,?)",
                     (current_user_id.get(), role, content[:8000], tid))
        # auto-title from first user message
        if role=="user":
            t=conn.execute("SELECT title FROM conversation_threads WHERE id=?",(tid,)).fetchone()
            if t and t[0] in ("New chat","My chat"):
                conn.execute("UPDATE conversation_threads SET title=? WHERE id=?",(content.strip()[:48],tid))
        conn.execute("UPDATE conversation_threads SET updated_at=CURRENT_TIMESTAMP WHERE id=?",(tid,))
        conn.commit()
    _maybe_summarize(tid)
    return tid

def recent_history(limit: int = 20, conversation_id=None) -> list[dict]:
    limit = max(1, min(int(limit), 500))
    init_db()
    with get_connection() as conn:
        tid=_ensure(conn)
        if conversation_id:
            row=conn.execute("SELECT id FROM conversation_threads WHERE id=? AND user_id=?",(conversation_id,current_user_id.get())).fetchone()
            if row: tid=row[0]
        rows = conn.execute(
            "SELECT role, content FROM conversations WHERE user_id=? AND conversation_id=? ORDER BY id DESC LIMIT ?",
            (current_user_id.get(), tid, limit)).fetchall()
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]

def clear_history(conversation_id=None) -> int:
    """Clear one thread. Returns -1 when a named thread is not the
    caller's (never silently clear the default thread instead)."""
    init_db()
    with get_connection() as conn:
        tid=_ensure(conn)
        if conversation_id:
            row=conn.execute("SELECT id FROM conversation_threads WHERE id=? AND user_id=?",(conversation_id,current_user_id.get())).fetchone()
            if not row:
                conn.commit(); return -1
            tid=row[0]
        cur = conn.execute("DELETE FROM conversations WHERE user_id=? AND conversation_id=?", (current_user_id.get(), tid))
        conn.execute("UPDATE conversation_threads SET summary='' WHERE id=?", (tid,))
        conn.commit()
        return cur.rowcount

def get_summary(conversation_id=None) -> str:
    init_db()
    with get_connection() as conn:
        tid=_ensure(conn)
        if conversation_id:
            r=conn.execute("SELECT id FROM conversation_threads WHERE id=? AND user_id=?",(conversation_id,current_user_id.get())).fetchone()
            if r: tid=r[0]
        row = conn.execute("SELECT summary FROM conversation_threads WHERE id=?",(tid,)).fetchone()
    return row[0] if row else ""

def _maybe_summarize(conversation_id=None) -> None:
    """Rolling summary: when >60 turns, summarise oldest user facts."""
    init_db()
    uid = current_user_id.get()
    with get_connection() as conn:
        tid=_ensure(conn)
        if conversation_id: tid=conversation_id
        count = conn.execute("SELECT COUNT(*) FROM conversations WHERE user_id=? AND conversation_id=?", (uid, tid)).fetchone()[0]
        if count <= 60:
            return
        rows = conn.execute(
            "SELECT id, role, content FROM conversations WHERE user_id=? AND conversation_id=? ORDER BY id ASC LIMIT ?",
            (uid, tid, count - 40)).fetchall()
        user_lines = [r[2] for r in rows if r[1] == "user"]
        summary = "Earlier conversation: " + " | ".join(user_lines[-20:])[:2000]
        conn.execute("UPDATE conversation_threads SET summary=? WHERE id=? AND user_id=?",(summary,tid,uid))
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
