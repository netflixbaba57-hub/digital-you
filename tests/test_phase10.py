"""Backend tests — Phase 10 (security & optimisation).

Encryption at rest (Fernet), encrypted token storage, security headers,
request-size cap, per-IP rate limiting on the sensitive endpoints, TTL
caching, local backup export / import, and confirmed erase-all-data.
All local, no paid API, no external call.

Run from repo root: python -m pytest tests -v

The test DB is shared across test files in one pytest run (the first
imported file's DATABASE_URL wins), so every test here uses distinctive
content and never assumes an empty database — except the erase test,
which runs LAST in this file and wipes everything (later files re-seed
their own data; the personality reset in the encryption test keeps the
Phase 4 "profile starts empty" test green).
"""

import json
import os
import stat
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/digital_you.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cryptography.fernet import Fernet  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402
from services import security  # noqa: E402
from services.personality import list_samples  # noqa: E402

client = TestClient(app)

MARK = "zqx10"
MEMORY_CONTENT = f"Phase 10 test memory {MARK}: loly's favourite colour is teal"
SAMPLE_TEXT = f"Salam bhai, phase 10 test {MARK}, kaam theek hai?"


def _seed_memory() -> int:
    r = client.post(
        "/api/memory",
        json={"category": "personal", "content": MEMORY_CONTENT, "source": "phase10-test"},
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _secret_keys(obj, found=None):
    """All dict keys in ``obj`` that look like a secret/token/password."""
    found = found if found is not None else []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if security.SECRET_KEY_PATTERN.search(str(k)):
                found.append(k)
            _secret_keys(v, found)
    elif isinstance(obj, list):
        for v in obj:
            _secret_keys(v, found)
    return found


# --- Encryption at rest -------------------------------------------------------


def test_encrypt_decrypt_round_trip():
    token = security.encrypt_text("salam bhai, this is secret")
    assert token.startswith("enc1:")
    assert "salam bhai" not in token
    assert security.decrypt_text(token) == "salam bhai, this is secret"
    # Fernet uses a random IV: the same text encrypts differently twice.
    assert security.encrypt_text("same text") != security.encrypt_text("same text")


def test_decrypt_legacy_plaintext_passes_through():
    assert security.decrypt_text("plain old row") == "plain old row"
    assert security.decrypt_text("") == ""
    assert security.decrypt_text(None) == ""


def test_decrypt_with_wrong_key_fails(monkeypatch):
    token = security.encrypt_text("do not lose the key")
    other_key = Fernet.generate_key().decode()
    monkeypatch.setenv("DIGITAL_YOU_KEY", other_key)
    try:
        security.decrypt_text(token)
    except ValueError as exc:
        assert "key" in str(exc).lower()
    else:  # pragma: no cover - the decrypt must fail
        raise AssertionError("decrypt with the wrong key should raise ValueError")
    # Back to the real key, the value decrypts again.
    monkeypatch.delenv("DIGITAL_YOU_KEY", raising=False)
    assert security.decrypt_text(token) == "do not lose the key"


def test_bad_env_key_is_rejected(monkeypatch):
    monkeypatch.setenv("DIGITAL_YOU_KEY", "not-a-fernet-key")
    try:
        security.encrypt_text("x")
    except ValueError as exc:
        assert "DIGITAL_YOU_KEY" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("a malformed DIGITAL_YOU_KEY should raise ValueError")
    monkeypatch.delenv("DIGITAL_YOU_KEY", raising=False)


def test_key_file_is_owner_only():
    key_file = security.key_path()
    assert key_file.exists(), "first encrypt should have generated the key file"
    mode = stat.S_IMODE(key_file.stat().st_mode)
    assert mode == 0o600, f"key file must be 0600, got {oct(mode)}"
    assert security.encryption_status()["enabled"] is True
    assert security.encryption_status()["key_source"] in ("env", "file")


def test_personality_samples_encrypted_at_rest():
    # Add a sample through the API, then read the raw DB row: the stored
    # value must be ciphertext, never the plaintext.
    r = client.post("/api/personality/samples", json={"text": SAMPLE_TEXT})
    assert r.status_code == 201, r.text
    try:
        rows = list_samples(limit=100)
        mine = [s for s in rows if SAMPLE_TEXT[:20] in s["content"]]
        assert mine, "the sample must be readable back through the service"
        # Raw DB value (bypassing the service decrypt) is ciphertext.
        from database.db import get_connection

        with get_connection() as conn:
            raw = conn.execute(
                "SELECT content FROM personality_samples ORDER BY id DESC LIMIT 1"
            ).fetchone()["content"]
        assert raw.startswith("enc1:"), raw[:20]
        assert SAMPLE_TEXT not in raw
        # …and the profile still learns from it normally.
        profile = client.get("/api/personality/profile").json()
        assert profile["learned"] is True
        assert profile["sample_count"] >= 1
    finally:
        # Clean up so the Phase 4 "profile starts empty" test stays green.
        client.post("/api/personality/reset", json={"confirm": True})


# --- Token storage ------------------------------------------------------------


def test_token_store_load_delete():
    name = f"phase10_{MARK}"
    value = "sk-test-very-secret-value-123"
    stored = security.store_token(name, value)
    assert stored == {"name": name, "stored": True}
    path = Path(security._token_dir()) / f"{name}.enc"
    assert path.exists()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert value not in path.read_text(encoding="ascii")  # ciphertext only
    assert security.load_token(name) == value
    assert name in security.list_token_names()
    assert security.delete_token(name) is True
    assert security.load_token(name) is None
    assert security.delete_token(name) is False


def test_token_api_never_returns_values():
    name = f"api_{MARK}"
    r = client.post("/api/security/tokens", json={"name": name, "value": "tok-secret-456"})
    assert r.status_code == 201, r.text
    assert r.json() == {"name": name, "stored": True}
    names = client.get("/api/security/tokens").json()["tokens"]
    assert name in names
    body = client.get("/api/security/tokens").text
    assert "tok-secret-456" not in body
    r = client.delete(f"/api/security/tokens/{name}")
    assert r.status_code == 200
    assert client.delete(f"/api/security/tokens/{name}").status_code == 404
    assert client.post("/api/security/tokens", json={"name": "bad name!", "value": "x"}).status_code == 422
    assert client.post("/api/security/tokens", json={"name": "ok_name", "value": ""}).status_code == 422


# --- Security status / headers / cache ----------------------------------------


def test_security_status():
    _seed_memory()
    body = client.get("/api/security/status").json()
    assert body["phase"] == "10"
    assert body["version"] == "1.0.0"
    assert body["encryption_enabled"] is True
    assert body["encryption_key_source"] in ("env", "file")
    assert body["backup_available"] is True
    assert body["data_counts"]["memories"] >= 1
    assert body["rate_limit_max_requests"] >= 1
    assert body["rate_limit_window_seconds"] >= 1
    assert isinstance(body["tokens_stored"], int)
    assert isinstance(body["security_audit_events"], int)


def test_security_headers_present():
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    r = client.get("/api/status")
    assert r.headers["cache-control"] == "no-store"


def test_status_is_cached_but_memory_search_invalidates():
    first = client.get("/api/status").json()
    second = client.get("/api/status").json()
    assert first == second  # same cached payload within the TTL
    # Fresh content for this test only — earlier tests in this file
    # already seeded the MARK memory, so "before" would find it.
    cache_mark = f"{MARK}-cache"
    query = f"violet {cache_mark}"
    before = client.get("/api/memory", params={"q": query}).json()["memories"]
    assert not any(cache_mark in m["content"] for m in before)
    r = client.post(
        "/api/memory",
        json={"category": "personal", "content": f"Phase 10 cache test {cache_mark}: loly likes violet", "source": "phase10-test"},
    )
    assert r.status_code in (200, 201), r.text
    after = client.get("/api/memory", params={"q": query}).json()["memories"]
    assert any(cache_mark in m["content"] for m in after), "search must see the just-added memory"


# --- Backup export / import ---------------------------------------------------


def test_backup_export_has_data_but_no_secrets():
    _seed_memory()
    r = client.post("/api/backup/export")
    assert r.status_code == 200, r.text
    assert "attachment" in r.headers.get("content-disposition", "")
    assert r.headers["content-disposition"].endswith('.json"')
    payload = json.loads(r.text)
    assert payload["format"] == "digital-you-backup"
    assert payload["version"] == "1.0.0"
    assert any(MARK in m["content"] for m in payload["memories"])
    assert _secret_keys(payload) == [], _secret_keys(payload)
    assert "tok-secret" not in r.text
    audit = client.get("/api/security/audit").json()["audit"]
    assert any(e["action"] == "backup_export" for e in audit)


def test_backup_import_requires_confirm_and_merges():
    _seed_memory()
    payload = json.loads(client.post("/api/backup/export").text)
    # Delete the seeded memory so the import has something to restore.
    mine = [m for m in client.get("/api/memory").json()["memories"] if MARK in m["content"]]
    assert mine
    for m in mine:
        assert client.delete(f"/api/memory/{m['id']}").status_code == 200
    assert not any(MARK in m["content"] for m in client.get("/api/memory").json()["memories"])
    # Without confirm: 400, nothing changes.
    r = client.post("/api/backup/import", json={"backup": payload, "confirm": False})
    assert r.status_code == 400
    assert not any(MARK in m["content"] for m in client.get("/api/memory").json()["memories"])
    # With confirm: the memory comes back.
    r = client.post("/api/backup/import", json={"backup": payload, "confirm": True})
    assert r.status_code == 200, r.text
    assert r.json()["imported"]["memories_added"] >= 1
    assert any(MARK in m["content"] for m in client.get("/api/memory").json()["memories"])
    # Importing the same backup again merges instead of doubling.
    before = len([m for m in client.get("/api/memory").json()["memories"] if MARK in m["content"]])
    r = client.post("/api/backup/import", json={"backup": payload, "confirm": True})
    assert r.status_code == 200
    assert r.json()["imported"]["memories_merged"] >= 1
    after = len([m for m in client.get("/api/memory").json()["memories"] if MARK in m["content"]])
    assert after == before
    # Bad backups are refused.
    assert client.post("/api/backup/import", json={"backup": {"format": "nope"}, "confirm": True}).status_code == 400
    assert client.post("/api/backup/import", json={"backup": {"format": "digital-you-backup", "version": "9.9"}, "confirm": True}).status_code == 400


# --- Rate limiting --------------------------------------------------------------


def test_rate_limit_triggers_then_resets():
    security.rate_limiter.configure(5, 60)
    security.rate_limiter.reset()
    try:
        statuses = [client.get("/api/security/status").status_code for _ in range(6)]
        assert statuses[:5] == [200] * 5, statuses
        assert statuses[5] == 429, statuses
        body = client.get("/api/security/status").json()
        assert "rate limit" in body["detail"].lower()
    finally:
        security.rate_limiter.configure(300, 60)
        security.rate_limiter.reset()


# --- Erase (LAST — it wipes all local user data) --------------------------------


def test_erase_requires_confirm_and_wipes_everything():
    _seed_memory()
    client.post("/api/personality/samples", json={"text": SAMPLE_TEXT})
    assert any(MARK in m["content"] for m in client.get("/api/memory").json()["memories"])
    # Without confirm: 400, nothing deleted.
    r = client.request("DELETE", "/api/data/erase", json={"confirm": False})
    assert r.status_code == 400
    assert any(MARK in m["content"] for m in client.get("/api/memory").json()["memories"])
    # With confirm: counts reported, data gone.
    r = client.request("DELETE", "/api/data/erase", json={"confirm": True})
    assert r.status_code == 200, r.text
    deleted = r.json()["deleted"]
    assert deleted["memories"] >= 1
    assert deleted["personality_samples"] >= 1
    assert not any(MARK in m["content"] for m in client.get("/api/memory").json()["memories"])
    assert client.get("/api/personality/profile").json()["sample_count"] == 0
    assert client.get("/api/security/status").json()["backup_available"] is False
    audit = client.get("/api/security/audit").json()["audit"]
    assert audit and audit[0]["action"] == "data_erased"
