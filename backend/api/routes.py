"""API routes — Phase 5.

POST /api/chat -> {reply, source, model, intent, tool, confidence,
  memory_used, memory_ids} (Phase 5: the brain retrieves relevant
  stored memories semantically and says so with memory_used=true)
GET  /api/models -> {reachable, models, model} (Ollama model list)
GET  /api/status -> app/phase/model/reachability (+ voice availability)
GET  /api/memory?category=&q=&limit= -> list or semantic search
GET  /api/memory/categories -> six categories with counts
POST /api/memory -> 201 new, or 200 + duplicate:true when merged
PUT  /api/memory/{id} -> update text/category/source (re-embeds)
DELETE /api/memory/{id} -> unchanged from Phase 1.

Personality (Phase 4, local style learning — no voice clone here):
POST /api/personality/samples  -> {"text": "..."} -> stored sample + profile
GET  /api/personality/profile  -> learned style profile (or learned:false)
POST /api/personality/reset    -> {"confirm": true} deletes all samples
GET  /api/personality/style-test?prompt=... -> a reply in the learned style
  (via the brain: Ollama when reachable, labelled fallback otherwise).

POST /api/chat -> {reply, source, model, intent, tool, confidence}
  source: "ollama" (local model answered) or "fallback" (Ollama down —
  a clearly-labelled local reply, never a fake model answer).
GET  /api/models -> {reachable, models, model} (Ollama model list)
GET  /api/status -> app/phase/model/reachability (+ voice availability)
GET/POST/DELETE /api/memory -> unchanged from Phase 1.

Voice (Phase 3, local only — Whisper STT / Piper TTS, no cloud):
GET  /api/voice/status     -> honest availability flags (never crashes
                              when Whisper/Piper/models are missing)
POST /api/voice/transcribe -> multipart audio upload -> {text, language,
                              duration_seconds, segments}; 503 with a clear
                              message when STT is unavailable, 400 for an
                              empty/unsupported upload, 422 when no file.
POST /api/voice/speak      -> {"text": "..."} -> WAV audio bytes; 503
                              with a clear message when TTS is unavailable.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from core.config import settings
from services.brain import answer
from services.memory_service import (
    VALID_CATEGORIES,
    add_memory,
    delete_memory,
    list_categories,
    list_memories,
    update_memory,
)
from services.ollama_client import default_client
from services.personality import (
    add_sample,
    build_personality_prompt,
    get_profile,
    reset_profile,
)
from services.voice import ALLOWED_EXTENSIONS, speak_text, transcribe_file, voice_status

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
    memory_used: bool = False  # Phase 5: a stored memory answered this
    memory_ids: list[int] = []


class MemoryRequest(BaseModel):
    category: str = "personal"
    content: str = Field(min_length=1, max_length=10000)
    source: str | None = None


class MemoryUpdateRequest(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=10000)
    category: str | None = None
    source: str | None = None


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class PersonalitySampleRequest(BaseModel):
    text: str = Field(min_length=3, max_length=10000)


class PersonalityResetRequest(BaseModel):
    confirm: bool = False


@router.get("/status")
def status() -> dict:
    voice = voice_status()
    return {
        "app": "digital-you",
        "version": "0.5.0",
        "phase": "5",
        "ollama_url": settings.ollama_url,
        "ollama_model": settings.ollama_model,
        "ollama_reachable": default_client.is_reachable(),
        "brain_max_history": settings.brain_max_history,
        "chat_timeout_seconds": settings.chat_timeout_seconds,
        "voice_stt_available": voice["stt_available"],
        "voice_tts_available": voice["tts_available"],
        "voice_wake_word_supported": voice["wake_word_supported"],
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
def get_memory(category: str | None = None, q: str | None = None, limit: int = 100) -> dict:
    """List memories, or semantic-search them with ``?q=...``.

    With ``q`` the results are ranked by similarity (each carries a
    ``score``); without it, newest first. ``category`` filters both.
    """
    if category is not None and category not in VALID_CATEGORIES:
        raise HTTPException(status_code=422, detail=f"invalid category {category!r}")
    return {"memories": list_memories(category, limit=limit, q=q)}


@router.get("/memory/categories")
def get_memory_categories() -> dict:
    """All six memory categories with their counts (zero included)."""
    return {"categories": list_categories()}


@router.post("/memory")
def post_memory(req: MemoryRequest, response: Response) -> dict:
    """Add a memory. A near-duplicate (same fact, different wording)
    is merged into the existing row instead — 200 + ``duplicate: true``
    — while a genuinely new memory is 201 + ``duplicate: false``."""
    try:
        result = add_memory(req.category, req.content, req.source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    response.status_code = 200 if result.get("duplicate") else 201
    return result


@router.put("/memory/{memory_id}")
def put_memory(memory_id: int, req: MemoryUpdateRequest) -> dict:
    """Update a memory's text / category / source. The embedding is
    recomputed when the text changes, so search stays correct."""
    if req.content is None and req.category is None and req.source is None:
        raise HTTPException(status_code=422, detail="nothing to update")
    try:
        result = update_memory(memory_id, req.content, req.category, req.source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="memory not found")
    return result


@router.delete("/memory/{memory_id}")
def remove_memory(memory_id: int) -> dict:
    if not delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="memory not found")
    return {"deleted": memory_id}


# --- Personality (Phase 4) ---------------------------------------------------


@router.post("/personality/samples", status_code=201)
def post_personality_sample(req: PersonalitySampleRequest) -> dict:
    """Store one of the user's own messages as a style sample. The profile
    is recomputed from all samples, so every sample immediately counts."""
    try:
        return add_sample(req.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/personality/profile")
def get_personality_profile() -> dict:
    return get_profile()


@router.post("/personality/reset")
def post_personality_reset(req: PersonalityResetRequest) -> dict:
    """Delete all personality samples. Requires {"confirm": true}."""
    try:
        return reset_profile(req.confirm)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/personality/style-test")
def personality_style_test(prompt: str = Query(min_length=1, max_length=4000)) -> dict:
    """Answer one prompt in the learned style, via the brain (Ollama when
    reachable, labelled fallback otherwise). ``style_applied`` is True only
    when a profile has actually been learned from samples."""
    profile = get_profile()
    result = answer(prompt)
    return {
        "prompt": prompt,
        "reply": result["reply"],
        "source": result["source"],
        "model": result["model"],
        "intent": result["intent"],
        "style_applied": bool(profile.get("learned")),
        "profile": profile,
        # The safety guard is always part of the prompt the brain sends.
        "safety_guard_applied": "not literally" in build_personality_prompt(profile),
    }


# --- Voice (Phase 3) -------------------------------------------------------


@router.get("/voice/status")
def voice_status_endpoint() -> dict:
    return voice_status()


@router.post("/voice/transcribe")
def transcribe_audio(
    audio: UploadFile = File(...), language: str | None = None
) -> dict:
    """Transcribe an uploaded audio file with local Whisper.

    503 when STT is unavailable (faster-whisper not installed) — the app
    must show that message, not a fake transcript. 400 for an empty file
    or an unsupported extension. Uploads are deleted after processing.
    """
    filename = audio.filename or ""
    ext = Path(filename).suffix.lower()
    if ext and ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"unsupported audio format {ext!r}; use one of: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )
    max_bytes = settings.voice_max_upload_mb * 1024 * 1024
    # Upload dir: absolute as given, otherwise relative to the storage dir
    # (so tests with a temp STORAGE_DIR never touch the real storage/).
    upload_dir = Path(settings.voice_upload_dir)
    if not upload_dir.is_absolute():
        upload_dir = Path(settings.storage_dir) / upload_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = ext if ext in ALLOWED_EXTENSIONS else ".wav"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=upload_dir, suffix=suffix, delete=False
        ) as tmp:
            tmp_path = Path(tmp.name)
            shutil.copyfileobj(audio.file, tmp)
        if tmp_path.stat().st_size == 0:
            raise HTTPException(status_code=400, detail="empty audio file")
        if tmp_path.stat().st_size > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"audio file too large (max {settings.voice_max_upload_mb} MB)",
            )
        result, reason = transcribe_file(tmp_path, language=language)
        if result is None:
            raise HTTPException(status_code=503, detail=reason or "transcription unavailable")
        return result
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
            # ffmpeg normalisation may have left a .norm.wav next to it.
            tmp_path.with_suffix(".norm.wav").unlink(missing_ok=True)


@router.post("/voice/speak")
def speak(req: SpeakRequest) -> Response:
    """Synthesise text to WAV with local Piper. 503 with a clear message
    when Piper or the voice model is not installed."""
    wav_bytes, reason = speak_text(req.text)
    if wav_bytes is None:
        raise HTTPException(status_code=503, detail=reason or "speech synthesis unavailable")
    return Response(
        content=wav_bytes,
        media_type="audio/wav",
        headers={
            "Content-Disposition": 'attachment; filename="digital-you-reply.wav"',
            "X-Voice-Model": settings.voice_tts_model,
        },
    )
