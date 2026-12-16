"""Ollama client — Phase 2 (real local-model integration).

Talks HTTP to a local Ollama server (default http://localhost:11434).
No cloud, no API key, no data leaves the machine.

Endpoints used:
  GET  /api/tags   — list pulled models (also the cheap reachability check)
  POST /api/chat   — chat completions (messages list, stream off)
  POST /api/generate — plain completion (kept for backwards compatibility)

Every method returns None / [] / False on any error instead of raising,
so the brain can fall back to a clearly-labelled local reply and the API
never crashes when Ollama is down or no model is pulled.

NOTE (2026-12-10, live verification): all requests use ``trust_env=False``.
Ollama is a local LAN service, so proxy env vars must never apply — and
httpx 0.28.1 raises ``InvalidURL("Invalid port: ':1]'")`` for EVERY request
when NO_PROXY contains bracketed IPv6 entries such as ``[::1]`` (the
default on this VM), which made ``is_reachable()`` permanently False even
with Ollama up. Cloud-facing connectors (connectors/base.py) keep the
default trust_env=True because they genuinely need the egress proxy.
"""

from __future__ import annotations

import json
import time

import httpx

from core.config import settings


class OllamaClient:
    """Thin HTTP wrapper around a local Ollama server."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.base_url = (base_url or settings.ollama_url).rstrip("/")
        self.model = model or settings.ollama_model
        self.timeout = timeout if timeout is not None else settings.chat_timeout_seconds
        self._reachable_cache: tuple[float, bool] = (0.0, False)
        # Keep-alive: chat/stream/reachability reuse one connection.
        self._http = httpx.Client(trust_env=False, limits=httpx.Limits(
            max_keepalive_connections=5, keepalive_expiry=60))

    def is_reachable(self, timeout: float = 2.0) -> bool:
        """True if Ollama answers /api/tags. Cached 5s so every chat
        does not pay a round trip before generation starts."""
        now = time.time()
        ts, ok = self._reachable_cache
        if now - ts < 5.0:
            return ok
        try:
            resp = self._http.get(f"{self.base_url}/api/tags", timeout=timeout)
            ok = resp.status_code == 200
        except Exception:
            ok = False
        self._reachable_cache = (now, ok)
        return ok

    @staticmethod
    def _options(num_predict: int | None = None) -> dict:
        # Tuned for a small local model on modest hardware: bounded
        # output, small context (faster prefill), steady temperature.
        return {"num_predict": num_predict or 512, "temperature": 0.4,
                "top_p": 0.9, "repeat_penalty": 1.1, "num_ctx": 2048}

    def warm_up(self) -> bool:
        """Preload the model into RAM (keep_alive 30m) so the first
        real question does not pay the model-load time."""
        try:
            resp = self._http.post(f"{self.base_url}/api/generate", timeout=120,
                              json={"model": self.model, "prompt": "",
                                    "stream": False, "keep_alive": "30m"})
            ok = resp.status_code == 200
            self._reachable_cache = (time.time(), ok)
            return ok
        except Exception:
            return False

    def chat_stream(self, messages: list[dict], model: str | None = None,
                    num_predict: int | None = None):
        """Yield reply tokens as Ollama generates them (first token
        fast). Yields nothing on error — caller falls back."""
        try:
            with self._http.stream(
                    "POST", f"{self.base_url}/api/chat",
                    json={"model": model or self.model, "messages": messages,
                          "stream": True, "keep_alive": "30m",
                          "options": self._options(num_predict)},
                    timeout=self.timeout) as resp:
                if resp.status_code != 200:
                    return
                for line in resp.iter_lines():
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except Exception:
                        continue
                    token = str(data.get("message", {}).get("content", ""))
                    if token:
                        yield token
                    if data.get("done"):
                        break
        except Exception:
            return

    def list_models(self) -> list[str]:
        """Names of models pulled in Ollama, e.g. ['llama3.1:8b']; [] if down."""
        try:
            resp = self._http.get(f"{self.base_url}/api/tags", timeout=5.0)
            resp.raise_for_status()
            models = resp.json().get("models", [])
            return [str(m.get("name", "")) for m in models if m.get("name")]
        except Exception:
            return []

    def chat(self, messages: list[dict], model: str | None = None, num_predict: int | None = None) -> str | None:
        """Chat completion. ``messages`` is a list of {role, content} dicts."""
        try:
            resp = self._http.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": model or self.model,
                    "messages": messages,
                    "stream": False, "keep_alive": "30m",
                    "options": self._options(num_predict),
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            content = str(resp.json().get("message", {}).get("content", "")).strip()
            return content or None
        except Exception:
            return None

    def generate(self, prompt: str, model: str | None = None) -> str | None:
        """Plain completion (kept for simple callers / Phase 1 compat)."""
        try:
            resp = self._http.post(
                f"{self.base_url}/api/generate",
                json={"model": model or self.model, "prompt": prompt, "stream": False},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            content = str(resp.json().get("response", "")).strip()
            return content or None
        except Exception:
            return None


# Module-level default client, shared by the brain and routes.
# Tests replace ``services.brain.default_client`` with a fake; routes never
# construct their own client, so a mocked brain is honoured everywhere.
default_client = OllamaClient()


def chat_with_ollama(message: str, timeout: float = 30.0) -> str | None:
    """Backwards-compatible helper: plain completion for one message."""
    client = OllamaClient(timeout=timeout)
    return client.generate(message)


def list_ollama_models() -> list[str]:
    return default_client.list_models()


def ollama_is_reachable() -> bool:
    return default_client.is_reachable()
