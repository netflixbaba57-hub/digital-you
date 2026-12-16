"""Digital You backend — Phase 11 (final deployment).

Features from Phases 1–10; Phase 11 adds only the deployment pack
(scripts + docs + healthcheck), no new endpoints.

FastAPI app: /health, /api/status, /api/chat, /api/memory, /api/voice/*,
/api/personality/*, /api/videos/*, /api/integrations/*, /api/responder/*,
/api/tasks/*, /api/documents/*, /api/security/*, /api/backup/*,
/api/data/erase. Chat talks to a local Ollama server when one is
reachable; when it is not, the brain returns a clearly-labelled local
fallback reply — never a fake AI answer. Voice (Phase 3) is local
Whisper STT / Piper TTS; both fail soft with a clear message when the
tool or model is not installed. Memory is SQLite + local hashing
embeddings in Phase 5 (PostgreSQL + pgvector is the later scale-up).
Personality (Phase 4) learns the user's writing style from his own
samples, stored locally only — the AI never claims to be literally
the user and never commits to anything. Samples are encrypted at
rest from Phase 10 (Fernet; see services/security.py).
Video learning (Phase 6): the phone uploads videos it owns; ffmpeg
extracts audio, local Whisper transcribes, Ollama (or an honestly-
labelled extractive summary) summarises, and the result is indexed
in memory as 'educational'.
Communication integrations (Phase 7): official APIs only — WhatsApp
Business Cloud, Telegram Bot, Gmail OAuth, Messenger Platform,
Instagram Messaging — draft-only by default, sending double-gated
(explicit approval + *_ENABLED). No paid APIs, no external API keys,
no secrets in code.
Personal AI responder (Phase 8): four modes, template replies only,
never confirms a meeting or a payment, never discloses private info;
sending is double-gated via Phase 7 and needs an explicit approval.
Advanced intelligence (Phase 9): multi-step tasks, follow-ups,
multilingual replies, documents, scheduling, ranked notifications —
ranking only, no push daemon.
Security & optimisation (Phase 10): encryption at rest (Fernet) for
sensitive fields, encrypted token storage, security headers, request
size limits, per-IP rate limiting on the sensitive endpoints, TTL
caching for frequent reads, local backup export / import, and a
confirmed erase-all-data endpoint. Video processing stays
synchronous-but-bounded (no Celery / background jobs yet — documented
in docs/PHASE-10.md, not claimed).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from api.routes import router
from core.config import settings
from database.db import init_db
from services.auth_users import current_user_id, user_for_token
from services.security import rate_limiter

APP_VERSION = "1.4.2"
APP_PHASE = "11"

# Endpoints where abuse matters (brain, backup, erase, security):
# rate-limited per client IP. Ordinary reads (memory list, videos,
# status) are not throttled — the phone polls them often.
RATE_LIMITED_PREFIXES = ("/api/security/", "/api/chat", "/api/backup/", "/api/data/",
                         "/api/auth/login", "/api/auth/register")


class SecurityMiddleware(BaseHTTPMiddleware):
    """Security headers on every response, a request-size cap, and
    per-IP rate limiting on the sensitive endpoints.

    Headers: no MIME sniffing, no framing, no referrer leakage, and
    ``no-store`` on API responses (the phone must not cache personal
    data in a shared cache). This is a LAN service, not a public
    server — the headers are defence in depth, not a substitute for
    keeping it behind the home network.
    """

    async def dispatch(self, request: Request, call_next):
        # Request-size cap (413 before the body is read in full).
        length = request.headers.get("content-length")
        if length is not None:
            try:
                if int(length) > settings.max_request_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "detail": f"request too large (max {settings.max_request_bytes} bytes)"
                        },
                    )
            except ValueError:
                pass
        # Rate limiting on the sensitive endpoints only.
        path = request.url.path
        if any(path == p.rstrip("/") or path.startswith(p) for p in RATE_LIMITED_PREFIXES):
            client_ip = request.client.host if request.client else "unknown"
            if not rate_limiter.allow(client_ip):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "rate limit exceeded — slow down and try again in a minute"},
                )
        # Multi-user auth: resolve Bearer token -> current user for this
        # request; data services scope queries to that user. Invalid token
        # is always 401. With AUTH_REQUIRED, data endpoints need a login.
        public = path in ("/health", "/docs", "/openapi.json") or path.startswith("/api/auth/")
        auth_header = request.headers.get("authorization", "")
        token = auth_header[7:] if auth_header.lower().startswith("bearer ") else ""
        user = user_for_token(token) if token else None
        if token and user is None:
            return JSONResponse(status_code=401, content={"detail": "Session expired. Please log in again."})
        if settings.auth_required and path.startswith("/api/") and not public and user is None:
            return JSONResponse(status_code=401, content={"detail": "Login required"})
        reset = current_user_id.set(user["id"] if user else 0)
        try:
            response = await call_next(request)
        finally:
            current_user_id.reset(reset)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Path(settings.storage_dir).mkdir(parents=True, exist_ok=True)
    init_db()
    # Warm the 100k-corpus search index in background so the first
    # chat is not slow (index build ~5s at 100k rows).
    import threading
    from services.memory_service import warm_index
    threading.Thread(target=lambda: warm_index(), daemon=True).start()
    # Warm Whisper + Piper so first mic tap is fast.
    from services.voice import preload_voice_models
    threading.Thread(target=preload_voice_models, daemon=True).start()
    # Warm the Ollama model into RAM so first chat has fast first token.
    from services.ollama_client import default_client
    threading.Thread(target=default_client.warm_up, daemon=True).start()
    # Preload dictionary seed + curated words and linked-app tables so
    # the first dictionary / integrations tap has no cold-start delay.
    def _preload():
        try:
            from services import dictionary as _dict
            _dict._seed()
            from services import linked as _linked
            _linked._ensure_tables()
        except Exception:
            pass
    threading.Thread(target=_preload, daemon=True).start()
    yield


app = FastAPI(title="Digital You", version=APP_VERSION, description="Local-first personal AI backend (Phase 11 — final deployment).", lifespan=lifespan)

# LAN access: the phone app connects over the local network.
# This is a local-network service, not a public server — keep it behind your home LAN.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityMiddleware)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "app": "digital-you", "version": APP_VERSION}


app.include_router(router, prefix="/api")


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=False)
