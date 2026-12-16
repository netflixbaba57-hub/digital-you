"""Backend tests — Phase 6 (video learning).

Videos the user owns are uploaded, audio is extracted with ffmpeg,
transcribed with local Whisper (Phase 3 service), summarised by the
local brain when Ollama is reachable (extractive summary otherwise,
honestly labelled), and indexed in Phase 5 memory as 'educational'.

Run from repo root: python -m pytest tests -v

Note: the test DB is shared across test files in one pytest run (the
first imported file's DATABASE_URL wins), so every test here uses
distinctive content and asserts on its own ids, never on empty-DB
assumptions. No real video files are committed; the "real" MP4 below
is generated on the fly with ffmpeg when it is available.
"""

import os
import shutil
import subprocess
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
from services.video import (  # noqa: E402
    create_video_record,
    extractive_summary,
    ingest_transcript,
)

client = TestClient(app)

TITLE = "Digital marketing basics zqx6"
TRANSCRIPT = (
    "Digital marketing has three main strategies. "
    "First, SEO helps people find your website on Google. "
    "Second, content marketing builds trust with helpful articles and videos. "
    "Third, email marketing keeps customers coming back with useful newsletters. "
    "Good digital marketing always starts with knowing your audience."
)


def _upload(filename, content, title=None):
    files = {"video": (filename, content, "video/mp4")}
    data = {"title": title} if title else {}
    return client.post("/api/videos/upload", files=files, data=data)


def _ingest(title=TITLE, transcript=TRANSCRIPT):
    record = create_video_record(title, "zqx6-test.mp4", original_filename="test.mp4")
    done = ingest_transcript(record["id"], transcript)
    assert done is not None
    assert done["status"] == "done", done
    return done


def _wait_done(video_id, timeout=30):
    """Upload is background now: poll like the app until done/failed."""
    import time
    deadline = time.time() + timeout
    body = {}
    while time.time() < deadline:
        body = client.get(f"/api/videos/{video_id}").json()
        if body.get("status") in ("done", "failed"):
            return body
        time.sleep(0.3)
    return body


def _delete(video_id):
    r = client.delete(f"/api/videos/{video_id}")
    assert r.status_code == 200, r.text


# --- Upload validation -------------------------------------------------------

def test_upload_no_file_422():
    assert client.post("/api/videos/upload").status_code == 422


def test_upload_unsupported_extension_400():
    r = _upload("notes.txt", b"hello world")
    assert r.status_code == 400, r.text
    assert "unsupported" in r.json()["detail"].lower()


def test_upload_no_extension_400():
    r = _upload("videofile", b"hello world")
    assert r.status_code == 400, r.text


def test_upload_empty_mp4_400():
    r = _upload("empty.mp4", b"")
    assert r.status_code == 400, r.text
    assert "empty" in r.json()["detail"].lower()


def test_upload_oversize_400(monkeypatch):
    monkeypatch.setattr(settings, "video_max_upload_mb", 0)
    r = _upload("small.mp4", b"fake video bytes" * 10)
    assert r.status_code == 400, r.text
    assert "too large" in r.json()["detail"].lower()


# --- Fake / unreadable uploads fail honestly, never crash --------------------

def test_upload_fake_mp4_fails_honestly():
    r = _upload("fake.mp4", b"this is not a video file" * 100, title="Fake video zqx6")
    assert r.status_code == 201, r.text
    body = _wait_done(r.json()["id"])
    assert body["status"] == "failed"
    assert body["error"], "a failed video must carry an honest reason"
    assert not body.get("transcript")
    # The failed record is still visible via the detail endpoint.
    detail = client.get(f"/api/videos/{body['id']}").json()
    assert detail["status"] == "failed"
    assert detail["error"] == body["error"]
    _delete(body["id"])


def test_upload_fake_mov_fails_honestly_not_400():
    # .mov is an accepted extension — it is not rejected, it just fails
    # processing honestly because the bytes are not a real video.
    r = _upload("fake.mov", b"not a video" * 100, title="Fake mov zqx6")
    assert r.status_code == 201, r.text
    assert _wait_done(r.json()["id"])["status"] == "failed"
    _delete(r.json()["id"])


def test_upload_real_mp4_without_whisper():
    """A real 1s MP4 (generated with ffmpeg) gets past ffprobe and audio
    extraction, then fails honestly because faster-whisper is not
    installed on this VM — no crash, no fake transcript."""
    if shutil.which("ffmpeg") is None:
        import pytest

        pytest.skip("ffmpeg not installed")
    tmp = Path(_tmp.name) / "real-zqx6.mp4"
    proc = subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=1",
         "-f", "lavfi", "-i", "sine=frequency=440:d=1",
         "-shortest", "-c:v", "libx264", "-c:a", "aac", str(tmp)],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    r = _upload("real.mp4", tmp.read_bytes(), title="Real one second zqx6")
    assert r.status_code == 201, r.text
    body = _wait_done(r.json()["id"])
    assert body["status"] == "failed"
    assert "faster-whisper" in body["error"].lower() or "transcription" in body["error"].lower(), body["error"]
    assert body.get("duration_seconds") is not None
    _delete(body["id"])


# --- Metadata-only ingest (transcript supplied directly) ---------------------

def test_ingest_transcript_creates_done_record():
    done = _ingest()
    assert done["summary"], "summary must not be empty"
    assert "marketing" in done["summary"].lower()
    assert isinstance(done["key_points"], list) and len(done["key_points"]) >= 1
    assert isinstance(done["notes"], list) and len(done["notes"]) >= 1
    assert done["transcript"] == TRANSCRIPT
    assert done["memory_id"], "ingest must index the video in memory"
    detail = client.get(f"/api/videos/{done['id']}").json()
    assert detail["status"] == "done"
    assert detail["summary"] == done["summary"]
    assert detail["key_points"] == done["key_points"]
    _delete(done["id"])


