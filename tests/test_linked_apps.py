"""v1.3.0: per-user app linking + AI providers (mocked HTTP)."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/test.db")
os.environ.setdefault("STORAGE_DIR", _tmp.name)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from services import linked  # noqa: E402

client = TestClient(app)


class FakeResp:
    def __init__(self, code, data):
        self.status_code, self._data, self.text = code, data, str(data)
    def json(self):
        return self._data


def _auth(name):
    client.post("/api/auth/register", json={"username": name, "password": "secret123"})
    r = client.post("/api/auth/login", json={"username": name, "password": "secret123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_save_mask_isolation_and_test():
    a, b = _auth("linkusera"), _auth("linkuserb")
    r = client.post("/api/integrations/telegram", headers=a,
                    json={"fields": {"bot_token": "123456:ABCsecretXYZ9"}})
    assert r.status_code == 200 and r.json()["configured"]
    assert "ABCsecret" not in r.text and r.json()["values"]["bot_token"].endswith("XYZ9")
    items = client.get("/api/integrations", headers=b).json()["integrations"]
    tg = [i for i in items if i["platform"] == "telegram"][0]
    assert not tg["configured"] and tg["guide"]
    with patch.object(linked, "_http_get",
                      return_value=FakeResp(200, {"ok": True, "result": {"username": "mybot"}})):
        r = client.post("/api/integrations/telegram/test", headers=a)
    assert r.json()["reachable"] and "mybot" in r.json()["message"]
    assert client.delete("/api/integrations/telegram", headers=a).json()["disconnected"]


def test_whatsapp_save_and_send_test():
    a = _auth("linkusera")
    r = client.post("/api/integrations/whatsapp", headers=a, json={"fields": {
        "phone_number_id": "111222", "access_token": "EAAtoken9999"}})
    assert r.status_code == 200
    with patch.object(linked, "_http_post", return_value=FakeResp(200, {"messages": []})):
        r = client.post("/api/integrations/whatsapp/send-test", headers=a,
                        json={"to": "923001234567", "message": "hi"})
    assert r.json()["sent"]


def test_ai_provider_save_select_chat_fallback():
    a = _auth("linkusera")
    r = client.post("/api/ai-providers/openai", headers=a,
                    json={"api_key": "sk-testkey1234", "model": "gpt-4o-mini"})
    assert r.json()["configured"] and "sk-testkey" not in r.text
    assert client.post("/api/ai-providers/select", headers=a,
                       json={"provider": "openai"}).json()["selected"] == "openai"
    fake = FakeResp(200, {"choices": [{"message": {"content": "provider jawab"}}],
                          "usage": {"total_tokens": 42}})
    with patch.object(linked, "_http_post", return_value=fake):
        r = client.post("/api/chat", headers=a, json={"message": "salam"})
    assert r.json()["source"] == "openai" and r.json()["usage"]["total_tokens"] == 42
    # provider fail -> Ollama/fallback note, no crash
    with patch.object(linked, "_http_post", return_value=FakeResp(401, {"error": "bad"})):
        r = client.post("/api/chat", headers=a, json={"message": "salam"})
    assert r.status_code == 200 and "did not work" in r.json()["reply"]
    data = client.get("/api/ai-providers", headers=a).json()
    assert "muse.ai" in data["muse_note"]
    client.post("/api/ai-providers/select", headers=a, json={"provider": "ollama"})
