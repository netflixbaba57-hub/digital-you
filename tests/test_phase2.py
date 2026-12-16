"""Backend tests — Phase 2 (local AI brain).

Intent classifier: 56 varied phrasings (English + Roman Urdu mix), same
intent worded many ways. Ollama is NEVER called for real in tests — a fake
client stands in for it. Run from repo root: python -m pytest tests -v
"""

import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/digital_you.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import services.brain as brain  # noqa: E402
from main import app  # noqa: E402
from services.intent import classify  # noqa: E402

client = TestClient(app)

# --- Intent classifier: 56 phrasings, varied wording for the same intent ---
INTENT_CASES = [
    # greeting (8)
    ("hello", "greeting"), ("hi there", "greeting"), ("salam", "greeting"),
    ("assalam o alaikum", "greeting"), ("good morning", "greeting"),
    ("hey, how are you?", "greeting"), ("kya haal hai bhai", "greeting"),
    ("aoa, kaise ho", "greeting"),
    # ask_time (7)
    ("what time is it?", "ask_time"), ("time kya hai?", "ask_time"),
    ("kitne baje hain?", "ask_time"), ("current time batao", "ask_time"),
    ("what's the time right now", "ask_time"), ("waqt kya hua hai", "ask_time"),
    ("baje kya hain?", "ask_time"),
    # ask_memory (9)
    ("do you remember what I told you?", "ask_memory"),
    ("what did I teach you about business?", "ask_memory"),
    ("tumhe yaad hai maine kya bataya tha?", "ask_memory"),
    ("what do you know about me?", "ask_memory"),
    ("recall what I saved yesterday", "ask_memory"),
    ("maine tumhe kya sikhaya tha?", "ask_memory"),
    ("what did I tell you last week?", "ask_memory"),
    ("do you remember my favourite colour?", "ask_memory"),
    ("yaad hai maine kya kaha tha?", "ask_memory"),
    # find_video (8)
    ("find the video I taught you about business automation", "find_video"),
    ("wo business wali video dhoondo", "find_video"),
    ("show me the video about digital marketing", "find_video"),
    ("video dikhao jo maine kal sikhayi thi", "find_video"),
    ("find that video about marketing strategies", "find_video"),
    ("us video mein kya tha jo maine dikhayi thi?", "find_video"),
    ("play the video I showed you last week", "find_video"),
    ("video about business automation last week", "find_video"),
    # set_reminder (7)
    ("remind me to call Yasir tomorrow", "set_reminder"),
    ("mujhe yaad dilao kal subah meeting hai", "set_reminder"),
    ("set a reminder for 5pm", "set_reminder"),
    ("remind me to drink water", "set_reminder"),
    ("yaad dilana ke kal office jana hai", "set_reminder"),
    ("set reminder: buy milk", "set_reminder"),
    ("mujhe 9 baje yaad dila do", "set_reminder"),
    # ask_status (7)
    ("are you working?", "ask_status"),
    ("what is your status?", "ask_status"),
    ("is the backend working?", "ask_status"),
    ("system theek chal raha hai?", "ask_status"),
    ("are you online?", "ask_status"),
    ("how is the system doing?", "ask_status"),
    ("backend up hai ya nahi?", "ask_status"),
    # general_chat (6)
    ("tell me a joke", "general_chat"),
    ("what is the capital of France?", "general_chat"),
    ("mujhe ek kahani sunao", "general_chat"),
    ("how does a transformer work?", "general_chat"),
    ("explain photosynthesis", "general_chat"),
    ("can you help me write an email?", "general_chat"),
    # unknown (4)
    ("asdfghjkl", "unknown"), ("zxqv", "unknown"),
    ("123456", "unknown"), ("!!! ???", "unknown"),
]


@pytest.mark.parametrize("message,expected", INTENT_CASES)
def test_intent_classifier(message, expected):
    result = classify(message)
    assert result.intent == expected, f"{message!r} -> {result.intent}, expected {expected}"
    assert 0.0 < result.confidence <= 1.0


