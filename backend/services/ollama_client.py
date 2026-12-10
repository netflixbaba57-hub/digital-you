"""Ollama client — Phase 1 pluggable stub.

If a local Ollama server is reachable, chat goes to it (Phase 2 makes this the
real brain). If not, the caller gets None and the API returns a labelled echo
stub instead of pretending to be an AI. No external API, no key.
"""

from __future__ import annotations

import httpx

from core.config import settings


def chat_with_ollama(message: str, timeout: float = 30.0) -> str | None:
    """Return Ollama's reply, or None when Ollama is not reachable / errors."""
    try:
        resp = httpx.post(
            f"{settings.ollama_url.rstrip('/')}/api/generate",
            json={"model": settings.ollama_model, "prompt": message, "stream": False},
            timeout=timeout,
        )
        resp.raise_for_status()
        return str(resp.json().get("response", "")).strip() or None
    except Exception:
        return None
