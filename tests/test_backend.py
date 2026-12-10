"""Backend tests — Phase 1 endpoints, updated for the Phase 2 chat contract.
Run from repo root: python -m pytest tests -v"""

import os
import sys
import tempfile
from pathlib import Path

# Isolated temp DB per test run, so tests never touch real storage.
_tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}/test.db"
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_status():
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert body["app"] == "digital-you"
    assert body["phase"] == "10"
    assert "ollama_reachable" in body


def test_chat_fallback_when_ollama_down():
    # No Ollama server in the test env, so the labelled fallback must answer.
    r = client.post("/api/chat", json={"message": "hello digital you"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "fallback"
    assert body["intent"] == "greeting"
    assert "fallback" in body["reply"].lower()


def test_chat_rejects_empty():
    r = client.post("/api/chat", json={"message": ""})
    assert r.status_code == 422


def test_memory_add_list_delete():
    r = client.post(
        "/api/memory",
        json={"category": "personal", "content": "loly likes Roman Urdu", "source": "test"},
    )
    assert r.status_code == 201
    mem_id = r.json()["id"]

    r = client.get("/api/memory")
    assert r.status_code == 200
    items = r.json()["memories"]
    assert any(m["id"] == mem_id and m["content"] == "loly likes Roman Urdu" for m in items)

    r = client.get("/api/memory?category=personal")
    assert any(m["id"] == mem_id for m in r.json()["memories"])

    r = client.delete(f"/api/memory/{mem_id}")
    assert r.status_code == 200
    assert r.json()["deleted"] == mem_id

    r = client.delete(f"/api/memory/{mem_id}")
    assert r.status_code == 404


def test_memory_rejects_empty():
    r = client.post("/api/memory", json={"category": "personal", "content": ""})
    assert r.status_code == 422
