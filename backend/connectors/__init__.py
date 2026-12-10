"""Communication connectors — Phase 7 (official APIs only).

One module per platform, all sharing the base interface in
``connectors/base.py``. Nothing here automates a personal account:
WhatsApp is the official Business Cloud API, Facebook is the Messenger
Platform, Instagram is the official Messaging API, Telegram is the Bot
API, and Gmail is the Gmail API with OAuth. Every platform needs the
user's own developer registration, permissions and approval — see
``docs/PHASE-7.md``. No token or secret is ever stored in code; all
credentials come from env / ``.env`` (see ``backend/.env.example``).

Sending is DISABLED by default on every platform. A message is only
sent when BOTH are true: the platform's ``*_ENABLED`` flag is true in
config AND the send request carries an explicit ``approved: true``.
The mobile app in Phase 7 is draft-only; real sending belongs to the
Phase 8 responder, which adds availability rules and approval flows.
"""

from __future__ import annotations

from connectors.base import BaseConnector
from connectors.gmail import GmailConnector
from connectors.instagram import InstagramConnector
from connectors.messenger import MessengerConnector
from connectors.telegram import TelegramConnector
from connectors.whatsapp import WhatsAppConnector

# Order shown in the app: WhatsApp, Telegram, Gmail, Messenger, Instagram.
PLATFORM_IDS: list[str] = ["whatsapp", "telegram", "gmail", "messenger", "instagram"]

_CONNECTORS: dict[str, type[BaseConnector]] = {
    "whatsapp": WhatsAppConnector,
    "telegram": TelegramConnector,
    "gmail": GmailConnector,
    "messenger": MessengerConnector,
    "instagram": InstagramConnector,
}


def get_connector(platform: str) -> BaseConnector | None:
    """One connector instance for ``platform`` (id from PLATFORM_IDS),
    or None for an unknown platform id."""
    cls = _CONNECTORS.get(platform)
    return cls() if cls is not None else None


def list_connectors() -> list[BaseConnector]:
    """All connectors, in display order."""
    return [get_connector(pid) for pid in PLATFORM_IDS]  # type: ignore[list-item]


def list_statuses() -> list[dict]:
    """Honest status dict for every platform (no secrets included)."""
    return [c.status() for c in list_connectors()]
