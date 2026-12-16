"""Base connector interface — Phase 7.

Every platform connector answers the same questions, honestly:
  * ``is_configured()`` — are the credentials this platform needs present?
  * ``sending_enabled()`` — is the explicit opt-in send flag on?
  * ``status()`` — a public status dict (never includes a token/secret).
  * ``test_connection()`` — a dry-run connectivity check. It never sends
    a message; when unconfigured it says so instead of failing.
  * ``send_message()`` — gated: refuses unless the platform is
    configured AND sending is enabled. The API route adds the second
    gate (an explicit ``approved: true`` in the request). Subclasses
    implement only the live HTTP call in ``_send_live`` / ``_test_live``.

All live calls use short timeouts and return an honest
``reachable: False`` / ``sent: False`` with a reason instead of raising,
so the backend never crashes because a platform is down.
"""

from __future__ import annotations

import httpx


class ConnectorError(Exception):
    """Raised (and caught at the route) when a live call fails honestly."""


class BaseConnector:
    """One communication platform. Subclasses fill in the details."""

    platform: str = ""
    display_name: str = ""
    api_name: str = ""
    description: str = ""
    setup_url: str = ""
    # What the official API can do for this app, and what it cannot.
    can_do: list[str] = []
    cannot_do: list[str] = []
    # Env var names the user must set (shown in status, never the values).
    requires: list[str] = []

    # --- configuration -----------------------------------------------------

    def is_configured(self) -> bool:
        """True when the credentials this platform needs are present."""
        raise NotImplementedError

    def sending_enabled(self) -> bool:
        """True only when the explicit opt-in send flag is on in config."""
        raise NotImplementedError

    # --- public status ------------------------------------------------------

    def status(self) -> dict:
        """Honest status dict for the app. Contains no secrets."""
        return {
            "platform": self.platform,
            "display_name": self.display_name,
            "api_name": self.api_name,
            "description": self.description,
            "setup_url": self.setup_url,
            "configured": self.is_configured(),
            "sending_enabled": self.sending_enabled(),
            "can_do": list(self.can_do),
            "cannot_do": list(self.cannot_do),
            "requires": list(self.requires),
        }

    # --- dry-run connectivity check (never sends) --------------------------

    def test_connection(self) -> dict:
        """Dry-run check: no message is sent, nothing is changed.

        Unconfigured -> ``status: "not_configured"`` with a setup hint.
        Configured -> a real (short-timeout) call to the provider's
        read-only endpoint; ``reachable`` says whether it answered.
        """
        if not self.is_configured():
            return {
                "platform": self.platform,
                "configured": False,
                "reachable": False,
                "status": "not_configured",
                "message": (
                    f"{self.display_name} is not configured yet. "
                    f"Set {', '.join(self.requires)} in backend/.env — "
                    f"see {self.setup_url} — then restart the backend."
                ),
            }
        try:
            return self._test_live()
        except Exception as exc:  # never crash the route on a provider error
            return {
                "platform": self.platform,
                "configured": True,
                "reachable": False,
                "status": "unreachable",
                "message": f"Could not reach {self.display_name}: {exc}",
            }

    def _test_live(self) -> dict:
        raise NotImplementedError

    # --- sending (double-gated) --------------------------------------------

    def send_message(self, recipient: str, message: str, **kwargs) -> dict:
        """Send one message. Refuses unless the platform is configured
        AND sending is explicitly enabled in config. The API route adds
        the explicit per-request approval gate on top of this."""
        if not self.is_configured():
            return {
                "platform": self.platform,
                "sent": False,
                "status": "not_configured",
                "message": f"{self.display_name} is not configured — set it up first (see docs/PHASE-7.md).",
            }
        if not self.sending_enabled():
            return {
                "platform": self.platform,
                "sent": False,
                "status": "sending_disabled",
                "message": (
                    f"Sending is disabled for {self.display_name}. "
                    "Sending is draft-only by default; enable it explicitly "
                    "in backend/.env and approve each send (Phase 8)."
                ),
            }
        if not recipient or not recipient.strip():
            return {
                "platform": self.platform,
                "sent": False,
                "status": "invalid_recipient",
                "message": "A recipient is required.",
            }
        if not message or not message.strip():
            return {
                "platform": self.platform,
                "sent": False,
                "status": "invalid_message",
                "message": "A message is required.",
            }
        try:
            return self._send_live(recipient.strip(), message, **kwargs)
        except Exception as exc:
            return {
                "platform": self.platform,
                "sent": False,
                "status": "provider_error",
                "message": f"{self.display_name} send failed: {exc}",
            }

    def _send_live(self, recipient: str, message: str, **kwargs) -> dict:
        raise NotImplementedError

    # --- small HTTP helpers (short timeouts, honest errors) ----------------

    _client: httpx.Client | None = None

    @classmethod
    def _http(cls) -> httpx.Client:
        # Shared keep-alive client for provider calls.
        if BaseConnector._client is None:
            BaseConnector._client = httpx.Client(
                limits=httpx.Limits(max_keepalive_connections=10,
                                    keepalive_expiry=60))
        return BaseConnector._client

    @staticmethod
    def _get(url: str, **kwargs) -> httpx.Response:
        return BaseConnector._http().get(url, timeout=kwargs.pop("timeout", 8.0), **kwargs)

    @staticmethod
    def _post(url: str, **kwargs) -> httpx.Response:
        return BaseConnector._http().post(url, timeout=kwargs.pop("timeout", 10.0), **kwargs)

    @staticmethod
    def _provider_error(resp: httpx.Response, what: str) -> dict:
        """Honest failure dict for a non-2xx provider response."""
        try:
            detail = resp.json()
        except Exception:
            detail = resp.text[:200]
        return {
            "sent": False,
            "status": "provider_error",
            "message": f"{what} failed (HTTP {resp.status_code}): {detail}",
        }
