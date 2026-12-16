"""SQLite memory store — Phase 1 stub for the Phase 5 pgvector memory system."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from core.config import settings


def _db_path() -> Path:
    url = settings.database_url
    path = url.removeprefix("sqlite:///")
    return Path(path)


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    # WAL + relaxed sync: reads do not block the writer and commits are
    # fast on the small VM disk; busy_timeout avoids "database is locked".
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA cache_size=-8000")
    return conn


_initialized: set[str] = set()


def init_db() -> None:
    """Create tables/indexes once per process per DB file.

    Services call init_db() before almost every query; re-running ~30
    CREATE/PRAGMA statements each time was pure delay on every action
    (chat, dictionary, integrations list, memory search)."""
    key = str(_db_path())
    if key in _initialized:
        return
    _db_path().parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        # Phase 5: permanent memory — local embedding vector (JSON) and
        # updated_at. Added by migration so Phase 1–4 databases keep
        # every row they already have; old rows get their embedding
        # backfilled lazily the first time they are searched.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL DEFAULT 'personal',
                content TEXT NOT NULL,
                source TEXT,
                embedding TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(memories)").fetchall()}
        if "embedding" not in cols:
            conn.execute("ALTER TABLE memories ADD COLUMN embedding TEXT")
        if "updated_at" not in cols:
            conn.execute("ALTER TABLE memories ADD COLUMN updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        # Phase 4: personality samples — the user's own messages, stored
        # locally only. The learned profile is computed from these rows
        # (see services/personality.py); no voice model lives here.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS personality_samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        # Phase 6: learned videos — one row per uploaded video, with its
        # transcript / summary / key points stored inline (the video file
        # itself lives under storage/videos/ and is never committed).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                original_filename TEXT,
                status TEXT NOT NULL DEFAULT 'processing',
                transcript TEXT,
                summary TEXT,
                key_points TEXT,
                notes TEXT,
                duration_seconds REAL,
                file_size INTEGER,
                error TEXT,
                memory_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        # Phase 7: communication integrations audit log — every test /
        # draft / send attempt, with no message bodies by default.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS integration_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                detail TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        # Phase 8: personal AI responder — settings (single row, id=1),
        # inbox of incoming messages (test/simulated in this phase;
        # Phase 7 connectors are the real source), and history of
        # every decision / send / rejection. Drafts and replies are
        # stored locally only — they are loly's own messages.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS responder_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                mode TEXT NOT NULL DEFAULT 'manual',
                allowed_categories TEXT NOT NULL DEFAULT '["family", "friends"]',
                routine_templates TEXT NOT NULL DEFAULT '{}',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS responder_inbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                sender TEXT NOT NULL,
                sender_category TEXT NOT NULL DEFAULT 'unknown',
                message TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'low',
                status TEXT NOT NULL DEFAULT 'new',
                decision_action TEXT,
                draft_reply TEXT,
                confidence REAL,
                reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS responder_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                inbox_id INTEGER,
                platform TEXT NOT NULL,
                sender TEXT NOT NULL,
                sender_category TEXT NOT NULL DEFAULT 'unknown',
                action TEXT NOT NULL,
                decision TEXT NOT NULL,
                draft_reply TEXT,
                reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        # Phase 9: advanced intelligence — multi-step task runs,
        # scheduled reminders (stored notes; no daemon / push), and
        # uploaded .txt/.md documents (text only, stored locally).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS task_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                instruction TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'english',
                plan TEXT NOT NULL DEFAULT '[]',
                final_answer TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'done',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS scheduled_reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                remind_at TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'low',
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        # Phase 10: security audit log — sensitive actions only
        # (backup export/import, erase, token store/delete). No values,
        # no message bodies, ever.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS security_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                detail TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        # Multi-user login: separate accounts, session tokens (hash only),
        # and a user_id on every personal-data table so one login can
        # never see another user's data. user_id=0 = legacy/shared corpus.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        for ddl in (
            """CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT, amount REAL NOT NULL,
                category TEXT NOT NULL DEFAULT 'general', note TEXT DEFAULT '',
                spent_at TEXT NOT NULL, user_id INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT DEFAULT '',
                PRIMARY KEY (user_id, key))""",
            """CREATE TABLE IF NOT EXISTS meetings (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT DEFAULT 'Meeting',
                transcript TEXT DEFAULT '', summary TEXT DEFAULT '',
                action_items TEXT DEFAULT '[]', user_id INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                starts_at TEXT NOT NULL, note TEXT DEFAULT '',
                user_id INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                phone TEXT DEFAULT '', balance REAL NOT NULL DEFAULT 0,
                notes TEXT DEFAULT '', user_id INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS customer_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER NOT NULL,
                item TEXT NOT NULL, amount REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                user_id INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT NOT NULL,
                quantity REAL NOT NULL DEFAULT 0, unit TEXT DEFAULT 'pcs',
                low_at REAL NOT NULL DEFAULT 5,
                user_id INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        ):
            conn.execute(ddl)
        ucols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "role" not in ucols:
            conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
        if "status" not in ucols:
            conn.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'approved'")
        for table in ("memories", "personality_samples", "videos",
                      "documents", "task_runs", "scheduled_reminders",
                      "responder_inbox", "responder_history",
                      "integration_audit", "security_audit"):
            tcols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if "user_id" not in tcols:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0"
                )
        for ddl in (
            "CREATE INDEX IF NOT EXISTS idx_memories_user ON memories(user_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_memories_user_cat ON memories(user_id, category, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)",
            "CREATE INDEX IF NOT EXISTS idx_documents_user ON documents(user_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_videos_user ON videos(user_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_reminders_user ON scheduled_reminders(user_id, status, remind_at)",
            "CREATE INDEX IF NOT EXISTS idx_integration_audit_id ON integration_audit(id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_expenses_user ON expenses(user_id, id DESC)",
        ):
            try:
                conn.execute(ddl)
            except Exception:
                pass
        # Responder settings per user: old schema had CHECK(id=1) single
        # global row shared by every login. Rebuild keyed by user_id.
        rs_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table'"
            " AND name='responder_settings'").fetchone()
        if rs_sql and "user_id" not in (rs_sql[0] or ""):
            conn.execute("ALTER TABLE responder_settings RENAME TO responder_settings_old")
            conn.execute(
                """CREATE TABLE responder_settings (
                    user_id INTEGER PRIMARY KEY,
                    mode TEXT NOT NULL DEFAULT 'manual',
                    allowed_categories TEXT NOT NULL DEFAULT '["family", "friends"]',
                    routine_templates TEXT NOT NULL DEFAULT '{}',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
            conn.execute(
                "INSERT OR IGNORE INTO responder_settings"
                " (user_id, mode, allowed_categories, routine_templates)"
                " SELECT 0, mode, allowed_categories, routine_templates"
                " FROM responder_settings_old")
            conn.execute("DROP TABLE responder_settings_old")
        conn.commit()
    _initialized.add(key)
