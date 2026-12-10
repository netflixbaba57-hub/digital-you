"""API routes — Phase 2.

POST /api/chat -> {reply, source, model, intent, tool, confidence}
  source: "ollama" (local model answered) or "fallback" (Ollama down —
  a clearly-labelled local reply, never a fake model answer).
GET  /api/models -> {reachable, models, model} (Ollama model list)
GET  /api/status -> app/phase/model/reachability
GET/POST/DELETE /api/memory -> unchanged from Phase 1.
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field

from core.config import settings
from services.brain import answer
from services.memory_service import add_memory, delete_memory, list_memories
from services.ollama_client import default_client

router = APIRouter()


class HistoryTurn(BaseModel):
    role: str = "user"
    content: str = ""


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[HistoryTurn] | None = None


class ChatResponse(BaseModel):
    reply: str
    source: str  # "ollama" or "fallback"
    model: str
    intent: str
    tool: str | None = None
    confidence: float


class MemoryRequest(BaseModel):
    category: str = "personal"
    content: str = Field(min_length=1, max_length=10000)
    source: str | None = None


@router.get("/status")
def status() -> dict:
    return {
        "app": "digital-you",
        "version": "0.2.0",
        "phase": "2",
        "ollama_url": settings.ollama_url,
        "ollama_model": settings.ollama_model,
        "ollama_reachable": default_client.is_reachable(),
        "brain_max_history": settings.brain_max_history,
        "chat_timeout_seconds": settings.chat_timeout_seconds,
    }


@router.get("/models")
def models() -> dict:
    reachable = default_client.is_reachable()
    return {
        "reachable": reachable,
        "models": default_client.list_models() if reachable else [],
        "model": settings.ollama_model,
    }


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    history = (
        [{"role": t.role, "content": t.content} for t in req.history] if req.history else None
    )
    return ChatResponse(**answer(req.message, history=history))


@router.get("/memory")
def get_memory(category: str | None = None) -> dict:
    return {"memories": list_memories(category)}


@router.post("/memory", status_code=201)
def post_memory(req: MemoryRequest) -> dict:
    return add_memory(req.category, req.content, req.source)


@router.delete("/memory/{memory_id}")
def remove_memory(memory_id: int) -> dict:
    if not delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="memory not found")
    return {"deleted": memory_id}
