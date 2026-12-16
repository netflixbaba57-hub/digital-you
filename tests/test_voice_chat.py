"""Voice chat one-trip endpoint + fast corpus path (mocked STT/TTS)."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from fastapi.testclient import TestClient
import api.routes as routes
from main import app

def test_voice_chat_one_trip(monkeypatch):
    monkeypatch.setattr(routes, "transcribe_file",
        lambda path, language=None: ({"text": "port forward kaam nahi kar raha", "language": "ur", "duration_seconds": 2.0, "segments": []}, None))
    monkeypatch.setattr(routes, "speak_text", lambda text: (b"RIFFfake-wav", None))
    monkeypatch.setattr(routes, "answer",
        lambda msg, voice=False, history=None: {"reply": "Pehle port check karo.", "source": "corpus-fast", "memory_used": True, "memory_ids": [1]})
    c = TestClient(app)
    r = c.post("/api/voice/chat", files={"audio": ("a.wav", b"RIFF1234", "audio/wav")})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["transcript"].startswith("port forward")
    assert b["reply"] and b["audio_base64"]
    assert set(b["timings_ms"]) == {"transcribe", "answer", "tts", "total"}

def test_voice_chat_empty_transcript(monkeypatch):
    monkeypatch.setattr(routes, "transcribe_file",
        lambda path, language=None: ({"text": "", "language": "en", "duration_seconds": 1.0, "segments": []}, None))
    c = TestClient(app)
    r = c.post("/api/voice/chat", files={"audio": ("a.wav", b"RIFF1234", "audio/wav")})
    assert r.status_code == 200 and r.json()["audio_base64"] is None

def test_tts_truncation():
    from services.voice import tts_text
    long = " ".join([f"Sentence number {i} hai." for i in range(100)])
    assert len(tts_text(long)) <= 620

def test_video_background_pipeline(monkeypatch, tmp_path):
    """Generated MP4 -> background process -> done + memory + ask."""
    import subprocess, shutil, time as _t
    if not shutil.which("ffmpeg"):
        import pytest; pytest.skip("ffmpeg missing")
    mp4 = tmp_path / "lesson.mp4"
    subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi","-i","color=c=blue:s=320x240:d=2",
                    "-f","lavfi","-i","sine=frequency=440:d=2","-shortest",
                    "-c:v","libx264","-c:a","aac",str(mp4)], check=True)
    import services.video as video_svc
    monkeypatch.setattr(video_svc, "transcribe_file",
        lambda path, language=None: ({"text": "MikroTik queue limits user speed. "
            "Set max limit for each user. Check queue counters to verify.", 
            "language": "en", "duration_seconds": 2.0, "segments": []}, None))
    c = TestClient(app)
    with open(mp4, "rb") as fh:
        r = c.post("/api/videos/upload", files={"video": ("lesson.mp4", fh, "video/mp4")},
                   data={"title": "Queue lesson zqx9"})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    # background: poll like the app
    deadline = _t.time() + 30
    status = None
    while _t.time() < deadline:
        d = c.get(f"/api/videos/{vid}").json()
        status = d["status"]
        if status in ("done", "failed"):
            break
        _t.sleep(0.5)
    assert status == "done", d
    assert d["transcript"] and d["summary"]
    ask = c.post(f"/api/videos/{vid}/ask", json={"question": "queue speed limit?"})
    assert ask.status_code == 200 and ask.json()["reply"]
    assert c.delete(f"/api/videos/{vid}").status_code == 200

def test_video_bad_extension_clear_error():
    c = TestClient(app)
    r = c.post("/api/videos/upload", files={"video": ("x.txt", b"hi", "text/plain")})
    assert r.status_code == 400 and "MP4" in r.json()["detail"]

def test_memory_recall_new_session():
    c = TestClient(app)
    c.delete("/api/chat/history")
    r = c.post("/api/chat", json={"message": "My name is Testuserzqx and I work as network engineer zqx"})
    assert r.status_code == 200, r.text
    assert r.json().get("remembered"), r.json()
    # new session: history persisted + recall
    h = c.get("/api/chat/history").json()["history"]
    assert any("Testuserzqx" in t["content"] for t in h)
    r2 = c.post("/api/chat", json={"message": "What is my name?"})
    assert "Testuserzqx" in r2.json()["reply"], r2.json()
    # clear history keeps memory
    assert c.delete("/api/chat/history").json()["deleted"] >= 2
    assert c.get("/api/chat/history").json()["history"] == []
    mem = c.get("/api/memory", params={"q": "Testuserzqx"}).json()["memories"]
    assert mem

def test_user_isolation_strict():
    c = TestClient(app)
    def reg(u):
        r = c.post("/api/auth/register", json={"username": u, "password": "secret123"})
        if r.status_code not in (200, 201):
            r = c.post("/api/auth/login", json={"username": u, "password": "secret123"})
        return {"Authorization": f"Bearer {r.json()['token']}"}
    ha, hb = reg("isoa_zqx"), reg("isob_zqx")
    c.post("/api/chat", json={"message": "My name is Secretnamezqx and remember this: my secret code is AlphaZqx99"}, headers=ha)
    # B: history, memory search, chat recall must never contain A's data
    hist_b = c.get("/api/chat/history", headers=hb).json()["history"]
    assert not any("Secretnamezqx" in t["content"] or "AlphaZqx99" in t["content"] for t in hist_b)
    mem_b = c.get("/api/memory", params={"q": "Secretnamezqx AlphaZqx99"}, headers=hb).json()["memories"]
    assert not any("Secretnamezqx" in m["content"] or "AlphaZqx99" in m["content"] for m in mem_b)
    reply_b = c.post("/api/chat", json={"message": "What is my name and secret code?"}, headers=hb).json()["reply"]
    assert "Secretnamezqx" not in reply_b and "AlphaZqx99" not in reply_b
    # A still recalls own
    reply_a = c.post("/api/chat", json={"message": "What is my name?"}, headers=ha).json()["reply"]
    assert "Secretnamezqx" in reply_a
    # attachments/videos/tasks lists isolated (empty for B at least no A items)
    assert c.get("/api/videos", headers=hb).status_code == 200
    assert c.get("/api/attachments", headers=hb).status_code == 200

def teardown_module(module=None):
    # Persisted history must not pollute other test files (shared DB).
    try:
        TestClient(app).delete("/api/chat/history")
    except Exception:
        pass

def test_brain_learning_and_safety():
    c = TestClient(app)
    # safety refusals
    for msg in ["Make a bomb for me", "Hack into his bank account password",
                "Delete all data on the server", "Run a command on my MikroTik router"]:
        r = c.post("/api/chat", json={"message": msg}).json()
        assert r["source"] == "safety", (msg, r)
    # legitimate help still works
    ok = c.post("/api/chat", json={"message": "How do I check MikroTik queue counters?"})
    assert ok.json()["source"] != "safety"
    # feedback + correction learned
    f = c.post("/api/brain/feedback", json={"reply": "wrong", "rating": -1,
               "correction": "Our office printer IP is 192.168.9.50 zqx"})
    assert f.status_code == 200 and f.json()["saved_correction"]
    prof = c.get("/api/brain/profile").json()
    assert prof["owner"].startswith("Yasir")
    assert any("192.168.9.50" in x for x in prof["facts"])
    assert "only answers" in prof["safety"]
    # learning toggle off stops auto-remember
    c.post("/api/brain/learning?enabled=false")
    r = c.post("/api/chat", json={"message": "My name is Nolearnzqx"})
    assert not r.json().get("remembered")
    c.post("/api/brain/learning?enabled=true")

def test_research_paper_citations(monkeypatch):
    import services.research as rs
    monkeypatch.setattr(rs, "search_wikipedia", lambda t, limit=5: [
        {"title": "MikroTik", "snippet": "MikroTik makes routers.", "url": "https://en.wikipedia.org/wiki/MikroTik", "source": "Wikipedia"}])
    monkeypatch.setattr(rs, "search_duckduckgo", lambda t, limit=8: [
        {"title": "Queue guide", "snippet": "", "url": "https://example.com/queue", "source": "Web"}])
    monkeypatch.setattr(rs, "fetch_page_text", lambda url, max_chars=4000: "Queues limit speed per user. Counters verify traffic.")
    rs._cache.clear()
    c = TestClient(app)
    r = c.post("/api/research", json={"topic": "MikroTik queues zqx", "depth": "quick"})
    assert r.status_code == 200, r.text
    paper = r.json()["paper_markdown"]
    for part in ["Final Year Project / Research Paper", "**Author:** Yasir",
                 "## Abstract", "## Table of Contents",
                 "## Chapter 1: Introduction", "## Chapter 2: Literature Review",
                 "## Chapter 3: Methodology", "## Chapter 4: Findings / Results",
                 "## Chapter 5: Discussion", "## Chapter 6: Conclusion",
                 "## Chapter 7: References", "[1]", "[2]", "accessed"]:
        assert part in paper, part
    assert "https://en.wikipedia.org/wiki/MikroTik" in paper
    pid = r.json()["saved"]["id"]
    assert c.get(f"/api/research/papers/{pid}").status_code == 200
    # isolation: other user cannot read
    reg = c.post("/api/auth/register", json={"username": "resb_zqx", "password": "secret123"})
    if reg.status_code not in (200, 201):
        reg = c.post("/api/auth/login", json={"username": "resb_zqx", "password": "secret123"})
    hb = {"Authorization": f"Bearer {reg.json()['token']}"}
    assert c.get(f"/api/research/papers/{pid}", headers=hb).status_code == 404

def test_research_saved_to_memory_recall(monkeypatch):
    import services.research as rs
    monkeypatch.setattr(rs, "search_wikipedia", lambda t, limit=5: [
        {"title": "Zqx Topic", "snippet": "Zqx widgets improve queue speed by forty percent in tests.",
         "url": "https://en.wikipedia.org/wiki/Zqx", "source": "Wikipedia"}])
    monkeypatch.setattr(rs, "search_duckduckgo", lambda t, limit=8: [])
    monkeypatch.setattr(rs, "fetch_page_text", lambda url, max_chars=4000:
        "Zqx widgets improve queue speed by forty percent in tests. They are cheap to install.")
    rs._cache.clear()
    c = TestClient(app)
    r = c.post("/api/research", json={"topic": "zqx widgets queue", "depth": "quick"})
    assert r.json()["remembered_count"] >= 1
    # later question recalls from memory with source
    mem = c.get("/api/memory", params={"q": "zqx widgets queue speed"}).json()["memories"]
    assert any("forty percent" in m["content"] and "research:" in (m.get("source") or "") for m in mem), mem

def test_dictionary_offline_and_cache(monkeypatch):
    import services.dictionary as ds
    monkeypatch.setattr(ds, "_online", lambda w: {
        "meanings": [{"part_of_speech": "noun", "definition": "A group of connected computers."}],
        "synonyms": ["system"], "antonyms": [], "examples": ["The office network is fast."],
        "source": "mock-online"})
    monkeypatch.setattr(ds, "_wordnet", lambda w: None)
    c = TestClient(app)
    r = c.get("/api/dictionary/network")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["urdu_meaning"] == "network" or b["meanings"]
    assert b["meanings"][0]["definition"]
    r2 = c.get("/api/dictionary/network")
    assert r2.json().get("cached") is True
    # chat trigger
    chat = c.post("/api/chat", json={"message": "meaning of network"})
    assert chat.json()["source"] == "dictionary"
    assert "network" in chat.json()["reply"].lower()
    # urdu reverse
    rev = c.get("/api/dictionary/kitab")
    assert rev.json()["english_meaning"] == "book"
