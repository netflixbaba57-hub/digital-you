"""Security — Phase 10: encryption at rest, token storage, rate limiting,
TTL caching, and a security audit log.

Local only, free / open-source only (``cryptography`` / Fernet). No paid
API, no cloud, no external call. Nothing here ever logs a secret or a
token value — only names and counts.

Encryption at rest
-------------------
Sensitive fields are stored encrypted with Fernet (AES-128-CBC +
HMAC-SHA256, random IV per value, so the same text encrypts differently
every time). The key comes from:

1. ``DIGITAL_YOU_KEY`` in ``backend/.env`` (a Fernet key, generated with
   ``python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"``),
2. otherwise a key file generated on first use and stored at
   ``storage/.digital-you.key`` with mode 0600 (owner read/write only).

The key file is git-ignored and must never be committed, emailed, or
backed up to the cloud — whoever has it can decrypt the stored fields.
If the key is lost, encrypted fields cannot be recovered (that is the
point); the app keeps working, but old encrypted values are unreadable
and are treated as missing, never as a crash.

Values are stored with an ``enc1:`` prefix so old plaintext rows (from
Phases 1–9) keep working: ``decrypt_text`` returns a non-prefixed value
unchanged. Personality samples (Phase 4) are the first encrypted field:
``add_sample`` encrypts, ``get_profile`` / ``list_samples`` decrypt.
Memory *content* is deliberately NOT encrypted at rest — semantic search
(Phase 5) needs the plaintext to embed it. That trade-off is documented
in docs/PHASE-10.md; the SQLite file itself lives on the user's own PC
and is never synced anywhere.

Token storage
-------------
Integration tokens are never stored in the database and never returned
by any API. ``store_token`` / ``load_token`` keep them as Fernet-encrypted
files under ``storage/tokens/<name>.enc`` (0600). Only the *name* is ever
listed. ``.env`` remains the normal home for tokens (see docs/PHASE-7.md);
this helper is for anything the app itself must persist.

Rate limiting
-------------
``rate_limiter`` is a simple in-memory per-IP sliding window, applied by
middleware (see ``main.py``) to the sensitive endpoints only
(``/api/security/*``, ``/api/chat``, ``/api/backup/*``, ``/api/data/*``)
so a runaway client cannot hammer the brain or the backup endpoints.
Defaults come from config (300 requests / 60 s); tests reconfigure it
to a low threshold and reset it afterwards.

Caching
-------
``status_cache`` and ``memory_search_cache`` are tiny in-memory TTL
caches (default 5 s, configurable). They exist because the phone polls
``/api/status`` and memory search often; the values are the user's own
local data, so a few seconds of staleness is harmless. Writes invalidate
the memory-search cache; backup import / erase invalidate both.
"""

from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from core.config import settings
from database.db import get_connection, init_db

KEY_FILENAME = ".digital-you.key"
TOKEN_DIRNAME = "tokens"
ENCRYPTED_PREFIX = "enc1:"

# Anything whose key looks like this is a secret and is stripped from
# backup exports (see services/backup.py) and never logged.
SECRET_KEY_PATTERN = re.compile(r"(token|secret|password|passwd|api[_-]?key|private[_-]?key)", re.I)

_TOKEN_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


# --- Encryption key ---------------------------------------------------------


def key_path() -> Path:
    """Where the generated key file lives (never in the repo)."""
    return Path(settings.storage_dir) / KEY_FILENAME


def _key_from_env() -> bytes | None:
    raw = (settings.digital_you_key or os.environ.get("DIGITAL_YOU_KEY") or "").strip()
    if not raw:
        return None
    try:
        # Validates the key (Fernet raises on a malformed one).
        Fernet(raw.encode())
    except Exception as exc:  # noqa: BLE001 - any bad key is a config error
        raise ValueError(
            "DIGITAL_YOU_KEY is not a valid Fernet key — generate one with: "
            "python -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\""
        ) from exc
    return raw.encode()


def get_or_create_key() -> bytes:
    """The Fernet key: env first, else the 0600 key file (generated)."""
    env_key = _key_from_env()
    if env_key is not None:
        return env_key
    path = key_path()
    if path.exists():
        key = path.read_bytes().strip()
        Fernet(key)  # raises if the file is corrupt
        return key
    path.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    # Write with owner-only permissions from the start.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, key)
    finally:
        os.close(fd)
    os.chmod(path, 0o600)
    return key


def key_source() -> str:
    """Where the active key comes from: "env" or "file"."""
    return "env" if _key_from_env() is not None else "file"


def encryption_status() -> dict:
    """Encryption state without creating a key (a status call must
    never create files as a side effect)."""
    env = _key_from_env() is not None
    return {
        "enabled": True,
        "key_source": "env" if env else "file",
        "key_file_exists": key_path().exists(),
    }


def _fernet() -> Fernet:
    return Fernet(get_or_create_key())


def is_encrypted(value: str | None) -> bool:
    return bool(value) and str(value).startswith(ENCRYPTED_PREFIX)


def encrypt_text(plaintext: str) -> str:
    """Encrypt ``plaintext``; returns ``enc1:<fernet token>``."""
    token = _fernet().encrypt((plaintext or "").encode("utf-8"))
    return ENCRYPTED_PREFIX + token.decode("ascii")


