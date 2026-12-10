"""Backend tests — Phase 3 (voice control).

Whisper (faster-whisper) and Piper are NOT installed in this environment,
so these tests exercise the honest-unavailable path: the API must report
unavailability with a clear message and never crash or fake a transcript.
A tiny WAV is generated in-memory with the stdlib ``wave`` module (no
ffmpeg needed). Run from repo root: python -m pytest tests -v
"""

import io
import os
import sys
import tempfile
import wave
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/digital_you.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

import services.voice as voice  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)


def make_wav_bytes(seconds: float = 1.0, freq: int = 440) -> bytes:
    """1s of a sine tone, 16 kHz mono 16-bit WAV, in memory."""
    import math

    rate = 16000
    frames = b"".join(
        int(12000 * math.sin(2 * math.pi * freq * i / rate)).to_bytes(2, "little", signed=True)
        for i in range(int(rate * seconds))
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(frames)
    return buf.getvalue()


# --- Status: honest availability flags --------------------------------------

def test_voice_status_shape():
    r = client.get("/api/voice/status")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "stt_available", "stt_model", "tts_available",
        "ffmpeg_available", "wake_word_supported",
    ):
        assert key in body, f"missing key {key}"
    assert body["wake_word_supported"] is False
    assert isinstance(body["stt_available"], bool)
    assert isinstance(body["tts_available"], bool)


def test_voice_status_matches_environment():
    """faster-whisper / piper are not installed here, so both must be False
    (the test adapts if a future environment does install them)."""
    import importlib.util

    body = client.get("/api/voice/status").json()
    assert body["stt_available"] == (importlib.util.find_spec("faster_whisper") is not None)
    assert body["tts_available"] is False  # needs Piper AND a voice model file
    assert body["stt_model"] == "tiny"


def test_voice_status_in_api_status():
    body = client.get("/api/status").json()
    assert body["phase"] == "10"
    assert body["version"] == "1.0.0"
    assert body["voice_stt_available"] is False
    assert body["voice_tts_available"] is False
    assert body["voice_wake_word_supported"] is False


def test_voice_status_unit():
    status = voice.voice_status()
    assert status["wake_word_supported"] is False
    assert "openWakeWord" in status["wake_word_note"]
    assert status["stt_available"] == voice.FASTER_WHISPER_AVAILABLE
    assert status["tts_available"] == voice.tts_available()


# --- Transcribe: validation + graceful unavailability ------------------------

def test_transcribe_no_file():
    # FastAPI: missing required UploadFile -> 422.
    assert client.post("/api/voice/transcribe").status_code == 422


def test_transcribe_empty_file():
    r = client.post(
        "/api/voice/transcribe",
        files={"audio": ("empty.wav", b"", "audio/wav")},
    )
    assert r.status_code == 400
    assert "empty" in r.json()["detail"].lower()


def test_transcribe_unsupported_format():
    r = client.post(
        "/api/voice/transcribe",
        files={"audio": ("note.txt", b"hello", "text/plain")},
    )
    assert r.status_code == 400
    assert "unsupported" in r.json()["detail"].lower()


def test_transcribe_tiny_wav_graceful_unavailable():
    """A real 1s WAV upload must not crash. With no faster-whisper here it
    must answer 503 naming Whisper; if Whisper were installed it would
    answer 200 with a (possibly empty) transcript."""
    wav = make_wav_bytes()
    r = client.post(
        "/api/voice/transcribe",
        files={"audio": ("test.wav", wav, "audio/wav")},
    )
    if voice.FASTER_WHISPER_AVAILABLE:
        assert r.status_code == 200
        body = r.json()
        assert "text" in body and "language" in body
    else:
        assert r.status_code == 503
        assert "whisper" in r.json()["detail"].lower()


def test_transcribe_unit_unavailable():
    result, reason = voice.transcribe_file(Path(_tmp.name) / "nope.wav")
    assert result is None
    assert reason is not None
    if not voice.FASTER_WHISPER_AVAILABLE:
        assert "faster-whisper" in reason


def test_transcribe_does_not_leave_uploads():
    wav = make_wav_bytes()
    client.post("/api/voice/transcribe", files={"audio": ("test.wav", wav, "audio/wav")})
    upload_dir = Path(_tmp.name) / "uploads"
    leftovers = list(upload_dir.glob("*")) if upload_dir.is_dir() else []
    assert leftovers == [], f"upload files left behind: {leftovers}"


# --- Speak: validation + graceful unavailability -----------------------------

def test_speak_no_piper_model_returns_503():
    r = client.post("/api/voice/speak", json={"text": "Salam, main Digital You hoon."})
    if voice.tts_available():
        assert r.status_code == 200
        assert r.headers["content-type"] == "audio/wav"
        assert len(r.content) > 44  # more than a bare WAV header
    else:
        assert r.status_code == 503
        detail = r.json()["detail"].lower()
        assert "piper" in detail


def test_speak_rejects_empty():
    assert client.post("/api/voice/speak", json={"text": ""}).status_code == 422


def test_speak_unit_unavailable():
    result, reason = voice.speak_text("hello")
    assert result is None
    assert reason is not None
    assert "piper" in reason.lower()


# --- Chat flow still works (Phase 2 regression) ------------------------------

def test_chat_still_works_after_voice():
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "fallback"
    assert body["intent"] == "greeting"


def test_health_still_ok():
    assert client.get("/health").json()["status"] == "ok"
