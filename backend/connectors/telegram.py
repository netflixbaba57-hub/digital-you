"""Telegram connector — Phase 7.

Official Telegram Bot API. This is the easiest first live test: a bot
created with @BotFather gives a token, no business account or app
review is needed, and the bot can only talk to users who start a chat
with it first. It is a *bot*, not your personal Telegram account —
it cannot read your personal chats.
"""

from __future__ import annotations

from connectors.base import BaseConnector
from core.config import settings


class TelegramConnector(BaseConnector):
    platform = "telegram"
    display_name = "Telegram"
    api_name = "Telegram Bot API"
    description = (
        "Official Telegram Bot API. A bot created with @BotFather; it "
        "can only message users who started a chat with it first."
    )
    setup_url = "https://core.telegram.org/bots/api"
    can_do = [
        "Send a message to a user who started a chat with your bot.",
        "Receive bot messages via webhook / polling (Phase 8).",
        "Send text, and later media, through the Bot API.",
    ]
    cannot_do = [
        "Read or send from your personal Telegram account.",
        "Message a user who never talked to the bot.",
        "Join groups or read group history without being added.",
    ]
    requires = ["TELEGRAM_BOT_TOKEN"]

    def is_configured(self) -> bool:
        return bool(settings.telegram_bot_token)

    def sending_enabled(self) -> bool:
        return bool(settings.telegram_enabled)

    def _api_url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{settings.telegram_bot_token}/{method}"

    def _test_live(self) -> dict:
        resp = self._get(self._api_url("getMe"))
        if resp.status_code == 200:
            data = resp.json().get("result", {})
            return {
                "platform": self.platform,
                "configured": True,
                "reachable": True,
                "status": "reachable",
                "message": (
                    "Telegram bot reachable: "
                    f"@{data.get('username', '')} ({data.get('first_name', '')})".strip()
                ),
            }
        return {
            "platform": self.platform,
            "configured": True,
            "reachable": False,
            "status": "unreachable",
            "message": f"Telegram API answered HTTP {resp.status_code}: {resp.text[:200]}",
        }

    def _send_live(self, recipient: str, message: str, **kwargs) -> dict:
        resp = self._post(
            self._api_url("sendMessage"),
            json={"chat_id": recipient, "text": message},
        )
        if resp.status_code == 200:
            data = resp.json().get("result", {})
            return {
                "platform": self.platform,
                "sent": True,
                "status": "sent",
                "message": "Message sent via Telegram Bot API.",
                "provider_id": str(data.get("message_id", "")),
            }
        return self._provider_error(resp, "Telegram send")