def test_intent_tools():
    assert classify("do you remember what I told you?").tool == "memory_search"
    assert classify("find the video about business").tool == "video_search"
    assert classify("remind me to call tomorrow").tool == "reminder"
    assert classify("hello").tool is None


def test_intent_empty():
    assert classify("").intent == "unknown"
    assert classify("   ").intent == "unknown"


# --- Fake Ollama (never a real model call in tests) ---
class FakeOllama:
    model = "llama3.1:8b"
    seen_messages: list = []

    def is_reachable(self, timeout=2.0):
        return True

    def list_models(self):
        return ["llama3.1:8b", "qwen2.5:7b"]

    def chat(self, messages):
        FakeOllama.seen_messages = messages
        return "MOCKED MODEL REPLY: hello from the local model"


@pytest.fixture
def fake_ollama(monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(brain, "default_client", fake)
    return fake


def test_chat_with_mocked_ollama(fake_ollama):
    r = client.post("/api/chat", json={"message": "hello, how are you?"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ollama"
    assert body["reply"] == "MOCKED MODEL REPLY: hello from the local model"
    assert body["model"] == "llama3.1:8b"
    assert body["intent"] == "greeting"
    assert body["tool"] is None
    assert body["confidence"] > 0.5
    # System prompt + user message reached the model.
    roles = [m["role"] for m in FakeOllama.seen_messages]
    assert roles[0] == "system" and roles[-1] == "user"


def test_chat_history_truncated_to_max(fake_ollama, monkeypatch):
    monkeypatch.setattr("services.brain.settings.brain_max_history", 2)
    history = [
        {"role": "user", "content": f"old message {i}"} for i in range(5)
    ]
    r = client.post("/api/chat", json={"message": "new question", "history": history})
    assert r.status_code == 200
    assert r.json()["source"] == "ollama"
    user_turns = [m for m in FakeOllama.seen_messages if m["role"] == "user"]
    # Only the last 2 history turns + the new question reach the model.
    assert len(user_turns) == 3
    assert "old message 4" in user_turns[1]["content"]


def test_chat_fallback_when_ollama_down():
    # No Ollama in the test env: labelled fallback, never a crash, never fake AI.
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "fallback"
    assert body["intent"] == "greeting"
    assert "fallback" in body["reply"].lower()
    assert "Ollama" in body["reply"]


def test_chat_fallback_time_intent():
    r = client.post("/api/chat", json={"message": "time kya hai?"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "fallback"
    assert body["intent"] == "ask_time"
    assert "time hai" in body["reply"]


def test_chat_fallback_memory_search():
    client.post("/api/memory", json={"category": "personal", "content": "loly likes blue colour shirts"})
    r = client.post("/api/chat", json={"message": "do you remember my favourite colour?"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "fallback"
    assert body["intent"] == "ask_memory"
    assert body["tool"] == "memory_search"
    assert "blue colour" in body["reply"]


def test_chat_fallback_video_and_reminder_honest():
    # Phase 6: video learning now exists — with no matching learned video
    # the reply honestly says nothing was found and to upload one first.
    r = client.post("/api/chat", json={"message": "find the video about business"})
    assert r.json()["intent"] == "find_video"
    assert "nahi mila" in r.json()["reply"]
    assert "upload" in r.json()["reply"].lower()
    r = client.post("/api/chat", json={"message": "remind me to call tomorrow"})
    assert r.json()["intent"] == "set_reminder"
    assert "Reminder saved" in r.json()["reply"]  # reminders really save now (suggestion 4)


def test_chat_rejects_empty():
    assert client.post("/api/chat", json={"message": ""}).status_code == 422


def test_models_endpoint_when_unreachable():
    r = client.get("/api/models")
    assert r.status_code == 200
    body = r.json()
    assert body["reachable"] is False
    assert body["models"] == []
    assert body["model"] == "llama3.1:8b"


def test_status_phase2():
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert body["phase"] == "11"
    assert body["ollama_model"] == "llama3.1:8b"
    assert body["ollama_reachable"] is False
    assert body["brain_max_history"] == 10
