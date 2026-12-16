"""Chat-first router + multiple conversations isolation."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from fastapi.testclient import TestClient
import api.routes as routes
from main import app

c = TestClient(app)

def chat(msg, cid=None):
    body = {"message": msg}
    if cid: body["conversation_id"] = cid
    r = c.post("/api/chat", json=body)
    assert r.status_code == 200, r.text
    return r.json()

def test_help_and_dictionary_and_owner():
    assert "meaning of" in chat("help")["reply"]
    assert "research:" in chat("kya kar sakte ho")["reply"]
    d = chat("meaning of network")
    assert d["intent"] == "dictionary" and "network" in d["reply"].lower()
    assert chat("network ka matlab")["intent"] == "dictionary"
    assert "Yasir" in chat("who is the owner?")["reply"]

def test_brain_memory_integrations_status():
    chat("remember this: my router is MikroTik zqx77")
    assert "zqx77" in chat("what have you learned?")["reply"]
    assert "zqx77" in chat("search memory: MikroTik zqx77")["reply"]
    assert "Memory counts" in chat("my memories")["reply"]
    assert "Telegram" in chat("linked apps status")["reply"]
    assert "Selected AI" in chat("which ai is selected?")["reply"]
    assert "Server:" in chat("server status")["reply"]
    assert "videos" in chat("my videos")["reply"].lower()
    assert "attachments" in chat("my attachments")["reply"].lower()

def test_research_and_image_from_chat(monkeypatch):
    monkeypatch.setattr(routes.research_svc, "research",
        lambda topic, depth="quick": {"paper_markdown": f"# {topic}\nFindings here.",
            "sources": [{"title": "Src", "url": "https://example.com/x", "text": "fact zqx"}]})
    r = chat("research: MikroTik queue")
    assert r["intent"] == "research" and "example.com" in r["reply"] and "show paper" in r["reply"]
    assert "MikroTik queue" in chat("my research papers")["reply"]
    img = chat("network diagram banao")
    assert img["image_base64"] and img["image_kind"] == "flowchart"

def test_multiple_conversations_isolated():
    a = c.post("/api/conversations", json={"title": "Work zqx"}).json()
    b = c.post("/api/conversations", json={"title": "Home zqx"}).json()
    chat("remember this: secret alpha zqx111", a["id"])
    # history isolation
    ha = c.get(f"/api/chat/history?conversation_id={a['id']}").json()["history"]
    hb = c.get(f"/api/chat/history?conversation_id={b['id']}").json()["history"]
    assert any("alpha zqx111" in t["content"] for t in ha)
    assert not any("alpha zqx111" in t["content"] for t in hb)
    # rename + list + delete
    assert c.patch(f"/api/conversations/{b['id']}", json={"title": "Family zqx"}).status_code == 200
    titles = [x["title"] for x in c.get("/api/conversations").json()["conversations"]]
    assert "Work zqx" in titles and "Family zqx" in titles
    assert c.delete(f"/api/conversations/{b['id']}").status_code == 200
    titles = [x["title"] for x in c.get("/api/conversations").json()["conversations"]]
    assert "Family zqx" not in titles
