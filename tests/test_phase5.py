"""Backend tests — Phase 5 (permanent AI memory).

SQLite + local hashing embeddings (no external model, no pgvector here —
that is the documented scale-up). Run from repo root:
python -m pytest tests -v

Note: the test DB is shared across test files in one pytest run (the
first imported file's DATABASE_URL wins), so every test here uses
distinctive content and asserts on its own ids, never on empty-DB
assumptions.
"""

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/test.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from core.config import settings  # noqa: E402
from main import app  # noqa: E402
from services.memory_service import cosine, embed, search_memories  # noqa: E402

client = TestClient(app)

# Distinctive content, unlikely to collide with other test files.
TEA = "Loly's favourite tea is masala chai"
COLOUR = "My favourite colour is ultramarine blue"
KYOTO = "The capital city I want to visit is Kyoto"
GUITAR = "I am learning to play the acoustic guitar every evening"


def _add(content, category="personal", source=None):
    body = {"category": category, "content": content}
    if source:
        body["source"] = source
    r = client.post("/api/memory", json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


# --- Embeddings (pure functions, no DB) --------------------------------------

def test_embed_identical_is_one():
    assert abs(cosine(embed("masala chai"), embed("masala chai")) - 1.0) < 1e-6


def test_embed_paraphrase_beats_unrelated():
    # Paraphrase shares content words; unrelated text shares none.
    para = cosine(embed("what is my favorite color"), embed(COLOUR))
    unrelated = cosine(embed("quantum physics lecture notes"), embed(COLOUR))
    assert para > 0.5
    assert unrelated < 0.1
    assert para > unrelated


def test_embed_synonym_normalisation():
    # colour/favourite == color/favorite after normalisation.
    assert cosine(embed("favourite colour"), embed("favorite color")) > 0.99


# --- Add in every category ---------------------------------------------------

def test_add_memory_each_category():
    for category in ("personal", "conversational", "preferences", "educational", "instructions", "decisions"):
        mem = _add(f"Phase5 category check {category} zqx-{category}", category=category, source="phase5-test")
        assert mem["category"] == category
        assert mem["source"] == "phase5-test"
        assert mem["duplicate"] is False
        assert "embedding" not in mem  # raw vector is never exposed


def test_categories_endpoint_lists_all_six():
    body = client.get("/api/memory/categories").json()
    cats = {c["category"]: c["count"] for c in body["categories"]}
    assert set(cats) == {"personal", "conversational", "preferences", "educational", "instructions", "decisions"}
    assert all(isinstance(n, int) and n >= 0 for n in cats.values())
    assert cats["personal"] >= 1


# --- Semantic search (paraphrase, not just exact keyword) --------------------

def test_semantic_search_finds_paraphrase():
    mem = _add(COLOUR, category="preferences")
    r = client.get("/api/memory", params={"q": "what is my favorite color"})
    assert r.status_code == 200
    items = r.json()["memories"]
    assert any(m["id"] == mem["id"] for m in items)
    hit = next(m for m in items if m["id"] == mem["id"])
    assert hit["score"] >= 0.5
    # The paraphrase outranks unrelated memories.
    assert items[0]["id"] == mem["id"]


def test_semantic_search_category_filter():
    _add(GUITAR, category="educational")
    r = client.get("/api/memory", params={"q": "playing guitar", "category": "educational"})
    assert any("guitar" in m["content"].lower() for m in r.json()["memories"])
    r2 = client.get("/api/memory", params={"q": "playing guitar", "category": "decisions"})
    assert all(m["category"] == "decisions" for m in r2.json()["memories"])


def test_semantic_search_unrelated_returns_nothing():
    r = client.get("/api/memory", params={"q": "zqx-nonsense-quantum-banana-xyz"})
    assert r.status_code == 200
    assert r.json()["memories"] == []


def test_search_backfills_phase1_memories():
    # A row written before embeddings existed (NULL embedding) is still
    # searchable — its embedding is computed + stored on first search.
    from database.db import get_connection, init_db

    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO memories (category, content, source, embedding) VALUES (?, ?, ?, NULL)",
            ("personal", "Old phase1 memory about beekeeping honey", "phase1"),
        )
        conn.commit()
        old_id = cur.lastrowid
    hits = search_memories("beekeeping honey")
    assert any(m["id"] == old_id for m in hits)
    with get_connection() as conn:
        row = conn.execute("SELECT embedding FROM memories WHERE id = ?", (old_id,)).fetchone()
    assert row["embedding"] is not None
    client.delete(f"/api/memory/{old_id}")


# --- Duplicate detection -----------------------------------------------------

