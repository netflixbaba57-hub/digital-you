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
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    _db_path().parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL DEFAULT 'personal',
                content TEXT NOT NULL,
                source TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.commit()
