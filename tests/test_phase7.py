"""Backend tests — Phase 7 (communication integrations).

Official APIs only: WhatsApp Business Cloud, Telegram Bot, Gmail
OAuth, Messenger Platform, Instagram Messaging. No real platform
account or credential exists on this VM, so every live test here is
either an honest not-configured answer or a mocked provider call —
never a real send to a real platform. Sending is double-gated
(explicit approval + *_ENABLED flag) and every gate is tested.

Run from repo root: python -m pytest tests -v

Note: the test DB is shared across test files in one pytest run (the
first imported file's DATABASE_URL wins), so every test here uses
distinctive content and asserts on its own rows, never on empty-DB
assumptions.
"""

import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/test7.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from connectors import PLATFORM_IDS, get_connector, list_statuses  # noqa: E402
from connectors.telegram import TelegramConnector  # noqa: E402
from connectors.whatsapp import WhatsAppConnector  # noqa: E402
from core.config import settings  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)

MARK = "zqx7"


class _FakeResp:
    """Minimal stand-in for an httpx.Response."""

    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


# --- Integration list / status ------------------------------------------------


def test_list_returns_all_five_platforms_in_order():
    r = client.get("/api/integrations")
    assert r.status_code == 200, r.text
    items = r.json()["integrations"]
    assert [i["platform"] for i in items] == PLATFORM_IDS + ["snapchat"]  # v1.3.0 note card
    assert PLATFORM_IDS == ["whatsapp", "telegram", "gmail", "messenger", "instagram"]
    for item in items[:5]:
        assert item["display_name"]
        assert item["api_name"]
        assert item["description"]
        assert item["setup_url"].startswith("https://")
        assert item["can_do"] and item["cannot_do"]
        assert item["requires"]
        # No secret can ever leak through the status endpoint: no
        # token/secret *field* in the response, and the `requires`
        # list only names env vars (it never carries their values).
        assert not any("token" in k or "secret" in k for k in item.keys())
        assert all(isinstance(req, str) and req.isupper() for req in item["requires"])


def test_list_all_not_configured_without_credentials():
    r = client.get("/api/integrations")
    items = r.json()["integrations"]
    assert all(i["configured"] is False for i in items), items
    assert all(i["sending_enabled"] is False for i in items), items


def test_status_is_phase_8_with_integration_counts():
    r = client.get("/api/status")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["phase"] == "11"
    assert body["version"] == "1.1.0"
    assert body["integrations_count"] == 5
    assert body["integrations_configured"] == 0
    assert body["integrations_sending_enabled"] == 0


def test_connector_statuses_match_list_endpoint():
    statuses = list_statuses()
    assert [s["platform"] for s in statuses] == PLATFORM_IDS
    assert all(s["configured"] is False for s in statuses)


def test_configured_flag_follows_env(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "whatsapp_access_token", "fake-token")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "12345")
    r = client.get("/api/integrations")
    by_id = {i["platform"]: i for i in r.json()["integrations"]}
    # "configured" = this user saved their own key; a server .env key
    # is labelled separately and must not look like a linked account.
    assert by_id["telegram"]["configured"] is False
    assert by_id["telegram"]["env_configured"] is True
    assert by_id["telegram"]["source"] == "server settings (.env)"
    assert by_id["whatsapp"]["configured"] is False
    assert by_id["whatsapp"]["env_configured"] is True
    assert by_id["gmail"]["configured"] is False
    assert by_id["gmail"]["env_configured"] is False
    assert by_id["messenger"]["configured"] is False
    assert by_id["instagram"]["configured"] is False


def test_unknown_connector_is_none():
    assert get_connector("snapchat") is None
    assert get_connector("carrier-pigeon") is None


# --- Dry-run test endpoint (never sends) --------------------------------------


def test_test_endpoint_unknown_platform_404():
    assert client.post("/api/integrations/snapchat/test").status_code == 404
    assert client.post("/api/integrations/nope/test").status_code == 404


def test_test_endpoint_not_configured_is_honest_no_crash():
    for platform in PLATFORM_IDS:
        r = client.post(f"/api/integrations/{platform}/test")
        assert r.status_code == 200, (platform, r.text)
        body = r.json()
        assert body["platform"] == platform
        assert body["configured"] is False
        assert body["reachable"] is False
        assert body["status"] == "not_configured"
        assert body["message"], "a not-configured test must explain how to set it up"


