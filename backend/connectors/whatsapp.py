"""WhatsApp connector — Phase 7.

Official WhatsApp Business Cloud API only (Meta Graph API). This is
NOT personal WhatsApp automation: there is no supported API for
automating a personal WhatsApp account, and this module does not try
— no scraping, no unofficial client, no QR-code session. A WhatsApp
Business account + Meta developer app + a verified phone number are
required; see docs/PHASE-7.md.
"""

from __future__ import annotations

from connectors.base import BaseConnector
from core.config import settings


class WhatsAppConnector(BaseConnector):
    platform = "whatsapp"
    display_name = "WhatsApp"
    api_name = "WhatsApp Business Cloud API"
    description = (
        "Official WhatsApp Business Cloud API. Business accounts only — "
        "personal WhatsApp accounts cannot be automated through any "
        "supported API."
    )
    setup_url = "https://developers.facebook.com/docs/whatsapp/cloud-api"
    can_do = [
        "Send a text message to a customer who messaged your business number first (24-hour window rules apply).",
        "Receive business-account messages via webhook (Phase 8).",
        "Use approved message templates outside the 24-hour window.",
    ]
    cannot_do = [
        "Automate a personal WhatsApp account — no supported API exists.",
        "Read your personal chats or contacts.",
        "Send bulk / unsolicited marketing without template approval.",
    ]
    requires = ["WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"]

    def is_configured(self) -> bool:
        return bool(settings.whatsapp_access_token and settings.whatsapp_phone_number_id)

    def sending_enabled(self) -> bool:
        return bool(settings.whatsapp_enabled)

    def _graph_url(self, path: str) -> str:
        return f"https://graph.facebook.com/{settings.whatsapp_api_version}/{path}"

    def _test_live(self) -> dict:
        resp = self._get(
            self._graph_url(settings.whatsapp_phone_number_id),
            params={"fields": "display_phone_number,verified_name"},
            headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
        )
        if resp.status_code == 200:
            data = resp.json()
            return {
                "platform": self.platform,
                "configured": True,
                "reachable": True,
                "status": "reachable",
                "message": (
                    "WhatsApp Business number reachable: "
                    f"{data.get('display_phone_number', '')} "
                    f"({data.get('verified_name', '')})".strip()
                ),
            }
        return {
            "platform": self.platform,
            "configured": True,
            "reachable": False,
            "status": "unreachable",
            "message": f"WhatsApp API answered HTTP {resp.status_code}: {resp.text[:200]}",
        }

    def _send_live(self, recipient: str, message: str, **kwargs) -> dict:
        resp = self._post(
            self._graph_url(f"{settings.whatsapp_phone_number_id}/messages"),
            headers={
                "Authorization": f"Bearer {settings.whatsapp_access_token}",
                "Content-Type": "application/json",
            },
            json={
                "messaging_product": "whatsapp",
                "to": recipient,
                "type": "text",
                "text": {"body": message},
            },
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            msgs = data.get("messages") or [{}]
            return {
                "platform": self.platform,
                "sent": True,
                "status": "sent",
                "message": "Message sent via WhatsApp Business Cloud API.",
                "provider_id": msgs[0].get("id"),
            }
        return self._provider_error(resp, "WhatsApp send")
