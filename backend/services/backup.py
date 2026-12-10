"""Backup, restore and erase — Phase 10.

Everything is local: a backup is a JSON file the user downloads to their
own phone / PC. There is no cloud, no upload to any server, no paid API.

What a backup contains
----------------------
Memories, personality samples, responder settings, scheduled reminders,
uploaded documents (text), and learned-video metadata (title, summary,
key points — the video *files* themselves are not in the backup; re-add
them from the phone if needed). It never contains tokens or secrets:
``scrub_secrets`` removes any key whose name looks like a token /
secret / password / API key, at any depth, and the export test asserts
that. Personality samples are exported as plaintext (they are the user's
own words, in a file they control) — keep the file somewhere safe.

Restore
-------
Import validates the format first (``format == "digital-you-backup"``),
then requires ``{"confirm": true}`` — without it nothing changes.
Import *merges*: memories go through the normal duplicate check, so
re-importing the same backup does not double your memories. Reminders
with a bad time are skipped and reported, not fatal.

Erase
-----
``DELETE /api/data/erase`` with ``{"confirm": true}`` deletes *all* local
user data (memories, personality samples, videos + their files,
responder inbox/history/settings, task runs, reminders, documents +
their files, integration audit, security audit). The erase itself is
then written to the audit log as the only remaining row, so there is a
record that an erase happened — and nothing else.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from core.config import settings
from database.db import get_connection, init_db
from services import security
from services.memory_service import add_memory, list_memories
from services.personality import add_sample, get_profile, list_samples
from services.responder import get_settings as get_responder_settings
from services.responder import update_settings as update_responder_settings
from services.tasks import (
    add_document,
    get_document,
    list_documents,
    list_reminders,
    schedule_reminder,
)
from services.video import list_videos

BACKUP_FORMAT = "digital-you-backup"
BACKUP_VERSION = "1.0.0"
SUPPORTED_BACKUP_VERSIONS = {"1.0.0", "1", "0.10.0"}

# Tables wiped by erase, in dependency-free order (all plain deletes).
_ERASE_TABLES = (
    "memories",
    "personality_samples",
    "videos",
    "responder_inbox",
    "responder_history",
    "responder_settings",
    "task_runs",
    "scheduled_reminders",
    "documents",
    "integration_audit",
    "security_audit",
)


def scrub_secrets(data):
    """Recursively drop any dict key that looks like a secret/token/
    password/API key. Returns a scrubbed copy; the input is untouched."""
    if isinstance(data, dict):
        return {
            k: scrub_secrets(v)
            for k, v in data.items()
            if not security.SECRET_KEY_PATTERN.search(str(k))
        }
    if isinstance(data, list):
        return [scrub_secrets(v) for v in data]
    return data


def _video_metadata() -> list[dict]:
    videos = []
    for v in list_videos(limit=1000):
        videos.append(
            {
                "title": v.get("title"),
                "status": v.get("status"),
                "summary": v.get("summary"),
                "key_points": v.get("key_points") or [],
                "notes": v.get("notes") or [],
                "original_filename": v.get("original_filename"),
            }
        )
    return videos


def build_backup() -> dict:
    """Assemble the backup payload (scrubbed — no tokens/secrets)."""
    init_db()
    payload = {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "app": "digital-you",
        "memories": [
            {
                "category": m["category"],
                "content": m["content"],
                "source": m.get("source"),
                "created_at": m.get("created_at"),
            }
            for m in list_memories(limit=10000)
        ],
        "personality_samples": [s["content"] for s in list_samples(limit=10000)],
        "personality_profile": get_profile(),
        "responder_settings": get_responder_settings(),
        "reminders": [
            {
                "text": r["text"],
                "remind_at": r["remind_at"],
                "priority": r.get("priority", "low"),
                "status": r.get("status", "pending"),
            }
            for r in list_reminders(limit=10000)
        ],
        "documents": [
            {
                "title": full["title"],
                "filename": full.get("filename"),
                # Full text (list_documents truncates to a 500-char preview).
                "content": full.get("content", ""),
            }
            for d in list_documents(limit=10000)
            for full in [get_document(d["id"]) or d]
        ],
        "videos": _video_metadata(),
    }
    return scrub_secrets(payload)


def backup_summary(payload: dict) -> dict:
    """Counts for the export reply / the app's backup card."""
    return {
        "memories": len(payload.get("memories") or []),
        "personality_samples": len(payload.get("personality_samples") or []),
        "reminders": len(payload.get("reminders") or []),
        "documents": len(payload.get("documents") or []),
        "videos": len(payload.get("videos") or []),
    }


