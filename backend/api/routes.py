"""API routes — Phase 1."""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field

from core.config import settings
from services.memory_service import add_memory, delete_memory, list_memories
from services.ollama_client import chat_with_ollama

router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class ChatResponse(BaseModel):
    reply: str
    source: str  # "ollama" or "echo-stub"


class MemoryRequest(BaseModel):
    category: str = "personal"
    content: str = Field(min_length=1, max_length=10000)
    source: str | None = None


@router.get("/status")
def status() -> dict:
    return {
        "app": "digital-you",
        "version": "0.1.0",
        "phase": "1",
        "ollama_url": settings.ollama_url,
        "ollama_model": settings.ollama_model,
        "ollama_reachable": chat_with_ollama("ping", timeout=2.0) is not None,
    }


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    reply = chat_with_ollama(req.message)
    if reply:
        return ChatResponse(reply=reply, source="ollama")
    # Phase 1 stub — labelled honestly, never presented as a real AI answer.
    return ChatResponse(
        reply=f"[Phase 1 echo — Ollama not running yet] You said: {req.message}",
        source="echo-stub",
    )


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
