"""Digital You backend — Phase 8.

FastAPI app: /health, /api/status, /api/chat, /api/memory, /api/voice/*,
/api/personality/*, /api/videos/*, /api/integrations/*.
Chat talks to a local Ollama server when one is reachable; when it is not,
the brain returns a clearly-labelled local fallback reply — never a fake AI answer.
Voice (Phase 3) is local Whisper STT / Piper TTS; both fail soft with a clear
message when the tool or model is not installed. Memory is SQLite + local
hashing embeddings in Phase 5 (PostgreSQL + pgvector is the later scale-up).
Personality (Phase 4) learns the user's writing style from his own samples, stored locally only — the AI never
claims to be literally the user and never commits to anything.
Video learning (Phase 6): the phone uploads videos it owns; ffmpeg extracts
audio, local Whisper transcribes, Ollama (or an honestly-labelled extractive
summary) summarises, and the result is indexed in memory as 'educational'.
Communication integrations (Phase 7): official APIs only — WhatsApp Business
Cloud, Telegram Bot, Gmail OAuth, Messenger Platform, Instagram Messaging —
draft-only by default, sending double-gated (explicit approval + *_ENABLED).
No paid APIs, no external API keys, no secrets in code.
Personal AI responder (Phase 9): four modes, template replies only,
never confirms a meeting or a payment, never discloses private info;
sending is double-gated (Phase 7) and needs an explicit approval.
"""

from __future__ import annotations

import os
from pathlib import Path

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import router
from core.config import settings
from database.db import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Path(settings.storage_dir).mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(title="Digital You", version="0.9.0", description="Local-first personal AI backend (Phase 9).", lifespan=lifespan)

# LAN access: the phone app connects over the local network.
# This is a local-network service, not a public server — keep it behind your home LAN.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "app": "digital-you", "version": "0.9.0"}


app.include_router(router, prefix="/api")


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=False)
