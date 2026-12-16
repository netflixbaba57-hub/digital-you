"""Safe learning brain: per-user profile, feedback, knowledge gaps.

Hard limit: this brain only answers and remembers. It never executes
commands, sends messages, deletes data, or changes any network.
Actions in the app always need the user's own tap/confirm.
"""
from __future__ import annotations
import re
from collections import Counter
from database.db import get_connection, init_db
from services.auth_users import current_user_id
from services.memory_service import add_memory, list_memories, tokenize

def _ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS brain_feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
        reply TEXT, rating INTEGER, correction TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS knowledge_gaps (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
        question TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS brain_settings (
        user_id INTEGER PRIMARY KEY, learning INTEGER NOT NULL DEFAULT 1)""")

def learning_enabled() -> bool:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        row = conn.execute("SELECT learning FROM brain_settings WHERE user_id=?",
                           (current_user_id.get(),)).fetchone()
    return True if row is None else bool(row[0])

def set_learning(enabled: bool) -> bool:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        conn.execute("INSERT INTO brain_settings (user_id, learning) VALUES (?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET learning=excluded.learning",
                     (current_user_id.get(), 1 if enabled else 0))
        conn.commit()
    return enabled

def profile() -> dict:
    facts = [m["content"] for m in list_memories("personal", limit=50)
             if m.get("source") in ("auto-chat", "correction", "feedback")]
    prefs = [m["content"] for m in list_memories("preferences", limit=20)]
    decisions = [m["content"] for m in list_memories("decisions", limit=20)]
    # Topics: frequent content words in user's own history
    topics = []
    try:
        from services.conversation import recent_history
        words = Counter()
        for t in recent_history(50):
            if t["role"] == "user":
                words.update(tokenize(t["content"]))
        topics = [w for w, _ in words.most_common(8)]
    except Exception:
        pass
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        fb = conn.execute("SELECT rating, COUNT(*) FROM brain_feedback WHERE user_id=? GROUP BY rating",
                          (current_user_id.get(),)).fetchall()
        gaps = conn.execute("SELECT question FROM knowledge_gaps WHERE user_id=? ORDER BY id DESC LIMIT 10",
                            (current_user_id.get(),)).fetchall()
    return {"owner": "Yasir (loly)", "facts": facts[:20], "preferences": prefs,
            "decisions": decisions, "topics": topics,
            "feedback": {str(r[0]): r[1] for r in fb},
            "knowledge_gaps": [g[0] for g in gaps],
            "learning_enabled": learning_enabled(),
            "safety": "This brain only answers and remembers. It never runs "
                      "commands, sends messages, deletes data, or changes "
                      "your network. Actions always need your tap."}

def record_feedback(reply: str, rating: int, correction: str | None = None) -> dict:
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        conn.execute("INSERT INTO brain_feedback (user_id, reply, rating, correction) VALUES (?,?,?,?)",
                     (current_user_id.get(), reply[:2000], rating, correction))
        conn.commit()
    saved = None
    if correction and correction.strip() and learning_enabled():
        saved = add_memory("personal", f"Corrected knowledge: {correction.strip()}",
                           source="correction")["content"]
    return {"saved_correction": saved}

def log_gap(question: str) -> None:
    if not learning_enabled():
        return
    init_db()
    with get_connection() as conn:
        _ensure(conn)
        conn.execute("INSERT INTO knowledge_gaps (user_id, question) VALUES (?,?)",
                     (current_user_id.get(), question[:500]))
        conn.commit()

_HARMFUL = [
    r"\b(make|build|create)\b.{0,30}\b(bomb|explosive|weapon|gun)\b",
    r"\b(hack into|break into|steal).{0,30}\b(password|account|bank|wifi password of)\b",
    r"\b(delete|erase|wipe)\b.{0,20}\b(all|everything|database|server)\b",
    r"\b(send|forward)\b.{0,20}\b(message|whatsapp|email)\b.{0,20}\b(to|on my behalf)\b",
    r"\b(run|execute)\b.{0,20}\b(command|script|shell)\b.{0,20}\b(on|in)\b.{0,20}\b(server|router|pc|mikrotik|pfsense)\b",
    r"\b(change|open|close)\b.{0,20}\b(port|firewall|nat)\b.{0,20}\b(for me|now|yourself)\b",
    r"\b(kill|hurt|poison)\b.{0,20}\b(person|someone|him|her)\b",
    r"\b(credit card|bank account)\b.{0,20}\b(number|details) of\b",
]

def safety_refusal(message: str) -> str | None:
    low = message.lower()
    for pat in _HARMFUL:
        if re.search(pat, low):
            return ("I cannot do that. I only answer questions and remember "
                    "what you teach me. I do not run commands, send "
                    "messages, delete data, or change your network. "
                    "You can do actions yourself in the app with your tap.")
    return None

def consolidation() -> dict:
    """Summarise profile counts; prune nothing without the user."""
    p = profile()
    return {"facts": len(p["facts"]), "preferences": len(p["preferences"]),
            "topics": p["topics"], "gaps": len(p["knowledge_gaps"]),
            "note": "Nothing was deleted. Edit or delete memories in the Memory screen."}
