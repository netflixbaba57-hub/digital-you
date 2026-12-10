"""Gmail connector — Phase 7.

Official Gmail API with OAuth 2.0. This reads / sends *your own*
Gmail mailbox, but only after you create a Google Cloud project,
enable the Gmail API, create OAuth credentials and grant access —
Google's consent screen and scopes decide what is allowed. Tokens
live in ``.env`` only, never in code or the repo.
"""

from __future__ import annotations

import base64

from connectors.base import BaseConnector
from core.config import settings


class GmailConnector(BaseConnector):
    platform = "gmail"
    display_name = "Gmail"
    api_name = "Gmail API (OAuth 2.0)"
    description = (
        "Official Gmail API with OAuth. Reads and sends from your own "
        "Gmail mailbox after you grant access in a Google Cloud project."
    )
    setup_url = "https://developers.google.com/gmail/api/guides"
    can_do = [
        "List and read messages in your own mailbox (scopes permitting).",
        "Send an email from your own Gmail address.",
        "Search mail by query, label or date.",
    ]
    cannot_do = [
        "Read anyone else's mailbox.",
        "Send mail without your OAuth consent.",
        "Bypass Gmail's sending limits or spam rules.",
    ]
    requires = ["GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN"]

    def is_configured(self) -> bool:
        return bool(
            settings.gmail_client_id
            and settings.gmail_client_secret
            and settings.gmail_refresh_token
        )

    def sending_enabled(self) -> bool:
        return bool(settings.gmail_enabled)

    def _access_token(self) -> str | None:
        """Exchange the refresh token for a short-lived access token.
        Returns None when Google refuses (bad/expired refresh token)."""
        if settings.gmail_access_token:
            return settings.gmail_access_token
        resp = self._post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": settings.gmail_client_id,
                "client_secret": settings.gmail_client_secret,
                "refresh_token": settings.gmail_refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if resp.status_code == 200:
            return str(resp.json().get("access_token") or "") or None
        return None

    def _test_live(self) -> dict:
        token = self._access_token()
        if not token:
            return {
                "platform": self.platform,
                "configured": True,
                "reachable": False,
                "status": "unreachable",
                "message": (
                    "Gmail OAuth refresh failed — the refresh token may be "
                    "expired or revoked. Re-grant access in your Google "
                    "Cloud project and update GMAIL_REFRESH_TOKEN."
                ),
            }
        resp = self._get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code == 200:
            data = resp.json()
            return {
                "platform": self.platform,
                "configured": True,
                "reachable": True,
                "status": "reachable",
                "message": (
                    "Gmail reachable: "
                    f"{data.get('emailAddress', '')} "
                    f"({data.get('messagesTotal', 0)} messages)".strip()
                ),
            }
        return {
            "platform": self.platform,
            "configured": True,
            "reachable": False,
            "status": "unreachable",
            "message": f"Gmail API answered HTTP {resp.status_code}: {resp.text[:200]}",
        }

    def _send_live(self, recipient: str, message: str, **kwargs) -> dict:
        token = self._access_token()
        if not token:
            return {
                "platform": self.platform,
                "sent": False,
                "status": "provider_error",
                "message": "Gmail OAuth refresh failed — cannot send.",
            }
        subject = str(kwargs.get("subject") or "Digital You reply")
        raw = (
            f"To: {recipient}\r\n"
            f"Subject: {subject}\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n\r\n"
            f"{message}"
        )
        encoded = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")
        resp = self._post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={"raw": encoded},
        )
        if resp.status_code in (200, 201):
            return {
                "platform": self.platform,
                "sent": True,
                "status": "sent",
                "message": "Email sent via Gmail API.",
                "provider_id": resp.json().get("id"),
            }
        return self._provider_error(resp, "Gmail send")