def validate_backup(payload: object) -> str | None:
    """Return an error string for an invalid backup, else None."""
    if not isinstance(payload, dict):
        return "backup must be a JSON object"
    if payload.get("format") != BACKUP_FORMAT:
        return f"not a Digital You backup (format must be {BACKUP_FORMAT!r})"
    if str(payload.get("version")) not in SUPPORTED_BACKUP_VERSIONS:
        return f"unsupported backup version {payload.get('version')!r}"
    for key in ("memories", "personality_samples", "reminders", "documents", "videos"):
        if key in payload and not isinstance(payload[key], list):
            return f"backup field {key!r} must be a list"
    return None


def import_backup(payload: dict, confirm: bool) -> dict:
    """Restore a validated backup (merge, never blind overwrite).

    Raises ValueError when ``confirm`` is False or the payload is
    invalid. Returns per-section counts, including skipped items.
    """
    if not confirm:
        raise ValueError("import requires confirm=true — nothing was changed")
    error = validate_backup(payload)
    if error:
        raise ValueError(error)
    counts = {
        "memories_added": 0,
        "memories_merged": 0,
        "personality_samples_added": 0,
        "reminders_added": 0,
        "reminders_skipped": 0,
        "documents_added": 0,
        "videos_noted": 0,
    }
    for mem in payload.get("memories") or []:
        if not isinstance(mem, dict) or not str(mem.get("content") or "").strip():
            continue
        result = add_memory(
            mem.get("category") or "personal",
            str(mem["content"]),
            mem.get("source"),
        )
        if result.get("duplicate"):
            counts["memories_merged"] += 1
        else:
            counts["memories_added"] += 1
    for sample in payload.get("personality_samples") or []:
        if isinstance(sample, str) and len(sample.strip()) >= 3:
            add_sample(sample)
            counts["personality_samples_added"] += 1
    settings_payload = payload.get("responder_settings")
    if isinstance(settings_payload, dict):
        try:
            update_responder_settings(
                settings_payload.get("mode"),
                settings_payload.get("allowed_categories"),
                settings_payload.get("routine_templates"),
            )
        except ValueError:
            pass  # a bad mode in an old backup must not fail the restore
    for rem in payload.get("reminders") or []:
        if not isinstance(rem, dict) or not str(rem.get("text") or "").strip():
            counts["reminders_skipped"] += 1
            continue
        try:
            schedule_reminder(
                str(rem["text"]), str(rem.get("remind_at") or ""), rem.get("priority")
            )
            counts["reminders_added"] += 1
        except ValueError:
            counts["reminders_skipped"] += 1
    for doc in payload.get("documents") or []:
        if not isinstance(doc, dict) or not str(doc.get("content") or ""):
            continue
        add_document(
            str(doc.get("title") or "Restored document"),
            str(doc.get("filename") or "restored.txt"),
            str(doc["content"]),
        )
        counts["documents_added"] += 1
    counts["videos_noted"] = len(payload.get("videos") or [])
    security.invalidate_caches()
    security.log_security_event(
        "backup_import",
        f"memories +{counts['memories_added']} merged {counts['memories_merged']}, "
        f"samples +{counts['personality_samples_added']}, "
        f"documents +{counts['documents_added']}",
    )
    return counts


def erase_all_data(confirm: bool) -> dict:
    """Delete every row of local user data. Requires confirm=True.

    Returns per-table counts. The erase is then audit-logged as the
    only remaining security_audit row (a record that an erase happened).
    Uploaded video/document files are deleted too.
    """
    if not confirm:
        raise ValueError("erase requires confirm=true — nothing was deleted")
    init_db()
    counts: dict[str, int] = {}
    with get_connection() as conn:
        for table in _ERASE_TABLES:
            cur = conn.execute(f"DELETE FROM {table}")
            counts[table] = cur.rowcount
        conn.commit()
    # Uploaded files (videos + documents) live under storage/.
    for sub in ("videos", "documents", "uploads"):
        target = Path(settings.storage_dir) / sub
        if target.exists():
            for f in target.iterdir():
                if f.is_file():
                    try:
                        f.unlink()
                    except OSError:
                        pass
    # Tokens are credentials, not user data — they are NOT deleted by
    # erase (the user removes them explicitly). The key file stays too.
    security.invalidate_caches()
    security.log_security_event("data_erased", f"tables cleared: {len(_ERASE_TABLES)}")
    return {"deleted": counts, "note": "All local user data was deleted. Tokens and the encryption key were kept — delete them explicitly in Settings if you want a full reset."}


def data_counts() -> dict:
    """How much user data exists right now (for the security status)."""
    init_db()
    counts = {}
    with get_connection() as conn:
        for table in ("memories", "personality_samples", "videos", "documents", "scheduled_reminders"):
            try:
                row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
                counts[table] = int(row["n"])
            except Exception:  # noqa: BLE001 - a missing table counts as 0
                counts[table] = 0
    return counts
