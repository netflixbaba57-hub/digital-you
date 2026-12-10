"""API routes — Phase 8.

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

Video learning (Phase 6, local only — own/authorised videos only, never
downloaded from the internet):
POST /api/videos/upload    -> multipart video -> 201 + record (status
                              "done" or "failed" with an honest reason)
GET  /api/videos           -> list (status, no full transcript)
GET  /api/videos/{id}      -> full record: transcript + summary + notes
DELETE /api/videos/{id}    -> deletes the file, the row and its memory
POST /api/videos/{id}/ask  -> {"question": "..."} -> answer from that
                              video's transcript/summary (Ollama when
                              reachable, extractive quotes otherwise).

Communication integrations (Phase 7, official APIs only — see
connectors/ and docs/PHASE-7.md; no personal-account automation):
GET  /api/integrations                      -> status of all 5 platforms
GET  /api/integrations/audit?limit=         -> audit log (newest first)
POST /api/integrations/{platform}/test      -> dry-run connectivity check,
                              never sends a message; 404 unknown platform
POST /api/integrations/{platform}/draft     -> {"incoming_message": "..."}
                              -> suggested reply from the brain; never sends
POST /api/integrations/{platform}/send      -> {"recipient", "message",
                              "approved": true} — sends ONLY when the
                              request is explicitly approved AND the
                              platform's *_ENABLED flag is on in config.
                              403 otherwise (not approved / sending
                              disabled), 409 when unconfigured.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from connectors import get_connector, list_connectors, list_statuses
from connectors.audit import list_audit, log_audit
from core.config import settings
from database.db import get_connection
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
from services.video import (
    ALLOWED_VIDEO_EXTENSIONS,
    ask_video,
    create_video_record,
    delete_video,
    get_video,
    list_videos,
    process_upload,
    video_dir,
)
from services.responder import (
    add_inbox,
    approve_inbox,
    decide,
    get_inbox,
    get_settings,
    list_history,
    list_inbox,
    reject_inbox,
    update_settings,
)
from services.tasks import (
    add_document,
    ask_document,
    detect_language,
    fuzzy_search_memories,
    get_document,
    list_documents,
    list_notifications,
    list_reminders,
    list_task_runs,
    plan_task,
    resolve_followup,
    run_task,
    schedule_reminder,
    search_history,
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


class VideoAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class PersonalitySampleRequest(BaseModel):
    text: str = Field(min_length=3, max_length=10000)


class PersonalityResetRequest(BaseModel):
    confirm: bool = False


class IntegrationDraftRequest(BaseModel):
    incoming_message: str = Field(min_length=1, max_length=4000)
    sender: str | None = None


class IntegrationSendRequest(BaseModel):
    recipient: str = Field(min_length=1, max_length=500)
    message: str = Field(min_length=1, max_length=4000)
    approved: bool = False
    subject: str | None = None  # Gmail only


@router.get("/status")
def status() -> dict:
    voice = voice_status()
    return {
        "app": "digital-you",
        "version": "0.9.0",
        "phase": "9",
        "ollama_url": settings.ollama_url,
        "ollama_model": settings.ollama_model,
        "ollama_reachable": default_client.is_reachable(),
        "brain_max_history": settings.brain_max_history,
        "chat_timeout_seconds": settings.chat_timeout_seconds,
        "voice_stt_available": voice["stt_available"],
        "voice_tts_available": voice["tts_available"],
        "voice_wake_word_supported": voice["wake_word_supported"],
        "video_count": len(list_videos(limit=1000)),
        "video_ffmpeg_available": voice["ffmpeg_available"],
        "video_stt_available": voice["stt_available"],
        "integrations_count": len(list_connectors()),
        "integrations_configured": sum(1 for c in list_connectors() if c.is_configured()),
        "integrations_sending_enabled": sum(1 for c in list_connectors() if c.sending_enabled()),
        "responder_mode": get_settings()["mode"],
        "responder_pending": sum(1 for i in list_inbox() if i["status"] in ("new", "needs_approval", "decided")),
        "responder_sent": sum(1 for i in list_inbox() if i["status"] == "sent"),
        "task_runs": len(list_task_runs(limit=1000)),
        "reminders_pending": len(list_reminders(status="pending", limit=1000)),
        "documents_count": len(list_documents(limit=1000)),
        "notifications_count": len(list_notifications(limit=1000)),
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


# --- Video learning (Phase 6) ------------------------------------------------


def _safe_video_filename(name: str) -> str:
    """Strip directories and unsafe characters from an uploaded name."""
    base = Path(name or "video").name
    safe = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in base)
    return safe or "video.mp4"


@router.post("/videos/upload", status_code=201)
def upload_video(
    video: UploadFile = File(...), title: str | None = Form(None)
) -> dict:
    """Upload a video the user owns / is authorised to use.

    400 for an unsupported extension, an empty file, or a file over
    VIDEO_MAX_UPLOAD_MB. 201 with the record either way after that —
    processing is synchronous-but-bounded, so the record's ``status``
    is "done" when transcription + summary worked, or "failed" with
    an honest ``error`` (e.g. faster-whisper / ffmpeg not installed,
    or the file is not a real video). Never a 500, never a fake
    transcript. The video file is stored under storage/videos/ and is
    never committed to the repo.
    """
    filename = video.filename or ""
    ext = Path(filename).suffix.lower()
    if ext and ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"unsupported video format {ext!r}; use one of: {', '.join(sorted(ALLOWED_VIDEO_EXTENSIONS))}",
        )
    if not ext:
        raise HTTPException(status_code=400, detail="uploaded file has no video extension")
    max_bytes = settings.video_max_upload_mb * 1024 * 1024
    safe_name = _safe_video_filename(filename)
    title = (title or "").strip() or Path(safe_name).stem.replace("_", " ").replace("-", " ")
    tmp_path: Path | None = None
    try:
        vdir = video_dir()
        with tempfile.NamedTemporaryFile(dir=vdir, suffix=ext, delete=False) as tmp:
            tmp_path = Path(tmp.name)
            shutil.copyfileobj(video.file, tmp)
        size = tmp_path.stat().st_size
        if size == 0:
            raise HTTPException(status_code=400, detail="empty video file")
        if size > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"video file too large (max {settings.video_max_upload_mb} MB)",
            )
        record = create_video_record(title, tmp_path.name, original_filename=filename)
        # Rename the temp file to the record's id-based name for clarity.
        final_name = f"{record['id']}_{safe_name}"
        final_path = vdir / final_name
        tmp_path.rename(final_path)
        tmp_path = None
        with get_connection() as conn:
            conn.execute(
                "UPDATE videos SET filename = ? WHERE id = ?",
                (final_name, record["id"]),
            )
            conn.commit()
        # Synchronous-but-bounded processing (documented: Celery/async is later).
        return process_upload(record["id"]) or record
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


@router.get("/videos")
def get_videos() -> dict:
    """List learned videos (newest first). No full transcripts here —
    use GET /api/videos/{id} for one video's detail."""
    return {"videos": list_videos()}


