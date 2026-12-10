"""Backend tests — Phase 4 (personality & voice style).

Style is learned from the user's own text samples, stored locally in
SQLite. No voice cloning is done here (F5-TTS is research/optional only —
see docs/PHASE-4.md). Run from repo root: python -m pytest tests -v
"""

import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/digital_you.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

import services.brain as brain  # noqa: E402
import services.personality as personality  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)

SAMPLES = [
    "Salam bhai, aaj ka kaam theek hai? mujhe batao kya karna hai",
    "Salam, shukriya yaar, kaam ho gaya hai, abhi main ghar ja raha hoon",
    "Acha theek hai, kal subah batao, main aap ko message kar doon ga",
]


def _profile_count() -> int:
    return client.get("/api/personality/profile").json()["sample_count"]


# --- Profile starts empty ---------------------------------------------------

def test_profile_starts_empty():
    # No earlier test file adds personality samples, so this must be empty.
    body = client.get("/api/personality/profile").json()
    assert body["learned"] is False
    assert body["sample_count"] == 0
    assert body["greeting_style"] == "none"
    assert body["roman_urdu_ratio"] == 0.0


# --- Pure analysis (no DB) --------------------------------------------------

def test_analyse_samples_detects_greeting_and_roman_urdu():
    profile = personality.analyse_samples(SAMPLES)
    assert profile["learned"] is True
    assert profile["sample_count"] == 3
    assert profile["greeting_style"] == "Salam"
    assert "Salam" in profile["greetings"]
    assert profile["roman_urdu_ratio"] >= 0.15
    assert profile["preferred_language"] == "Roman Urdu / English mix"
    assert profile["avg_words_per_sample"] > 5
    assert profile["avg_sentence_length_words"] > 0
    assert isinstance(profile["top_words"], list)


def test_analyse_samples_empty():
    profile = personality.analyse_samples([])
    assert profile["learned"] is False
    assert profile["sample_count"] == 0


def test_analyse_samples_english_only():
    profile = personality.analyse_samples([
        "Hello, please send me the report by tomorrow morning.",
        "Good morning, thank you for the update.",
    ])
    assert profile["learned"] is True
    assert profile["roman_urdu_ratio"] == 0.0
    assert profile["preferred_language"] == "English"
    assert profile["greeting_style"] in ("Hello", "Good morning")


def test_word_boundary_no_false_greeting():
    # "abhi" contains "hi" and "raha" — neither is a greeting.
    profile = personality.analyse_samples([
        "abhi main ghar ja raha hoon, kaam ho gaya hai",
    ])
    assert "Hi" not in profile["greetings"]
    assert profile["greeting_style"] == "none"


# --- Samples endpoint -------------------------------------------------------

def test_add_sample_endpoint():
    before = _profile_count()
    r = client.post("/api/personality/samples", json={"text": SAMPLES[0]})
    assert r.status_code == 201
    assert r.json()["sample_count"] == before + 1
    assert r.json()["profile"]["learned"] is True
    assert r.json()["profile"]["greeting_style"] == "Salam"


def test_add_sample_rejects_empty_and_too_short():
    assert client.post("/api/personality/samples", json={"text": ""}).status_code == 422
    assert client.post("/api/personality/samples", json={"text": "hi"}).status_code == 422
    assert client.post("/api/personality/samples", json={}).status_code == 422


def test_more_samples_update_stats():
    before = _profile_count()
    for sample in SAMPLES[1:]:
        assert client.post("/api/personality/samples", json={"text": sample}).status_code == 201
    body = client.get("/api/personality/profile").json()
    assert body["sample_count"] == before + 2
    assert body["roman_urdu_ratio"] >= 0.15
    assert body["preferred_language"] == "Roman Urdu / English mix"


def test_profile_endpoint_shape():
    body = client.get("/api/personality/profile").json()
    for key in (
        "learned", "sample_count", "total_words", "avg_words_per_sample",
        "avg_sentence_length_words", "greeting_style", "greetings",
        "closings", "roman_urdu_ratio", "preferred_language", "tone",
        "response_length", "top_words",
    ):
        assert key in body, f"missing key {key}"
    assert body["learned"] is True


# --- Safety guard -----------------------------------------------------------

def test_safety_guard_always_in_prompt():
    prompt = personality.build_personality_prompt()
    assert "not literally" in prompt
    assert "Never agree to a meeting" in prompt
    assert "Never disclose private" in prompt
    # Also when a profile has been learned.
    learned = personality.build_personality_prompt(personality.get_profile())
    assert "not literally" in learned
    assert "Roman Urdu" in learned


# --- Style test -------------------------------------------------------------

def test_style_test_fallback_uses_learned_greeting():
    r = client.get("/api/personality/style-test", params={"prompt": "hello"})
    assert r.status_code == 200
    body = r.json()
    assert body["style_applied"] is True
    assert body["source"] == "fallback"  # no Ollama on this VM
    assert "Salam" in body["reply"]  # learned greeting, not the default
    assert body["safety_guard_applied"] is True


def test_style_test_rejects_empty_prompt():
    assert client.get("/api/personality/style-test", params={"prompt": ""}).status_code == 422


class FakeOllama:
    model = "llama3.1:8b"
    seen_messages: list = []

    def is_reachable(self, timeout=2.0):
        return True

    def list_models(self):
        return ["llama3.1:8b"]

    def chat(self, messages):
        FakeOllama.seen_messages = messages
        return "MOCKED MODEL REPLY in learned style"


def test_style_test_with_mocked_ollama(monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(brain, "default_client", fake)
    r = client.get("/api/personality/style-test", params={"prompt": "Salam, kya haal hai?"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ollama"
    assert body["reply"] == "MOCKED MODEL REPLY in learned style"
    assert body["style_applied"] is True
    # The model actually received the safety guard + style guidance.
    system_text = FakeOllama.seen_messages[0]["content"]
    assert "not literally" in system_text
    assert "Roman Urdu" in system_text


# --- Reset ------------------------------------------------------------------

def test_reset_requires_confirm():
    r = client.post("/api/personality/reset", json={"confirm": False})
    assert r.status_code == 400
    assert _profile_count() > 0  # nothing was deleted


def test_reset_clears_profile():
    r = client.post("/api/personality/reset", json={"confirm": True})
    assert r.status_code == 200
    assert r.json()["learned"] is False
    assert r.json()["sample_count"] == 0
    body = client.get("/api/personality/style-test", params={"prompt": "hello"}).json()
    assert body["style_applied"] is False


# --- Chat regression (Phase 2 still works, with and without a profile) ------

def test_chat_still_works_after_personality():
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 200
    assert r.json()["source"] == "fallback"
    assert r.json()["intent"] == "greeting"
    # Add a sample, chat again — the learned greeting shows up, no crash.
    assert client.post("/api/personality/samples", json={"text": SAMPLES[0]}).status_code == 201
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 200
    assert "Salam" in r.json()["reply"]
    # Leave the DB clean for the next run.
    assert client.post("/api/personality/reset", json={"confirm": True}).status_code == 200
    assert _profile_count() == 0


def test_status_is_phase_4():
    body = client.get("/api/status").json()
    assert body["phase"] == "10"
    assert body["version"] == "1.0.0"


def test_health_still_ok():
    assert client.get("/health").json()["status"] == "ok"