def test_duplicate_add_merges_no_second_row():
    before = client.get("/api/memory", params={"category": "personal"}).json()["memories"]
    mem = _add(TEA, category="personal", source="first")
    after_first = client.get("/api/memory", params={"category": "personal"}).json()["memories"]
    assert len(after_first) == len(before) + 1
    dup = _add("Loly's favourite tea is masala chai!", category="personal", source="second")
    assert dup["duplicate"] is True
    assert dup["id"] == mem["id"]
    assert dup["source"] == "second"  # source updated on merge
    after_dup = client.get("/api/memory", params={"category": "personal"}).json()["memories"]
    assert len(after_dup) == len(after_first)
    client.delete(f"/api/memory/{mem['id']}")


def test_similar_but_different_is_not_a_duplicate():
    a = _add("My favourite fruit is mango", category="preferences")
    b = _add("My favourite fruit is pineapple", category="preferences")
    assert b["duplicate"] is False
    assert b["id"] != a["id"]
    client.delete(f"/api/memory/{a['id']}")
    client.delete(f"/api/memory/{b['id']}")


# --- Update / delete / validation --------------------------------------------

def test_update_changes_text_and_search():
    mem = _add("Phase5 update check: I like red apples", category="personal")
    r = client.put(f"/api/memory/{mem['id']}", json={"content": "Phase5 update check: I like green apples"})
    assert r.status_code == 200
    assert "green apples" in r.json()["content"]
    hits = client.get("/api/memory", params={"q": "green apples"}).json()["memories"]
    assert any(m["id"] == mem["id"] for m in hits)
    client.delete(f"/api/memory/{mem['id']}")


def test_update_category_and_source():
    mem = _add("Phase5 update category check zqx", category="personal")
    r = client.put(f"/api/memory/{mem['id']}", json={"category": "decisions", "source": "updated"})
    assert r.status_code == 200
    assert r.json()["category"] == "decisions"
    assert r.json()["source"] == "updated"
    client.delete(f"/api/memory/{mem['id']}")


def test_update_missing_id_404():
    assert client.put("/api/memory/999999999", json={"content": "x"}).status_code == 404


def test_update_nothing_422():
    mem = _add("Phase5 update nothing check zqx", category="personal")
    assert client.put(f"/api/memory/{mem['id']}", json={}).status_code == 422
    client.delete(f"/api/memory/{mem['id']}")


def test_delete_and_delete_missing_404():
    mem = _add("Phase5 delete check zqx", category="personal")
    assert client.delete(f"/api/memory/{mem['id']}").status_code == 200
    assert client.delete(f"/api/memory/{mem['id']}").status_code == 404


def test_invalid_category_422():
    r = client.post("/api/memory", json={"category": "bogus", "content": "x"})
    assert r.status_code == 422
    mem = _add("Phase5 invalid category update check zqx", category="personal")
    assert client.put(f"/api/memory/{mem['id']}", json={"category": "bogus"}).status_code == 422
    assert client.get("/api/memory", params={"category": "bogus"}).status_code == 422
    client.delete(f"/api/memory/{mem['id']}")


# --- Chat uses stored memory ---------------------------------------------------

def test_chat_uses_stored_memory():
    mem = _add(KYOTO, category="personal", source="phase5-chat-test")
    r = client.post("/api/chat", json={"message": "what city do I want to visit?"})
    assert r.status_code == 200
    body = r.json()
    assert body["memory_used"] is True
    assert mem["id"] in body["memory_ids"]
    assert "Kyoto" in body["reply"]
    client.delete(f"/api/memory/{mem['id']}")


def test_chat_no_memory_when_nothing_stored():
    # Query words share no content token with any stored memory.
    r = client.post("/api/chat", json={"message": "zqx blorptastic quokka wibble"})
    assert r.status_code == 200
    assert r.json()["memory_used"] is False
    assert r.json()["memory_ids"] == []


# --- Persistence across restarts ---------------------------------------------

def test_restart_persistence_direct_db_read():
    mem = _add("Phase5 persistence check: my passport number is zqx-12345", category="personal")
    # Simulate a restart: open a brand-new connection to the same DB file
    # and read the row back — no in-memory state is involved.
    db_path = settings.database_url.removeprefix("sqlite:///")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM memories WHERE id = ?", (mem["id"],)).fetchone()
    conn.close()
    assert row is not None
    assert "zqx-12345" in row["content"]
    assert row["embedding"] is not None
    # And the API (a new request / new connection) sees it too.
    assert any(m["id"] == mem["id"] for m in client.get("/api/memory").json()["memories"])
    client.delete(f"/api/memory/{mem['id']}")


# --- Version -------------------------------------------------------------------

def test_status_is_phase_8():
    body = client.get("/api/status").json()
    assert body["phase"] == "11"
    assert body["version"] == "1.1.0"