def test_ingest_indexes_educational_memory():
    done = _ingest()
    try:
        hits = client.get("/api/memory", params={"q": "digital marketing strategies"}).json()["memories"]
        assert any(m["id"] == done["memory_id"] for m in hits), hits
        mem = next(m for m in hits if m["id"] == done["memory_id"])
        assert mem["category"] == "educational"
        assert mem["source"] == f"video: {TITLE}"
        edu = client.get("/api/memory", params={"category": "educational"}).json()["memories"]
        assert any(m["id"] == done["memory_id"] for m in edu)
    finally:
        _delete(done["id"])


def test_videos_list_shows_status_without_transcript():
    done = _ingest()
    try:
        videos = client.get("/api/videos").json()["videos"]
        row = next(v for v in videos if v["id"] == done["id"])
        assert row["status"] == "done"
        assert row["title"] == TITLE
        assert "transcript" not in row, "list view must not ship full transcripts"
    finally:
        _delete(done["id"])


# --- Ask about a video ---------------------------------------------------------

def test_ask_video_finds_strategies():
    done = _ingest()
    try:
        r = client.post(
            f"/api/videos/{done['id']}/ask",
            json={"question": "Tell me about SEO and email marketing in this video"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["video_id"] == done["id"]
        assert body["source"] in ("ollama", "extractive")
        assert "seo" in body["reply"].lower(), body["reply"]
        assert "email" in body["reply"].lower(), body["reply"]
    finally:
        _delete(done["id"])


def test_ask_video_three_strategies_question():
    done = _ingest()
    try:
        r = client.post(
            f"/api/videos/{done['id']}/ask",
            json={"question": "What were the three marketing strategies from that video?"},
        )
        assert r.status_code == 200
        assert "three" in r.json()["reply"].lower(), r.json()["reply"]
    finally:
        _delete(done["id"])


def test_ask_video_no_match_is_honest():
    done = _ingest()
    try:
        r = client.post(
            f"/api/videos/{done['id']}/ask",
            json={"question": "zqx blorptastic quokka wibble"},
        )
        assert r.status_code == 200
        assert "could not find" in r.json()["reply"].lower(), r.json()["reply"]
    finally:
        _delete(done["id"])


def test_ask_failed_video_is_unavailable():
    r = _upload("fake2.mp4", b"not a video" * 100, title="Fake ask zqx6")
    video_id = r.json()["id"]
    try:
        assert _wait_done(video_id)["status"] == "failed"
        ask = client.post(f"/api/videos/{video_id}/ask", json={"question": "what is this about?"})
        assert ask.status_code == 200, ask.text
        assert ask.json()["source"] == "unavailable"
        assert "not ready" in ask.json()["reply"].lower()
    finally:
        _delete(video_id)


def test_ask_unknown_video_404():
    assert client.post("/api/videos/999999999/ask", json={"question": "hi"}).status_code == 404


def test_ask_empty_question_422():
    done = _ingest()
    try:
        assert client.post(f"/api/videos/{done['id']}/ask", json={"question": ""}).status_code == 422
    finally:
        _delete(done["id"])


def test_get_unknown_video_404():
    assert client.get("/api/videos/999999999").status_code == 404


# --- Delete --------------------------------------------------------------------

def test_delete_video_removes_record_and_memory():
    done = _ingest()
    memory_id = done["memory_id"]
    assert client.delete(f"/api/videos/{done['id']}").status_code == 200
    assert client.get(f"/api/videos/{done['id']}").status_code == 404
    assert client.delete(f"/api/videos/{done['id']}").status_code == 404
    assert not any(v["id"] == done["id"] for v in client.get("/api/videos").json()["videos"])
    # The video's memory goes with it (it was only this video's summary).
    hits = client.get("/api/memory", params={"q": "digital marketing strategies"}).json()["memories"]
    assert not any(m["id"] == memory_id for m in hits)


# --- Brain: find_video now searches learned videos -----------------------------

def test_chat_find_video_uses_learned_video():
    done = _ingest()
    try:
        r = client.post("/api/chat", json={"message": "find the video about digital marketing strategies"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["intent"] == "find_video"
        assert TITLE in body["reply"], body["reply"]
    finally:
        _delete(done["id"])


def test_chat_find_video_none_learned_is_honest():
    r = client.post("/api/chat", json={"message": "find the video about zqx6 nonexistent topic"})
    assert r.status_code == 200
    assert r.json()["intent"] == "find_video"
    assert "nahi mila" in r.json()["reply"], r.json()["reply"]


# --- Extractive summary (pure function) ------------------------------------------

def test_extractive_summary_picks_top_sentences():
    summary, key_points, notes = extractive_summary(TRANSCRIPT)
    assert "marketing" in summary.lower()
    assert 1 <= len(key_points) <= 5
    assert notes, "notes/topics must not be empty"
    assert "market" in notes or "marketing" in notes  # stemmed token


def test_extractive_summary_empty():
    assert extractive_summary("") == ("", [], [])


# --- Status / version --------------------------------------------------------------

def test_status_is_phase_8():
    body = client.get("/api/status").json()
    assert body["phase"] == "11"
    assert body["version"] == "1.4.2"
    assert isinstance(body["video_count"], int) and body["video_count"] >= 0
    assert isinstance(body["video_ffmpeg_available"], bool)
    assert isinstance(body["video_stt_available"], bool)