def test_test_endpoint_reachable_with_mocked_provider(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(
        TelegramConnector,
        "_get",
        staticmethod(lambda url, **kw: _FakeResp(200, {"ok": True, "result": {"username": "digitalyou_bot", "first_name": "Digital You"}})),
    )
    r = client.post("/api/integrations/telegram/test")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "reachable"
    assert body["reachable"] is True
    assert "digitalyou_bot" in body["message"]


def test_test_endpoint_unreachable_with_mocked_provider(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(
        TelegramConnector,
        "_get",
        staticmethod(lambda url, **kw: _FakeResp(401, {"ok": False, "description": "Unauthorized"})),
    )
    r = client.post("/api/integrations/telegram/test")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "unreachable"
    assert body["reachable"] is False


# --- Draft endpoint (never sends) ---------------------------------------------


def test_draft_unknown_platform_404():
    r = client.post("/api/integrations/snapchat/draft", json={"incoming_message": "hi"})
    assert r.status_code == 404, r.text


def test_draft_empty_message_422():
    r = client.post("/api/integrations/telegram/draft", json={"incoming_message": ""})
    assert r.status_code == 422, r.text
    r = client.post("/api/integrations/telegram/draft", json={})
    assert r.status_code == 422, r.text


def test_draft_generates_reply_without_sending():
    incoming = f"Are you available for a meeting tomorrow {MARK}?"
    r = client.post("/api/integrations/telegram/draft", json={"incoming_message": incoming})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["platform"] == "telegram"
    assert body["draft"], "a draft must contain a suggested reply"
    assert body["sent"] is False
    assert body["intent"]
    assert "nothing was sent" in body["note"].lower()
    # The draft must not claim a meeting was confirmed.
    assert "confirmed" not in body["draft"].lower() or "not" in body["draft"].lower()


def test_draft_is_audited_without_message_body():
    incoming = f"secret body text {MARK} draft-audit"
    client.post("/api/integrations/whatsapp/draft", json={"incoming_message": incoming})
    audit = client.get("/api/integrations/audit?limit=10").json()["audit"]
    drafts = [a for a in audit if a["platform"] == "whatsapp" and a["action"] == "draft"]
    assert drafts, "draft attempts must be audit-logged"
    assert drafts[0]["status"] == "draft_generated"
    # Message bodies are never stored in the audit log by default.
    assert incoming not in str(drafts), "audit log must not contain the message body"


# --- Send endpoint: double gate ------------------------------------------------


def test_send_unknown_platform_404():
    r = client.post(
        "/api/integrations/snapchat/send",
        json={"recipient": "1", "message": "hi", "approved": True},
    )
    assert r.status_code == 404, r.text


def test_send_without_approval_is_rejected():
    r = client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": f"hello {MARK}"},
    )
    assert r.status_code == 403, r.text
    assert "approval" in r.json()["detail"].lower()
    r = client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": f"hello {MARK}", "approved": False},
    )
    assert r.status_code == 403, r.text


def test_send_approved_but_disabled_is_rejected(monkeypatch):
    # Configured, but the explicit *_ENABLED flag is off (the default).
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", False)
    r = client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": f"hello {MARK}", "approved": True},
    )
    assert r.status_code == 403, r.text
    assert "disabled" in r.json()["detail"].lower()


def test_send_approved_and_enabled_but_unconfigured_is_409(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    r = client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": f"hello {MARK}", "approved": True},
    )
    assert r.status_code == 409, r.text


def test_send_rejections_are_audited():
    client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": f"rejected {MARK}", "approved": False},
    )
    audit = client.get("/api/integrations/audit?limit=20").json()["audit"]
    rejected = [
        a for a in audit
        if a["platform"] == "telegram" and a["action"] == "send" and a["status"] == "rejected_not_approved"
    ]
    assert rejected, "rejected sends must be audit-logged"


def test_send_succeeds_only_with_mocked_provider(monkeypatch):
    # The ONLY way a send succeeds here is a mocked provider call:
    # no real Telegram account is contacted.
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    monkeypatch.setattr(
        TelegramConnector,
        "_post",
        staticmethod(lambda url, **kw: _FakeResp(200, {"ok": True, "result": {"message_id": 42}})),
    )
    r = client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": f"hello {MARK}", "approved": True},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sent"] is True
    assert body["status"] == "sent"
    assert body["provider_id"] == "42"


def test_send_provider_error_is_502_not_crash(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    monkeypatch.setattr(
        TelegramConnector,
        "_post",
        staticmethod(lambda url, **kw: _FakeResp(403, {"ok": False, "description": "Forbidden: bot was blocked"})),
    )
    r = client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": f"hello {MARK}", "approved": True},
    )
    assert r.status_code == 502, r.text
    assert "403" in r.json()["detail"]


def test_send_empty_message_422():
    r = client.post(
        "/api/integrations/telegram/send",
        json={"recipient": "123", "message": "", "approved": True},
    )
    assert r.status_code == 422, r.text


# --- Connector-level gates ------------------------------------------------------


def test_connector_send_refuses_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", False)
    result = TelegramConnector().send_message("123", "hi")
    assert result["sent"] is False
    assert result["status"] == "sending_disabled"


def test_connector_send_refuses_when_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    result = TelegramConnector().send_message("123", "hi")
    assert result["sent"] is False
    assert result["status"] == "not_configured"


def test_whatsapp_test_not_configured_names_requirements():
    result = WhatsAppConnector().test_connection()
    assert result["status"] == "not_configured"
    assert "WHATSAPP_ACCESS_TOKEN" in result["message"]
    assert "WHATSAPP_PHONE_NUMBER_ID" in result["message"]


# --- Audit log -------------------------------------------------------------------


def test_audit_endpoint_lists_newest_first():
    client.post("/api/integrations/gmail/test")
    client.post("/api/integrations/telegram/test")
    audit = client.get("/api/integrations/audit?limit=5").json()["audit"]
    assert audit, "audit log must not be empty after test calls"
    assert audit[0]["platform"] == "telegram"
    assert audit[0]["action"] == "test"
    assert audit[0]["status"] in ("not_configured", "reachable", "unreachable")
    assert audit[0]["created_at"]