@router.get("/videos/{video_id}")
def get_video_detail(video_id: int) -> dict:
    record = get_video(video_id)
    if record is None:
        raise HTTPException(status_code=404, detail="video not found")
    return record


@router.delete("/videos/{video_id}")
def remove_video(video_id: int) -> dict:
    if not delete_video(video_id):
        raise HTTPException(status_code=404, detail="video not found")
    return {"deleted": video_id}


@router.post("/videos/{video_id}/ask")
def ask_about_video(video_id: int, req: VideoAskRequest) -> dict:
    """Ask a question about one learned video. 404 when the video does
    not exist; when it is not 'done' yet the reply says so honestly
    (source 'unavailable') instead of inventing an answer."""
    if get_video(video_id) is None:
        raise HTTPException(status_code=404, detail="video not found")
    result = ask_video(video_id, req.question)
    if result is None:  # pragma: no cover - get_video above already checked
        raise HTTPException(status_code=404, detail="video not found")
    return result


# --- Communication integrations (Phase 7) ------------------------------------


def _integration_or_404(platform: str):
    """The connector for ``platform`` or a 404 for an unknown id."""
    connector = get_connector(platform)
    if connector is None:
        raise HTTPException(status_code=404, detail=f"unknown platform {platform!r}")
    return connector


@router.get("/integrations")
def get_integrations() -> dict:
    """Status of all five platforms — configured or not, what each
    official API can and cannot do, and what to set in .env. No
    secrets are ever returned here."""
    return {"integrations": list_statuses()}