def decrypt_text(value: str | None) -> str:
    """Decrypt an ``enc1:`` value. Plaintext (pre-Phase-10 rows) passes
    through unchanged. Raises ValueError on a bad key / corrupt value —
    callers turn that into an honest error, never a silent empty string."""
    if value is None:
        return ""
    text = str(value)
    if not text.startswith(ENCRYPTED_PREFIX):
        return text  # legacy plaintext row
    try:
        return _fernet().decrypt(text[len(ENCRYPTED_PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "cannot decrypt stored value — the encryption key is wrong or "
            "the value is corrupt (did DIGITAL_YOU_KEY change?)"
        ) from exc


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data or b"")


def decrypt_bytes(token: bytes) -> bytes:
    try:
        return _fernet().decrypt(token)
    except InvalidToken as exc:
        raise ValueError("cannot decrypt stored bytes — wrong key or corrupt value") from exc


# --- Token storage (encrypted files, 0600, names only ever listed) ---------


def _token_dir() -> Path:
    # Per-user token store: one login can never list/delete/overwrite
    # another user's stored tokens. uid 0 = legacy local mode.
    from services.auth_users import current_user_id
    d = Path(settings.storage_dir) / TOKEN_DIRNAME / str(current_user_id.get())
    d.mkdir(parents=True, exist_ok=True)
    return d


def _validate_token_name(name: str) -> str:
    clean = (name or "").strip()
    if not _TOKEN_NAME_PATTERN.match(clean):
        raise ValueError(
            "invalid token name — use letters, digits, '-' or '_' (max 64 chars)"
        )
    return clean


def store_token(name: str, value: str) -> dict:
    """Store a token encrypted on disk. The value is never logged and
    never returned by any listing — only the name is."""
    clean = _validate_token_name(name)
    if not value or not str(value).strip():
        raise ValueError("token value must not be empty")
    if len(str(value)) > 8192:
        raise ValueError("token value too long (max 8192 characters)")
    path = _token_dir() / f"{clean}.enc"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, encrypt_text(str(value)).encode("ascii"))
    finally:
        os.close(fd)
    os.chmod(path, 0o600)
    return {"name": clean, "stored": True}


def load_token(name: str) -> str | None:
    """Load a token's value (server-side use only — never sent to the app)."""
    clean = _validate_token_name(name)
    path = _token_dir() / f"{clean}.enc"
    if not path.exists():
        return None
    return decrypt_text(path.read_text(encoding="ascii").strip())


def delete_token(name: str) -> bool:
    clean = _validate_token_name(name)
    path = _token_dir() / f"{clean}.enc"
    if not path.exists():
        return False
    path.unlink()
    return True


def list_token_names() -> list[str]:
    """Token *names* only — values are never listed."""
    d = _token_dir()
    return sorted(p.name[: -len(".enc")] for p in d.glob("*.enc"))


# --- Rate limiting (in-memory, per-IP sliding window) -----------------------


class RateLimiter:
    """Allow at most ``max_requests`` per ``window_seconds`` per key."""

    def __init__(self, max_requests: int = 300, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def configure(self, max_requests: int, window_seconds: int) -> None:
        with self._lock:
            self.max_requests = max_requests
            self.window_seconds = window_seconds

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < self.window_seconds]
            if len(hits) >= self.max_requests:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = RateLimiter(
    max_requests=settings.rate_limit_max_requests,
    window_seconds=settings.rate_limit_window_seconds,
)


# --- TTL cache (in-memory, for frequent local reads) ------------------------


class TTLCache:
    """Tiny TTL cache: ``get`` returns None on a miss or an expired entry."""

    def __init__(self, ttl_seconds: int = 5) -> None:
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, object]] = {}

    def get(self, key: str):
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires, value = item
            if time.monotonic() > expires:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: object) -> None:
        with self._lock:
            self._store[key] = (time.monotonic() + self.ttl_seconds, value)

    def invalidate(self, prefix: str = "") -> None:
        with self._lock:
            for key in [k for k in self._store if k.startswith(prefix)]:
                del self._store[key]

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


status_cache = TTLCache(ttl_seconds=settings.security_cache_ttl_seconds)
memory_search_cache = TTLCache(ttl_seconds=settings.security_cache_ttl_seconds)


def invalidate_caches() -> None:
    """Call after any write that changes what /api/status or memory
    search would return (backup import, erase, …)."""
    status_cache.clear()
    memory_search_cache.clear()


# --- Security audit log (actions only — never values, never bodies) ---------


def log_security_event(action: str, detail: str = "") -> dict:
    """Record a sensitive action (backup export/import, erase, token
    store/delete). ``detail`` must never contain a secret or a token."""
    init_db()
    clean_detail = SECRET_KEY_PATTERN.sub("[secret]", detail or "")
    from services.auth_users import current_user_id
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO security_audit (action, detail, user_id) VALUES (?, ?, ?)",
            (action, clean_detail, current_user_id.get()),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM security_audit WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def list_security_events(limit: int = 100) -> list[dict]:
    init_db()
    with get_connection() as conn:
        from services.auth_users import current_user_id
        rows = conn.execute(
            "SELECT * FROM security_audit WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (current_user_id.get(), max(1, min(limit, 500))),
        ).fetchall()
    return [dict(r) for r in rows]


def count_security_events() -> int:
    init_db()
    with get_connection() as conn:
        from services.auth_users import current_user_id
        row = conn.execute("SELECT COUNT(*) AS n FROM security_audit WHERE user_id = ?",
                           (current_user_id.get(),)).fetchone()
    return int(row["n"])
