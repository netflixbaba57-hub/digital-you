"""Instagram connector — Phase 7.

Official Instagram Messaging API (via the Meta Graph API). Works with
a professional Instagram account linked to a Facebook Page: the bot
replies to people who DM the account. A personal Instagram account
cannot be automated — there is no supported API for personal DMs.
"""

from __future__ import annotations

from connectors.base import BaseConnector
from core.config import settings


class InstagramConnector(BaseConnector):
    platform = "instagram"
    display_name = "Instagram"
    api_name = "Instagram Messaging API"
    description = (
        "Official Instagram Messaging API. Replies to DMs sent to your "
        "professional Instagram account (linked to a Facebook Page)."
    )
    setup_url = "https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login"
    can_do = [
        "Reply to DMs sent to your professional Instagram account.",
        "Send text replies inside the messaging window.",
        "Receive Instagram DMs via webhook (Phase 8).",
    ]
    cannot_do = [
        "Automate a personal Instagram account or read personal DMs.",
        "Post, like or comment on behalf of the account.",
        "Message people who never DM'd the account.",
    ]
    requires = ["INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_ACCOUNT_ID"]

    def is_configured(self) -> bool:
        return bool(settings.instagram_access_token and settings.instagram_account_id)

    def sending_enabled(self) -> bool:
        return bool(settings.instagram_enabled)

    def _graph_url(self, path: str) -> str:
        return f"https://graph.facebook.com/{settings.facebook_api_version}/{path}"

    def _test_live(self) -> dict:
        resp = self._get(
            self._graph_url(settings.instagram_account_id),
            params={
                "fields": "username,name",
                "access_token": settings.instagram_access_token,
            },
        )
        if resp.status_code == 200:
            data = resp.json()
            return {
                "platform": self.platform,
                "configured": True,
                "reachable": True,
                "status": "reachable",
                "message": f"Instagram account reachable: @{data.get('username', '')}",
            }
        return {
            "platform": self.platform,
            "configured": True,
            "reachable": False,
            "status": "unreachable",
            "message": f"Instagram API answered HTTP {resp.status_code}: {resp.text[:200]}",
        }

    def _send_live(self, recipient: str, message: str, **kwargs) -> dict:
        # Instagram DMs are sent through the same /me/messages endpoint
        # as Messenger, authenticated as the Instagram account.
        resp = self._post(
            self._graph_url("me/messages"),
            params={"access_token": settings.instagram_access_token},
            json={"recipient": {"id": recipient}, "message": {"text": message}},
        )
        if resp.status_code == 200:
            return {
                "platform": self.platform,
                "sent": True,
                "status": "sent",
                "message": "Message sent via Instagram Messaging API.",
                "provider_id": resp.json().get("message_id"),
            }
        return self._provider_error(resp, "Instagram send")