@router.get("/integrations/audit")
def get_integrations_audit(limit: int = 100) -> dict:
    """Audit log for integrations: every test / draft / send attempt,
    newest first. No message bodies are stored by default."""
    return {"audit": list_audit(limit=max(1, min(limit, 500)))}


@router.post("/integrations/{platform}/test")
def test_integration(platform: str) -> dict:
    """Dry-run connectivity check for one platform. Never sends a
    message. Unconfigured platforms answer honestly with
    ``status: "not_configured"`` (HTTP 200) instead of failing."""
    connector = _integration_or_404(platform)
    result = connector.test_connection()
    log_audit(platform, "test", result.get("status", "unknown"))
    return result


@router.post("/integrations/{platform}/draft")
def draft_integration_reply(platform: str, req: IntegrationDraftRequest) -> dict:
    """Generate a suggested reply to an incoming message, using the
    local brain (Ollama when reachable, labelled fallback otherwise).
    This NEVER sends anything — it only returns the draft, for the
    user to approve in Phase 8. The audit log records the attempt,
    never the message body (unless the user opted in)."""
    connector = _integration_or_404(platform)
    result = answer(req.incoming_message)
    log_audit(
        platform,
        "draft",
        "draft_generated",
        f"draft generated via brain, intent {result['intent']}, source {result['source']}",
    )
    return {
        "platform": platform,
        "display_name": connector.display_name,
        "draft": result["reply"],
        "intent": result["intent"],
        "source": result["source"],
        "model": result["model"],
        "sent": False,
        "note": (
            "Draft only — nothing was sent. Sending needs an explicit "
            "approval and the platform's *_ENABLED flag (Phase 8)."
        ),
    }


@router.post("/integrations/{platform}/send")
def send_integration_message(platform: str, req: IntegrationSendRequest) -> dict:
    """Send one message — double-gated, on purpose.

    1. The request must carry ``"approved": true`` (explicit approval).
    2. The platform's ``*_ENABLED`` flag must be on in backend/.env.
    3. The platform must be configured (credentials present).

    Gate failures are 403 / 403 / 409 and are audit-logged as rejected.
    A configured, enabled, approved send goes to the platform's
    official API; a provider refusal is a 502 with the honest reason.
    """
    connector = _integration_or_404(platform)
    if not req.approved:
        log_audit(platform, "send", "rejected_not_approved")
        raise HTTPException(
            status_code=403,
            detail="Sending needs explicit approval: send {\"approved\": true} for this message.",
        )
    if not connector.sending_enabled():
        log_audit(platform, "send", "rejected_sending_disabled")
        raise HTTPException(
            status_code=403,
            detail=(
                f"Sending is disabled for {connector.display_name}. "
                "Enable it explicitly in backend/.env (see docs/PHASE-7.md)."
            ),
        )
    if not connector.is_configured():
        log_audit(platform, "send", "rejected_not_configured")
        raise HTTPException(
            status_code=409,
            detail=f"{connector.display_name} is not configured — set it up first (see docs/PHASE-7.md).",
        )
    kwargs: dict = {}
    if req.subject:
        kwargs["subject"] = req.subject
    result = connector.send_message(req.recipient, req.message, **kwargs)
    log_audit(platform, "send", result.get("status", "unknown"))
    if not result.get("sent"):
        raise HTTPException(status_code=502, detail=result.get("message", "send failed"))
    return result


# --- Personal AI responder (Phase 8) -----------------------------------------


class ResponderSettingsRequest(BaseModel):
    mode: str | None = None
    allowed_categories: list[str] | None = None
    routine_templates: dict[str, str] | None = None


class ResponderInboxRequest(BaseModel):
    platform: str = Field(min_length=1, max_length=50)
    sender: str = Field(min_length=1, max_length=500)
    message: str = Field(min_length=1, max_length=4000)
    sender_category: str = "unknown"
    priority: str | None = None


@router.get("/responder/settings")
def get_responder_settings() -> dict:
    """Current responder mode, allowed contacts and reply templates."""
    return get_settings()


@router.put("/responder/settings")
def put_responder_settings(req: ResponderSettingsRequest) -> dict:
    """Change mode / allowed contacts / templates. 422 on an invalid
    mode or contact category. Changing the mode never sends anything."""
    try:
        return update_settings(req.mode, req.allowed_categories, req.routine_templates)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/responder/inbox")
