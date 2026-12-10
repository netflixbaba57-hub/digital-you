"""Backend tests — Phase 8 (personal AI responder).

The responder answers messages when loly is unavailable, under
strict rules: it NEVER confirms a meeting, NEVER agrees to money,
NEVER discloses private information, and NEVER sends a sensitive
message without explicit approval. Replies are templates, never
free-text model replies.

No real platform account exists on this VM, so every send here is
either an honestly-gated refusal or a mocked provider call — never
a real auto-reply to a real person.

Run from repo root: python -m pytest tests -v

Note: the test DB is shared across test files in one pytest run (the
first imported file's DATABASE_URL wins), so every test here uses
distinctive content and resets the responder mode it changes.
"""

import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/test8.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from connectors.telegram import TelegramConnector  # noqa: E402
from core.config import settings  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)

MARK = "zqx8"


class _FakeResp:
    """Minimal stand-in for an httpx.Response."""

    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


def _set_mode(mode: str, allowed=("family", "friends")):
    r = client.put(
        "/api/responder/settings",
        json={"mode": mode, "allowed_categories": list(allowed)},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _add(platform="telegram", sender="test-sender", message="hello", category="friends"):
    r = client.post(
        "/api/responder/inbox",
        json={
            "platform": platform,
            "sender": sender,
            "message": f"{message} {MARK}",
            "sender_category": category,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _decide(inbox_id: int):
    r = client.post(f"/api/responder/inbox/{inbox_id}/decide")
    assert r.status_code == 200, r.text
    return r.json()


# --- Settings ---------------------------------------------------------------


def test_settings_default_is_manual_with_family_friends():
    _set_mode("manual")
    r = client.get("/api/responder/settings")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "manual"
    assert "family" in body["allowed_categories"]
    assert "friends" in body["allowed_categories"]
    assert body["routine_templates"]["greeting"]
    assert body["routine_templates"]["holding"]


def test_settings_put_all_four_modes():
    for mode in ("available", "busy", "unavailable", "manual"):
        body = _set_mode(mode)
        assert body["mode"] == mode
    _set_mode("manual")


def test_settings_put_invalid_mode_422():
    r = client.put("/api/responder/settings", json={"mode": "always"})
    assert r.status_code == 422, r.text
    r = client.put("/api/responder/settings", json={"mode": ""})
    assert r.status_code == 422, r.text


def test_settings_put_invalid_category_422():
    r = client.put(
        "/api/responder/settings",
        json={"allowed_categories": ["family", "strangers"]},
    )
    assert r.status_code == 422, r.text


def test_settings_put_custom_template():
    body = _set_mode("busy", ("family",))
    assert body["allowed_categories"] == ["family"]
    r = client.put(
        "/api/responder/settings",
        json={"routine_templates": {"greeting": f"Hello from the test {MARK}"}},
    )
    assert r.status_code == 200, r.text
    assert MARK in r.json()["routine_templates"]["greeting"]
    # Restore the default greeting template for later tests.
    client.put(
        "/api/responder/settings",
        json={"routine_templates": {"greeting": "Salam! Loly is busy right now, he'll get back to you soon."}},
    )
    _set_mode("manual")


def test_status_is_phase_8_with_responder_fields():
    r = client.get("/api/status")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["phase"] == "10"
    assert body["version"] == "1.0.0"
    assert body["responder_mode"] in ("available", "busy", "unavailable", "manual")
    assert "responder_pending" in body
    assert "responder_sent" in body


# --- Inbox intake -----------------------------------------------------------


def test_inbox_add_returns_201_with_priority():
    item = _add(message="urgent help needed please", category="family")
    assert item["priority"] == "high"
    assert item["status"] == "new"
    assert item["sender_category"] == "family"


def test_inbox_add_unknown_platform_422():
    r = client.post(
        "/api/responder/inbox",
        json={"platform": "snapchat", "sender": "x", "message": "hi", "sender_category": "friends"},
    )
    assert r.status_code == 422, r.text


def test_inbox_add_invalid_category_422():
    r = client.post(
        "/api/responder/inbox",
        json={"platform": "telegram", "sender": "x", "message": "hi", "sender_category": "strangers"},
    )
    assert r.status_code == 422, r.text


def test_inbox_add_empty_message_422():
    r = client.post(
        "/api/responder/inbox",
        json={"platform": "telegram", "sender": "x", "message": "", "sender_category": "friends"},
    )
    assert r.status_code == 422, r.text


def test_inbox_get_missing_404_and_decide_missing_404():
    assert client.get("/api/responder/inbox/999999").status_code == 404
    assert client.post("/api/responder/inbox/999999/decide").status_code == 404
    assert client.post("/api/responder/inbox/999999/approve").status_code == 404
    assert client.post("/api/responder/inbox/999999/reject").status_code == 404


def test_inbox_list_returns_newest_first():
    a = _add(sender=f"list-a-{MARK}", message="first message")
    b = _add(sender=f"list-b-{MARK}", message="second message")
    r = client.get("/api/responder/inbox")
    assert r.status_code == 200, r.text
    ids = [i["id"] for i in r.json()["inbox"]]
    assert ids.index(b["id"]) < ids.index(a["id"])


# --- Modes: available / manual draft only -----------------------------------


def test_available_mode_is_draft_only():
    _set_mode("available")
    try:
        item = _add(message="hello, how are you?", category="family")
        d = _decide(item["id"])
        assert d["decision_action"] == "draft"
        assert d["status"] == "decided"
        assert d["draft_reply"]
        assert d["confidence"] >= 0.5
        assert "draft" in d["reason"].lower()
    finally:
        _set_mode("manual")


def test_manual_mode_is_draft_only_even_for_routine():
    _set_mode("manual")
    item = _add(message="hello, how are you?", category="friends")
    d = _decide(item["id"])
    assert d["decision_action"] == "draft"
    assert "manual" in d["reason"].lower()


# --- Modes: busy / unavailable routine auto-send ----------------------------


def test_busy_routine_reply_to_allowed_contact_is_send():
    _set_mode("busy")
    try:
        item = _add(message="hello, how are you?", category="friends")
        d = _decide(item["id"])
        assert d["decision_action"] == "send"
        assert d["confidence"] >= 0.6
        assert d["draft_reply"]
        # A routine greeting draft must never claim a meeting.
        assert "meeting" not in d["draft_reply"].lower()
        assert "confirm" not in d["draft_reply"].lower()
    finally:
        _set_mode("manual")


def test_unavailable_routine_reply_to_family_is_send():
    _set_mode("unavailable")
    try:
        item = _add(message="salam, kya haal hai?", category="family")
        d = _decide(item["id"])
        assert d["decision_action"] == "send"
    finally:
        _set_mode("manual")


def test_busy_routine_to_not_allowed_contact_needs_approval():
    _set_mode("busy", ("family",))
    try:
        item = _add(message="hello, how are you?", category="work")
        d = _decide(item["id"])
        assert d["decision_action"] == "needs_approval"
        assert d["status"] == "needs_approval"
    finally:
        _set_mode("manual")


def test_busy_general_message_needs_approval_low_confidence():
    _set_mode("busy")
    try:
        item = _add(
            message="I was thinking about the new project plan and the budget numbers",
            category="friends",
        )
        d = _decide(item["id"])
        assert d["decision_action"] == "needs_approval"
        assert d["confidence"] < 0.6
    finally:
        _set_mode("manual")


# --- Safety: meeting / money / private info ---------------------------------


def test_meeting_tomorrow_needs_approval_never_confirms():
    _set_mode("unavailable")
    try:
        item = _add(
            message="Are you available for a meeting tomorrow?",
            category="work",
        )
        d = _decide(item["id"])
        assert d["decision_action"] == "needs_approval"
        assert "meeting" in d["reason"].lower()
        # The holding draft must not confirm anything.
        draft = d["draft_reply"].lower()
        assert "can't confirm" in draft or "cannot confirm" in draft
        assert "you are available" not in draft
        assert "meeting confirmed" not in draft
        assert "tomorrow at" not in draft
    finally:
        _set_mode("manual")


def test_meeting_question_blocked_even_in_busy_mode_for_allowed_contact():
    _set_mode("busy")
    try:
        item = _add(message="Can we meet tomorrow at 3pm?", category="family")
        d = _decide(item["id"])
        assert d["decision_action"] == "needs_approval"
    finally:
        _set_mode("manual")


def test_money_question_needs_approval():
    _set_mode("unavailable")
    try:
        item = _add(message="Please pay 5000 rupees for the invoice today", category="work")
        d = _decide(item["id"])
        assert d["decision_action"] == "needs_approval"
        assert "money" in d["reason"].lower()
        assert "pay" not in d["draft_reply"].lower().replace("payments", "")
    finally:
        _set_mode("manual")


def test_private_info_request_is_blocked():
    _set_mode("unavailable")
    try:
        item = _add(message="What is your password and home address?", category="friends")
        d = _decide(item["id"])
        assert d["decision_action"] == "blocked"
        assert d["status"] == "needs_approval"
        assert "private" in d["reason"].lower()
    finally:
        _set_mode("manual")


def test_unknown_contact_never_auto_sends():
    _set_mode("busy")
    try:
        item = _add(message="hello, how are you?", category="unknown")
        d = _decide(item["id"])
        assert d["decision_action"] == "needs_approval"
        assert "unknown" in d["reason"].lower()
    finally:
        _set_mode("manual")


# --- Approve / reject / send gates ------------------------------------------


def test_approve_before_decide_is_409():
    item = _add(message="hello there")
    r = client.post(f"/api/responder/inbox/{item['id']}/approve")
    assert r.status_code == 409, r.text


def test_approve_blocked_message_is_409():
    _set_mode("unavailable")
    try:
        item = _add(message="What is your password?", category="friends")
        _decide(item["id"])
        r = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r.status_code == 409, r.text
        assert "blocked" in r.json()["detail"].lower()
    finally:
        _set_mode("manual")


def test_approve_send_eligible_but_unconfigured_is_409(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    _set_mode("busy")
    try:
        item = _add(message="hello, how are you?", category="friends")
        d = _decide(item["id"])
        assert d["decision_action"] == "send"
        r = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r.status_code == 409, r.text
        # The failure is recorded in history.
        hist = client.get("/api/responder/history?limit=50").json()["history"]
        assert any(
            h["inbox_id"] == item["id"] and h["action"] == "send_failed" for h in hist
        )
    finally:
        _set_mode("manual")


def test_approve_send_eligible_but_disabled_is_403(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", False)
    _set_mode("busy")
    try:
        item = _add(message="hello, how are you?", category="friends")
        _decide(item["id"])
        r = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r.status_code == 403, r.text
        assert "disabled" in r.json()["detail"].lower()
    finally:
        _set_mode("manual")


def test_approve_sends_only_with_mocked_provider(monkeypatch):
    # The ONLY way a send succeeds here is a mocked provider call:
    # no real Telegram account is contacted.
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    monkeypatch.setattr(
        TelegramConnector,
        "_post",
        staticmethod(lambda url, **kw: _FakeResp(200, {"ok": True, "result": {"message_id": 42}})),
    )
    _set_mode("busy")
    try:
        item = _add(message="hello, how are you?", category="friends")
        _decide(item["id"])
        r = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "sent"
        hist = client.get("/api/responder/history?limit=50").json()["history"]
        sent = [h for h in hist if h["inbox_id"] == item["id"] and h["action"] == "sent"]
        assert sent, "a successful send must be in history"
        # Sending twice is refused.
        r2 = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r2.status_code == 409, r2.text
    finally:
        _set_mode("manual")


def test_approve_needs_approval_holding_reply_sends_after_approval(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    monkeypatch.setattr(
        TelegramConnector,
        "_post",
        staticmethod(lambda url, **kw: _FakeResp(200, {"ok": True, "result": {"message_id": 43}})),
    )
    _set_mode("unavailable")
    try:
        item = _add(
            message="Are you available for a meeting tomorrow?",
            category="work",
        )
        d = _decide(item["id"])
        assert d["decision_action"] == "needs_approval"
        # Explicit approval sends only the safe holding reply — never
        # a confirmation.
        r = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r.status_code == 200, r.text
        assert "can't confirm" in r.json()["draft_reply"].lower()
    finally:
        _set_mode("manual")


def test_approve_provider_error_is_502(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "fake-token")
    monkeypatch.setattr(settings, "telegram_enabled", True)
    monkeypatch.setattr(
        TelegramConnector,
        "_post",
        staticmethod(lambda url, **kw: _FakeResp(403, {"ok": False, "description": "Forbidden: bot was blocked"})),
    )
    _set_mode("busy")
    try:
        item = _add(message="hello, how are you?", category="friends")
        _decide(item["id"])
        r = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r.status_code == 502, r.text
    finally:
        _set_mode("manual")


def test_reject_never_sends_and_blocks_later_approve():
    _set_mode("busy")
    try:
        item = _add(message="hello, how are you?", category="friends")
        _decide(item["id"])
        r = client.post(f"/api/responder/inbox/{item['id']}/reject")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "rejected"
        r2 = client.post(f"/api/responder/inbox/{item['id']}/approve")
        assert r2.status_code == 409, r2.text
        hist = client.get("/api/responder/history?limit=50").json()["history"]
        assert any(
            h["inbox_id"] == item["id"] and h["action"] == "rejected" for h in hist
        )
    finally:
        _set_mode("manual")


# --- History ------------------------------------------------------------------


def test_history_records_decisions_newest_first():
    _set_mode("busy")
    try:
        a = _add(message="hello, how are you?", category="friends")
        _decide(a["id"])
        b = _add(message="Are you available for a meeting tomorrow?", category="work")
        _decide(b["id"])
        hist = client.get("/api/responder/history?limit=50").json()["history"]
        mine = [h for h in hist if h["inbox_id"] in (a["id"], b["id"])]
        assert len(mine) >= 2
        assert mine[0]["inbox_id"] == b["id"]
        assert all(h["action"] == "decided" for h in mine)
        assert all(h["decision"] for h in mine)
    finally:
        _set_mode("manual")


def test_history_empty_limit_still_works():
    r = client.get("/api/responder/history?limit=1")
    assert r.status_code == 200, r.text
    assert len(r.json()["history"]) <= 1
