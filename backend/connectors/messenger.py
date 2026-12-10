"""Facebook Messenger connector — Phase 7.

Official Messenger Platform (Meta Graph API). Works with a Facebook
Page: the bot replies to people who message the Page. A personal
Facebook profile cannot be automated — there is no supported API for
personal Messenger chats, and this module does not try.
"""

from __future__ import annotations

from connectors.base import BaseConnector
from core.config import settings


class MessengerConnector(BaseConnector):
    platform = "messenger"
    display_name = "Facebook Messenger"
    api_name = "Messenger Platform"
    description = (
        "Official Messenger Platform. Replies to people who message "
        "your Facebook Page; personal profiles cannot be automated."
    )
    setup_url = "https://developers.facebook.com/docs/messenger-platform"
    can_do = [
        "Reply to people who message your Facebook Page.",
        "Send text replies inside the 24-hour messaging window.",
        "Receive Page messages via webhook (Phase 8).",
    ]
    cannot_do = [
        "Automate a personal Facebook / Messenger account.",
        "Read personal Messenger chats.",
        "Message people who never messaged the Page.",
    ]
    requires = ["FACEBOOK_PAGE_ACCESS_TOKEN", "FACEBOOK_PAGE_ID"]

    def is_configured(self) -> bool:
        return bool(settings.facebook_page_access_token and settings.facebook_page_id)

    def sending_enabled(self) -> bool:
        return bool(settings.messenger_enabled)

    def _graph_url(self, path: str) -> str:
        return f"https://graph.facebook.com/{settings.facebook_api_version}/{path}"

    def _test_live(self) -> dict:
        resp = self._get(
            self._graph_url(settings.facebook_page_id),
            params={
                "fields": "name",
                "access_token": settings.facebook_page_access_token,
            },
        )
        if resp.status_code == 200:
            return {
                "platform": self.platform,
                "configured": True,
                "reachable": True,
                "status": "reachable",
                "message": f"Facebook Page reachable: {resp.json().get('name', '')}",
            }
        return {
            "platform": self.platform,
            "configured": True,
            "reachable": False,
            "status": "unreachable",
            "message": f"Messenger API answered HTTP {resp.status_code}: {resp.text[:200]}",
        }

    def _send_live(self, recipient: str, message: str, **kwargs) -> dict:
        resp = self._post(
            self._graph_url("me/messages"),
            params={"access_token": settings.facebook_page_access_token},
            json={"recipient": {"id": recipient}, "message": {"text": message}},
        )
        if resp.status_code == 200:
            return {
                "platform": self.platform,
                "sent": True,
                "status": "sent",
                "message": "Message sent via Messenger Platform.",
                "provider_id": resp.json().get("message_id"),
            }
        return self._provider_error(resp, "Messenger send")