def get_responder_inbox(status: str | None = None) -> dict:
    """Incoming messages (test/simulated in this phase; Phase 7
    connectors are the real source). Filter with ?status=."""
    return {"inbox": list_inbox(status=status)}


@router.post("/responder/inbox", status_code=201)
def post_responder_inbox(req: ResponderInboxRequest) -> dict:
    """Add a test incoming message. 422 for an unknown platform,
    contact category or priority."""
    try:
        return add_inbox(req.platform, req.sender, req.message, req.sender_category, req.priority)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/responder/inbox/{inbox_id}")
def get_responder_inbox_one(inbox_id: int) -> dict:
    item = get_inbox(inbox_id)
    if item is None:
        raise HTTPException(status_code=404, detail="inbox message not found")
    return item


@router.post("/responder/inbox/{inbox_id}/decide")
def decide_responder_inbox(inbox_id: int) -> dict:
    """Run the decision engine. NEVER sends anything — it returns
    action (draft / send / needs_approval / blocked), a template
    draft reply, confidence and reason. 404 when the message is missing."""
    if get_inbox(inbox_id) is None:
        raise HTTPException(status_code=404, detail="inbox message not found")
    try:
        return decide(inbox_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/responder/inbox/{inbox_id}/approve")
def approve_responder_inbox(inbox_id: int) -> dict:
    """Approve a queued reply and send it — the ONLY way a responder
    reply is transmitted. 404 missing, 409 blocked / nothing to send /
    already sent / rejected / not configured, 403 sending disabled,
    502 provider refusal. Every outcome is recorded in history."""
    item = get_inbox(inbox_id)
    if item is None:
        raise HTTPException(status_code=404, detail="inbox message not found")
    try:
        return approve_inbox(inbox_id)
    except ValueError as exc:
        msg = str(exc)
        if "not configured" in msg:
            raise HTTPException(status_code=409, detail=msg) from exc
        if "disabled" in msg:
            raise HTTPException(status_code=403, detail=msg) from exc
        if "send failed" in msg.lower() or "provider" in msg.lower():
            raise HTTPException(status_code=502, detail=msg) from exc
        raise HTTPException(status_code=409, detail=msg) from exc


@router.post("/responder/inbox/{inbox_id}/reject")
def reject_responder_inbox(inbox_id: int) -> dict:
    """Reject a queued reply — it will never be sent. 404 missing,
    409 when it was already sent."""
    if get_inbox(inbox_id) is None:
        raise HTTPException(status_code=404, detail="inbox message not found")
    try:
        return reject_inbox(inbox_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/responder/history")
def get_responder_history(limit: int = 100) -> dict:
    """Sent replies + decisions, newest first."""
    return {"history": list_history(limit=max(1, min(limit, 500)))}


# --- Advanced intelligence (Phase 9) -----------------------------------------


class TaskRunRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=4000)
    history: list[HistoryTurn] | None = None


class TaskScheduleRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    remind_at: str = Field(min_length=1, max_length=100)
    priority: str | None = None


class DocumentAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


@router.post("/tasks/run", status_code=201)
def run_complex_task(req: TaskRunRequest) -> dict:
    """Run a multi-step instruction: plan it, execute the steps in
    order (video search, explain, memory search, draft a message,
    ...), and return one combined answer with the per-step plan.
    A follow-up ("us video ke baare me aur batao") is resolved
    against ``history`` first. 422 on an empty instruction."""
    history = (
        [{"role": t.role, "content": t.content} for t in req.history] if req.history else None
    )
    try:
        return run_task(req.instruction, history=history)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/tasks/history")
def get_task_history(limit: int = 50) -> dict:
    """Past multi-step runs, newest first, with their plans."""
    return {"tasks": list_task_runs(limit=max(1, min(limit, 500)))}


@router.get("/tasks/plan")
def preview_task_plan(instruction: str = Query(min_length=1, max_length=4000)) -> dict:
    """Show the plan for an instruction without running it.
    Useful for the app to show 'here is what I will do' first."""
    return {
        "instruction": instruction,
        "language": detect_language(instruction),
        "plan": plan_task(instruction),
    }


@router.post("/tasks/schedule", status_code=201)
def schedule_a_task(req: TaskScheduleRequest) -> dict:
    """Store a reminder for an ISO time, e.g. {"text": "call bhai",
    "remind_at": "2026-12-10T18:00:00"}. 422 on empty text, a bad
    time, or a bad priority. Honest limit in the reply: there is no
    background daemon or push — the reminder only shows in
    GET /api/notifications while the backend is running."""
    try:
        return schedule_reminder(req.text, req.remind_at, req.priority)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/tasks/scheduled")
def get_scheduled_tasks(status: str | None = None) -> dict:
    """Stored reminders, soonest first. Filter with ?status=pending."""
    if status is not None and status not in ("pending", "done", "dismissed"):
        raise HTTPException(status_code=422, detail=f"invalid status {status!r}")
    return {"reminders": list_reminders(status=status)}


@router.get("/tasks/search-history")
def search_conversation_history(
    q: str = Query(min_length=1, max_length=1000),
    history: str = Query(default=""),
) -> dict:
    """Search a conversation history (passed back as JSON in the
    ``history`` query param) for turns about ``q``. The app keeps
    the history; the backend only searches what it is given."""
    try:
        turns = json.loads(history) if history else []
    except ValueError:
        raise HTTPException(status_code=422, detail="history must be a JSON list of turns") from None
    if not isinstance(turns, list):
        raise HTTPException(status_code=422, detail="history must be a JSON list of turns")
    return {"matches": search_history(turns, q)}


@router.get("/notifications")
def get_notifications(limit: int = 50) -> dict:
    """One priority-ranked notification list: pending reminders
    (overdue / due soon first), the responder queue, and partial
    task runs. Ranking only — nothing is pushed to the phone."""
    return {"notifications": list_notifications(limit=max(1, min(limit, 200)))}


@router.post("/documents/upload", status_code=201)
def upload_document(
    document: UploadFile = File(...), title: str | None = Form(None)
) -> dict:
    """Upload a .txt / .md document the user owns and ask about it
    later. 400 for a .pdf (text extraction is NOT supported in this
    phase — upload .txt/.md instead), an unsupported extension, an
    empty file, or a file over DOCUMENT_MAX_UPLOAD_MB. The text is
    stored locally only, never committed."""
    filename = document.filename or ""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        raise HTTPException(
            status_code=400,
            detail="PDF text extraction is not supported in this phase — upload a .txt or .md file instead",
        )
    if ext not in (".txt", ".md"):
        raise HTTPException(
            status_code=400,
            detail=f"unsupported document format {ext!r}; use .txt or .md",
        )
    max_bytes = settings.document_max_upload_mb * 1024 * 1024
    raw = document.file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="empty document file")
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"document too large (max {settings.document_max_upload_mb} MB)",
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400, detail="document is not valid UTF-8 text"
        ) from None
    doc_dir = Path(settings.document_upload_dir)
    if not doc_dir.is_absolute():
        doc_dir = Path(settings.storage_dir) / doc_dir
    doc_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in Path(filename).name) or "document.txt"
    (doc_dir / safe_name).write_text(text, encoding="utf-8")
    doc_title = (title or "").strip() or Path(safe_name).stem.replace("_", " ").replace("-", " ")
    return add_document(doc_title, safe_name, text)


@router.get("/documents")
def get_documents() -> dict:
    """Uploaded documents (list view shows a 500-char preview)."""
    return {"documents": list_documents()}


@router.get("/documents/{doc_id}")
def get_document_detail(doc_id: int) -> dict:
    doc = get_document(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    return doc


@router.post("/documents/{doc_id}/ask")
def ask_about_document(doc_id: int, req: DocumentAskRequest) -> dict:
    """Ask a question about one uploaded document. 404 unknown id.
    Answers extractively from the document text (or via Ollama when
    reachable); never invents an answer from outside the document."""
    result = ask_document(doc_id, req.question)
    if result is None:
        raise HTTPException(status_code=404, detail="document not found")
    return result


@router.get("/tasks/fuzzy-search")
def fuzzy_search_endpoint(q: str = Query(min_length=1, max_length=1000)) -> dict:
    """Typo-tolerant memory search — e.g. q=colur finds a memory
    about 'colour'. Each hit says whether it matched semantically
    or fuzzily."""
    return {"memories": fuzzy_search_memories(q, limit=10)}
