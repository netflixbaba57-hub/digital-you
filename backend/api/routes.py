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

Security & optimisation (Phase 10, local only — see services/security.py
and docs/PHASE-10.md):
GET  /api/security/status   -> encryption state, backup availability,
                              rate-limit + cache config, token/audit counts
GET  /api/security/audit?limit= -> security audit log (actions only)
GET  /api/security/tokens   -> stored token *names* only (never values)
POST /api/security/tokens   -> {"name", "value"} stores one token encrypted
DELETE /api/security/tokens/{name} -> deletes one stored token
POST /api/backup/export     -> downloads a local JSON backup (memories,
                              personality, settings, reminders, documents,
                              video metadata — never tokens/secrets)
POST /api/backup/import     -> {"backup": {...}, "confirm": true} restores
                              (merge; without confirm nothing changes)
DELETE /api/data/erase      -> {"confirm": true} deletes ALL local user
                              data and reports per-table counts
"""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Request, APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from connectors import get_connector, list_connectors, list_statuses
from connectors.audit import list_audit, log_audit
from core.config import settings
from database.db import get_connection
from services import security
from services.backup import (
    BACKUP_FORMAT,
    BACKUP_VERSION,
    backup_summary,
    build_backup,
    data_counts,
    erase_all_data,
    import_backup,
)
from services.answer_format import format_answer, strip_markdown
from services.brain import answer, answer_stream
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
from services.image_gen import detect_image_request, generate_image, image_available
from services import attachments as attachments_svc
from services import linked as linked_svc
from services.auth_users import current_user_id
from services.voice import ALLOWED_EXTENSIONS, speak_text, transcribe_file, voice_status
from services import conversation as conv_svc
from services import brain_profile as brain_svc
from services import research as research_svc
from services import dictionary as dict_svc
from services import chat_router

router = APIRouter()


def _copy_capped(src, dst, max_bytes: int) -> None:
    """Stream an upload to disk, stopping at the cap (a chunked
    request without Content-Length must not fill the disk)."""
    total = 0
    while True:
        chunk = src.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            dst.write(chunk[: max(0, max_bytes - (total - len(chunk))) + 1])
            break
        dst.write(chunk)


class HistoryTurn(BaseModel):
    role: str = "user"
    content: str = ""


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[HistoryTurn] | None = None
    attachment_ids: list[str] = []  # uploaded via POST /api/attachments
    conversation_id: int | None = None


class ChatResponse(BaseModel):
    reply: str
    source: str  # "ollama" or "fallback"
    model: str
    intent: str
    tool: str | None = None
    confidence: float
    memory_used: bool = False  # Phase 5: a stored memory answered this
    memory_ids: list[int] = []
    image_base64: str | None = None  # local flowchart/poster PNG, when asked
    image_kind: str | None = None  # "flowchart" or "image"
    usage: dict | None = None  # AI provider token usage, when returned
    remembered: list[str] = []  # facts auto-saved from this message
    conversation_id: int | None = None
    timings_ms: dict = {}
    cached: bool = False
    paper_id: int | None = None  # research paper saved by this reply
    pdf_url: str | None = None  # /api/research/papers/{id}/pdf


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
    lang: str | None = None  # auto | en | ur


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
    # Phase 10: cached for a few seconds — the phone polls this often,
    # and the values are the user's own local data.
    cache_key = f"status:{current_user_id.get()}"
    cached = security.status_cache.get(cache_key)
    if cached is not None:
        return dict(cached)
    voice = voice_status()
    body = {
        "app": "digital-you",
        "version": "1.4.2",
        "phase": "11",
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
        # Phase 10: security at a glance (no secrets, no values).
        "encryption_enabled": security.encryption_status()["enabled"],
        "encryption_key_source": security.encryption_status()["key_source"],
        "rate_limit_max_requests": security.rate_limiter.max_requests,
        "rate_limit_window_seconds": security.rate_limiter.window_seconds,
        "security_cache_ttl_seconds": settings.security_cache_ttl_seconds,
    }
    security.status_cache.set(cache_key, body)
    return body


@router.get("/models")
def models() -> dict:
    reachable = default_client.is_reachable()
    return {
        "reachable": reachable,
        "models": default_client.list_models() if reachable else [],
        "model": settings.ollama_model,
    }


class ImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    kind: str | None = None  # "flowchart", "image", or auto-detect



class AuthRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    invite_code: str = ""
    password: str = Field(min_length=6, max_length=128)
    display_name: str = ""


@router.post("/auth/register")
def auth_register(req: AuthRequest) -> dict:
    """Separate account per user; data is scoped to the login."""
    from services.auth_users import register
    try:
        return register(req.username, req.password, req.display_name, req.invite_code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/auth/login")
def auth_login(req: AuthRequest) -> dict:
    from services.auth_users import login
    try:
        result = login(req.username, req.password)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    if result is None:
        raise HTTPException(status_code=401, detail="Wrong username or password.")
    return result


@router.get("/auth/registration")
def auth_registration_info() -> dict:
    from services.auth_users import registration_mode
    return {"mode": registration_mode(),
            "note": "First account is the owner. In invite mode, a valid "
                    "invite code approves you now; otherwise the owner, "
                    "Yasir, approves new accounts."}


@router.get("/auth/pending")
def auth_pending() -> dict:
    from services.auth_users import is_admin, pending_users
    if not is_admin(current_user_id.get()):
        raise HTTPException(status_code=403, detail="Owner only.")
    return {"pending": pending_users()}


@router.post("/auth/approve/{user_id}")
def auth_approve(user_id: int) -> dict:
    from services.auth_users import is_admin, set_user_status
    if not is_admin(current_user_id.get()):
        raise HTTPException(status_code=403, detail="Owner only.")
    if not set_user_status(user_id, "approved"):
        raise HTTPException(status_code=404, detail="User not found.")
    return {"approved": user_id}


@router.post("/auth/reject/{user_id}")
def auth_reject(user_id: int) -> dict:
    from services.auth_users import is_admin, set_user_status
    if not is_admin(current_user_id.get()):
        raise HTTPException(status_code=403, detail="Owner only.")
    if not set_user_status(user_id, "rejected"):
        raise HTTPException(status_code=404, detail="User not found.")
    return {"rejected": user_id}


@router.get("/auth/me")
def auth_me(request: Request) -> dict:
    from services.auth_users import user_for_token
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""
    user = user_for_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="Login required")
    return {"user": user}


@router.post("/auth/logout")
def auth_logout(request: Request) -> dict:
    from services.auth_users import logout
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""
    return {"ok": logout(token)}


@router.post("/images/generate")
def images_generate(req: ImageRequest) -> dict:
    """Generate a local PNG (flowchart/diagram/poster) from words.

    No cloud API: Pillow draws it on the backend PC. Honest scope in
    services/image_gen.py — diagram/poster style, not photorealistic.
    """
    result = generate_image(req.prompt, kind=req.kind)
    if not result.get("ok"):
        raise HTTPException(status_code=503, detail=result.get("error"))
    return result


@router.get("/images/status")
def images_status() -> dict:
    return {"available": image_available(), "engine": "pillow-local",
            "kinds": ["flowchart", "image"]}


@router.post("/attachments", status_code=201)
def upload_attachment(file: UploadFile = File(...)) -> dict:
    """Attach any file (image/pdf/doc/xls/txt/zip/...). Stored per-user
    under storage/attachments/<user_id>/, 25 MB max, text extracted
    where safe, nothing ever executed."""
    raw = file.file.read(attachments_svc.MAX_BYTES + 1)
    try:
        return attachments_svc.save_attachment(
            settings.storage_dir, current_user_id.get(),
            file.filename or "file", file.content_type or "", raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/attachments")
def get_attachments() -> dict:
    return {"attachments": attachments_svc.list_attachments(
        settings.storage_dir, current_user_id.get())}


@router.delete("/attachments/{att_id}")
def remove_attachment(att_id: str) -> dict:
    if not attachments_svc.delete_attachment(
            settings.storage_dir, current_user_id.get(), att_id):
        raise HTTPException(status_code=404, detail="attachment not found")
    return {"deleted": att_id}


# Repeated-question cache, per user (never shared across users).
# Only plain questions are cached; attachments/remember/research and
# anything with side effects always run fresh.
import time as _time_mod
_chat_cache: dict[tuple, tuple[float, dict]] = {}
_CHAT_CACHE_TTL = 600.0


def _cache_key(req: ChatRequest, cid: int) -> tuple | None:
    if req.attachment_ids:
        return None
    low = " ".join(req.message.lower().split())
    if any(k in low for k in ("remember", "research", "diagram", "image banao",
                              "clear chat", "learning o", "test telegram")):
        return None
    if low.strip(" .!?") in ("salam", "hello", "hi", "assalam o alaikum",
                             "time", "what time is it", "status"):
        return None
    try:
        if linked_svc.selected_provider() != "ollama":
            return None  # provider answers/keys can change; never cache
    except Exception:
        pass
    return (current_user_id.get(), cid, low)


def _cache_get(key):
    if key is None:
        return None
    hit = _chat_cache.get(key)
    if hit and _time_mod.time() - hit[0] < _CHAT_CACHE_TTL:
        return dict(hit[1])
    _chat_cache.pop(key, None)
    return None


def _cache_put(key, result: dict) -> None:
    if key is None or result.get("remembered") or result.get("image_base64"):
        return
    if len(_chat_cache) > 200:
        _chat_cache.clear()
    _chat_cache[key] = (_time_mod.time(), dict(result))


def _require(permission: str) -> None:
    from services.auth_users import can
    if not can(current_user_id.get(), permission):
        raise HTTPException(
            status_code=403,
            detail="Your account role does not allow this. Ask the owner, Yasir.")


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    _t0 = _time_mod.time()
    cid = conv_svc.resolve_thread(req.conversation_id)
    routed = chat_router.route(req.message, status_fn=status)
    if routed:
        if routed.pop("clear_chat", False):
            conv_svc.clear_history(cid)
            return ChatResponse(**routed, conversation_id=cid)
        routed["reply"] = format_answer(routed["reply"], kind=routed.get("intent"))
        conv_svc.save_turn("user", req.message, cid)
        conv_svc.save_turn("assistant", routed["reply"], cid)
        return ChatResponse(**routed, conversation_id=cid,
                            timings_ms={"total": int((_time_mod.time() - _t0) * 1000)})
    cache_key = _cache_key(req, cid)
    cached = _cache_get(cache_key)
    if cached is not None:
        conv_svc.save_turn("user", req.message, cid)
        conv_svc.save_turn("assistant", cached["reply"], cid)
        return ChatResponse(**{**cached, "conversation_id": cid, "cached": True,
                               "timings_ms": {"total": int((_time_mod.time() - _t0) * 1000)}})
    remembered = conv_svc.auto_remember(req.message)
    # Persistent history: stored turns win; client history is fallback.
    history = ([{"role": t.role, "content": t.content} for t in req.history]
               if req.history and req.conversation_id is None
               else conv_svc.recent_history(limit=20, conversation_id=cid) or None)
    summary = conv_svc.get_summary(cid)
    if summary:
        history = [{"role": "user", "content": f"[Conversation summary] {summary}"}] + (history or [])
    message = req.message
    if req.attachment_ids:
        ctx = attachments_svc.attachment_context(
            settings.storage_dir, current_user_id.get(), req.attachment_ids)
        if ctx:
            message = (f"{req.message}\n\nAttached file content "
                       f"(answer using this):\n{ctx}")
    prov = linked_svc.provider_chat(message, history=history)
    if prov and not prov.get("error"):
        prov["reply"] = format_answer(prov["reply"])
        conv_svc.save_turn("user", req.message, cid)
        conv_svc.save_turn("assistant", prov["reply"], cid)
        out = {**prov, "remembered": remembered, "conversation_id": cid,
               "timings_ms": {"total": int((_time_mod.time() - _t0) * 1000)}}
        _cache_put(cache_key, out)
        return ChatResponse(**out)
    result = answer(message, history=history)
    if result.get("source") == "fallback" and result.get("intent") in ("unknown", "general_chat"):
        brain_svc.log_gap(req.message)
    result["remembered"] = remembered
    conv_svc.save_turn("user", req.message, cid)
    conv_svc.save_turn("assistant", result["reply"], cid)
    result["conversation_id"] = cid
    if prov and prov.get("error"):
        result["reply"] = (f"Note: your AI key did not work ({prov['error']}). "
                           f"This reply is from local Ollama.\n\n" + result["reply"])
    result["timings_ms"] = {"total": int((_time_mod.time() - _t0) * 1000)}
    _cache_put(cache_key, result)
    return ChatResponse(**result)


@router.post("/chat/stream")
def chat_stream(req: ChatRequest) -> StreamingResponse:
    """SSE streaming chat: data: {"type":"token","text":...} events,
    then {"type":"done", ...ChatResponse fields}. First words arrive
    fast (corpus/router instantly, Ollama token by token)."""
    import json as _json
    uid = current_user_id.get()
    cid = conv_svc.resolve_thread(req.conversation_id)
    _t0 = _time_mod.time()

    def events():
        from services.auth_users import current_user_id as _uid_ctx
        _uid_ctx.set(uid)
        def send(obj):
            return f"data: {_json.dumps(obj, ensure_ascii=False)}\n\n"
        routed = chat_router.route(req.message, status_fn=status)
        if routed:
            if routed.pop("clear_chat", False):
                conv_svc.clear_history(cid)
                yield send({"type": "token", "text": routed["reply"]})
                yield send({"type": "done", **routed, "conversation_id": cid})
                return
            routed["reply"] = format_answer(routed["reply"], kind=routed.get("intent"))
            for chunk in _sse_chunks(routed["reply"]):
                yield send({"type": "token", "text": chunk})
            conv_svc.save_turn("user", req.message, cid)
            conv_svc.save_turn("assistant", routed["reply"], cid)
            yield send({"type": "done", **routed, "conversation_id": cid,
                        "timings_ms": {"total": int((_time_mod.time() - _t0) * 1000)}})
            return
        cache_key = _cache_key(req, cid)
        cached = _cache_get(cache_key)
        if cached is not None:
            for chunk in _sse_chunks(cached["reply"]):
                yield send({"type": "token", "text": chunk})
            conv_svc.save_turn("user", req.message, cid)
            conv_svc.save_turn("assistant", cached["reply"], cid)
            yield send({"type": "done", **cached, "conversation_id": cid,
                        "cached": True,
                        "timings_ms": {"total": int((_time_mod.time() - _t0) * 1000)}})
            return
        remembered = conv_svc.auto_remember(req.message)
        history = conv_svc.recent_history(limit=20, conversation_id=cid) or None
        summary = conv_svc.get_summary(cid)
        if summary:
            history = [{"role": "user", "content": f"[Conversation summary] {summary}"}] + (history or [])
        message = req.message
        if req.attachment_ids:
            ctx = attachments_svc.attachment_context(
                settings.storage_dir, uid, req.attachment_ids)
            if ctx:
                message = f"{req.message}\n\nAttached file content (answer using this):\n{ctx}"
        prov = linked_svc.provider_chat(message, history=history)
        if prov and not prov.get("error"):
            prov["reply"] = format_answer(prov["reply"])
            for chunk in _sse_chunks(prov["reply"]):
                yield send({"type": "token", "text": chunk})
            conv_svc.save_turn("user", req.message, cid)
            conv_svc.save_turn("assistant", prov["reply"], cid)
            out = {**prov, "remembered": remembered, "conversation_id": cid,
                   "timings_ms": {"total": int((_time_mod.time() - _t0) * 1000)}}
            _cache_put(cache_key, out)
            yield send({"type": "done", **out})
            return
        result = None
        first_ms = None
        for kind, payload in answer_stream(message, history=history):
            if kind == "token":
                if first_ms is None:
                    first_ms = int((_time_mod.time() - _t0) * 1000)
                yield send({"type": "token", "text": payload})
            else:
                result = payload
        result = result or {"reply": "", "source": "fallback", "model": "",
                            "intent": "general_chat", "confidence": 0.0}
        if prov and prov.get("error"):
            result["reply"] = (f"Note: your AI key did not work ({prov['error']}). "
                               f"This reply is from local Ollama.\n\n" + result["reply"])
        result["remembered"] = remembered
        result["conversation_id"] = cid
        result["timings_ms"] = {"first_token": first_ms or 0,
                                "total": int((_time_mod.time() - _t0) * 1000)}
        conv_svc.save_turn("user", req.message, cid)
        conv_svc.save_turn("assistant", result["reply"], cid)
        _cache_put(cache_key, result)
        yield send({"type": "done", **result})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store",
                                      "X-Accel-Buffering": "no"})


def _sse_chunks(text: str):
    parts = [p for p in text.split("\n\n") if p.strip()] or [text]
    for i, part in enumerate(parts):
        yield part if i == 0 else "\n\n" + part


class FeedbackRequest(BaseModel):
    reply: str = Field(default="", max_length=4000)
    rating: int = Field(default=1, ge=-1, le=1)
    correction: str | None = Field(default=None, max_length=2000)


@router.get("/brain/profile")
def brain_profile() -> dict:
    return brain_svc.profile()


@router.post("/brain/feedback")
def brain_feedback(req: FeedbackRequest) -> dict:
    return brain_svc.record_feedback(req.reply, req.rating, req.correction)


@router.post("/brain/learning")
def brain_learning(enabled: bool = True) -> dict:
    return {"learning_enabled": brain_svc.set_learning(enabled)}


@router.get("/brain/consolidate")
def brain_consolidate() -> dict:
    return brain_svc.consolidation()


class ResearchRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=300)
    depth: str = "quick"  # quick | deep


@router.post("/research")
def do_research(req: ResearchRequest) -> dict:
    _require("research")
    result = research_svc.research(req.topic, depth=req.depth)
    remembered = research_svc.remember_research(req.topic, result["sources"])
    saved = research_svc.save_paper(req.topic, result["paper_markdown"])
    saved = {k: v for k, v in saved.items() if not k.endswith("_path")}
    return {**result, "saved": saved, "remembered_count": len(remembered),
            "sources": [{k: v for k, v in src.items() if k != "text"}
                        for src in result["sources"]]}


@router.get("/research/papers")
def research_papers() -> dict:
    return {"papers": research_svc.list_papers()}


@router.get("/research/papers/{paper_id}")
def research_paper(paper_id: int) -> dict:
    paper = research_svc.get_paper(paper_id)
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return paper


@router.get("/research/papers/{paper_id}/pdf")
def research_paper_pdf(paper_id: int):
    """Download this user's paper as a PDF. Login required (middleware)
    and another user's paper is a 404, never a leak."""
    found = research_svc.get_paper_pdf(paper_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    path, topic = found
    return Response(content=path.read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition":
                             f'attachment; filename="{path.name}"'})


@router.get("/dictionary/{word}")
def dictionary_lookup(word: str, lang: str = "en") -> dict:
    try:
        return dict_svc.lookup(word, lang=lang)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class ThreadRequest(BaseModel):
    title: str = "New chat"


@router.get("/conversations")
def conversations_list() -> dict:
    return {"conversations": conv_svc.list_threads()}


@router.post("/conversations", status_code=201)
def conversations_create(req: ThreadRequest) -> dict:
    return conv_svc.create_thread(req.title)


@router.patch("/conversations/{conversation_id}")
def conversations_rename(conversation_id: int, req: ThreadRequest) -> dict:
    if not conv_svc.rename_thread(conversation_id, req.title):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"id": conversation_id, "title": req.title}


@router.delete("/conversations/{conversation_id}")
def conversations_delete(conversation_id: int) -> dict:
    if not conv_svc.delete_thread(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"deleted": conversation_id}


@router.get("/chat/history")
def chat_history(limit: int = 100, conversation_id: int | None = None) -> dict:
    cid = conv_svc.resolve_thread(conversation_id)
    return {"history": conv_svc.recent_history(limit=limit, conversation_id=cid),
            "summary": conv_svc.get_summary(cid), "conversation_id": cid}


@router.delete("/chat/history")
def clear_chat_history(conversation_id: int | None = None) -> dict:
    deleted = conv_svc.clear_history(conversation_id)
    if deleted < 0:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"deleted": deleted}


@router.get("/memory")
def get_memory(category: str | None = None, q: str | None = None, limit: int = 100) -> dict:
    """List memories, or semantic-search them with ``?q=...``.

    With ``q`` the results are ranked by similarity (each carries a
    ``score``); without it, newest first. ``category`` filters both.
    Phase 10: searches are cached for a few seconds; any memory write
    invalidates the cache, so a search never misses a just-added memory.
    """
    if category is not None and category not in VALID_CATEGORIES:
        raise HTTPException(status_code=422, detail=f"invalid category {category!r}")
    if q and q.strip():
        cache_key = f"memory:{current_user_id.get()}:{category}:{q.strip()}:{limit}"
        cached = security.memory_search_cache.get(cache_key)
        if cached is not None:
            return {"memories": cached}
        result = list_memories(category, limit=limit, q=q)
        security.memory_search_cache.set(cache_key, result)
        return {"memories": result}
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
    security.memory_search_cache.clear()
    _chat_cache.clear()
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
    security.memory_search_cache.clear()
    _chat_cache.clear()
    return result


@router.delete("/memory/{memory_id}")
def remove_memory(memory_id: int) -> dict:
    if not delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="memory not found")
    security.memory_search_cache.clear()
    _chat_cache.clear()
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
            _copy_capped(audio.file, tmp, max_bytes)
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


@router.post("/voice/wake-check")
def voice_wake_check(audio: UploadFile = File(...)) -> dict:
    """Foreground wake word: short clip -> transcript + detected.
    True always-on needs a custom openWakeWord model (not bundled)."""
    from services.voice import is_wake_phrase
    result = transcribe_audio(audio=audio)
    transcript = (result.get("text") or "").strip()
    return {"transcript": transcript, "detected": is_wake_phrase(transcript),
            "phrase": "Hey Digital You"}


@router.post("/voice/speak")
def speak(req: SpeakRequest) -> Response:
    """Synthesise text to WAV with local Piper. 503 with a clear message
    when Piper or the voice model is not installed."""
    wav_bytes, reason = speak_text(req.text, lang=req.lang)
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


@router.post("/voice/chat")
def voice_chat(audio: UploadFile = File(...), language: str | None = None,
               speak: bool = True, conversation_id: int | None = None) -> dict:
    """One round trip: audio -> transcript -> answer -> spoken reply.

    Returns {transcript, language, reply, source, audio_base64 (WAV or
    null), timings_ms {transcribe, answer, tts, total}}. The app shows
    the transcript + reply and plays the audio automatically.
    """
    import base64 as _b64
    import time as _time
    t0 = _time.time()
    # Reuse transcribe endpoint logic by calling it directly.
    result = transcribe_audio(audio=audio, language=language)
    t_transcribe = _time.time()
    transcript = (result.get("text") or "").strip()
    if not transcript:
        return {"transcript": "", "language": result.get("language"),
                "reply": "I could not hear that. Please tap the mic and speak again.",
                "source": "voice", "audio_base64": None,
                "timings_ms": {"transcribe": int((t_transcribe - t0) * 1000),
                               "answer": 0, "tts": 0,
                               "total": int((_time.time() - t0) * 1000)}}
    cid = conv_svc.resolve_thread(conversation_id)
    routed = chat_router.route(transcript, status_fn=status)
    if routed:
        if routed.pop("clear_chat", False):
            conv_svc.clear_history(cid)
        reply, source = routed["reply"], routed["source"]
        extra = {k: routed[k] for k in ("image_base64", "image_kind", "remembered") if k in routed}
        remembered = routed.get("remembered", [])
    elif detect_image_request(transcript):
        kind = detect_image_request(transcript)
        img = generate_image(transcript, kind=kind)
        reply = img.get("reply", "Image ready.")
        extra = {"image_base64": img.get("image_base64"), "image_kind": kind}
        source = "local-image"
    else:
        remembered = conv_svc.auto_remember(transcript)
        prov = linked_svc.provider_chat(transcript, history=conv_svc.recent_history(10, conversation_id=cid) or None)
        if prov and not prov.get("error"):
            reply, source, extra = prov["reply"], prov.get("source", "provider"), {}
        else:
            ans = answer(transcript, voice=True, history=conv_svc.recent_history(10, conversation_id=cid) or None)
            reply, source, extra = ans["reply"], ans["source"], {
                "memory_used": ans.get("memory_used"), "memory_ids": ans.get("memory_ids")}
    reply = format_answer(reply)
    conv_svc.save_turn("user", transcript, cid)
    conv_svc.save_turn("assistant", reply, cid)
    t_answer = _time.time()
    audio_b64 = None
    tts_error = None
    if speak:
        wav, reason = speak_text(strip_markdown(reply))
        if wav:
            audio_b64 = _b64.b64encode(wav).decode()
        else:
            tts_error = reason
    t_end = _time.time()
    return {"transcript": transcript, "language": result.get("language"),
            "reply": reply, "source": source, "audio_base64": audio_b64,
            "tts_error": tts_error, "remembered": locals().get("remembered", []), "conversation_id": cid, **extra,
            "timings_ms": {"transcribe": int((t_transcribe - t0) * 1000),
                           "answer": int((t_answer - t_transcribe) * 1000),
                           "tts": int((t_end - t_answer) * 1000),
                           "total": int((t_end - t0) * 1000)}}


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
            detail=f"unsupported video format {ext!r}. Please use MP4, MOV, MKV, WEBM, 3GP, AVI or M4V.",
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
            _copy_capped(video.file, tmp, max_bytes)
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
        # Background processing: return now, app polls GET /videos/{id}.
        # Long videos no longer block/timeout the upload request.
        from services.video import process_upload_background
        process_upload_background(record["id"], current_user_id.get())
        return get_video(record["id"]) or record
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
    env = {i["platform"]: i for i in list_statuses()}
    merged = []
    for item in linked_svc.list_apps():
        base = env.get(item["platform"], {})
        env_configured = bool(base.get("configured", False))
        # "configured" means THIS user saved their own key in the app.
        # A server .env key is reported separately so it never looks
        # like the user's own linked account.
        merged.append({"api_name": "", "description": "", "can_do": [], "cannot_do": [], "requires": [], "sending_enabled": False, **base, **item,
                       "configured": item["configured"],
                       "own_configured": item["configured"],
                       "env_configured": env_configured,
                       "source": "your saved key" if item["configured"] else ("server settings (.env)" if env_configured else "none"),
                       "source_label": ("Connected with your saved key" if item["configured"]
                                        else ("Server key is set, but you have not saved your own key" if env_configured
                                              else "Not connected"))})
    return {"integrations": merged}


class IntegrationSaveRequest(BaseModel):
    fields: dict = {}


class WhatsAppTestSendRequest(BaseModel):
    to: str = Field(min_length=5, max_length=20)
    message: str = Field(default="Digital You test message", max_length=1000)


@router.post("/integrations/{platform}")
def save_integration(platform: str, req: IntegrationSaveRequest) -> dict:
    _require("integrations")
    try:
        result = linked_svc.save_app(platform, req.fields)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    log_audit(platform, "save", "saved")
    return result


@router.delete("/integrations/{platform}")
def delete_integration(platform: str) -> dict:
    _require("integrations")
    if platform not in linked_svc.APPS:
        raise HTTPException(status_code=404, detail=f"unknown platform {platform!r}")
    deleted = linked_svc.delete_app(platform)
    log_audit(platform, "disconnect", "deleted" if deleted else "not_configured")
    return {"platform": platform, "disconnected": deleted}


@router.post("/integrations/whatsapp/send-test")
def whatsapp_send_test(req: WhatsAppTestSendRequest) -> dict:
    _require("integrations")
    try:
        result = linked_svc.whatsapp_send_test(req.to, req.message)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    log_audit("whatsapp", "send_test", "sent" if result["sent"] else "failed")
    return result


class AiProviderSaveRequest(BaseModel):
    api_key: str = Field(min_length=1, max_length=500)
    model: str | None = None


class AiProviderSelectRequest(BaseModel):
    provider: str


@router.get("/ai-providers")
def get_ai_providers() -> dict:
    return linked_svc.list_providers()


@router.post("/ai-providers/select")
def select_ai_provider(req: AiProviderSelectRequest) -> dict:
    _require("ai_keys")
    try:
        _chat_cache.clear()
        return {"selected": linked_svc.select_provider(req.provider)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/ai-providers/{provider}")
def save_ai_provider(provider: str, req: AiProviderSaveRequest) -> dict:
    _require("ai_keys")
    try:
        _chat_cache.clear()
        return linked_svc.save_provider(provider, req.api_key, req.model)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/ai-providers/{provider}")
def delete_ai_provider(provider: str) -> dict:
    _require("ai_keys")
    if provider not in linked_svc.PROVIDERS:
        raise HTTPException(status_code=404, detail=f"unknown provider {provider!r}")
    return {"provider": provider, "deleted": linked_svc.delete_provider(provider)}


@router.post("/ai-providers/{provider}/test")
def test_ai_provider(provider: str) -> dict:
    _require("ai_keys")
    if provider not in linked_svc.PROVIDERS:
        raise HTTPException(status_code=404, detail=f"unknown provider {provider!r}")
    return linked_svc.test_provider(provider)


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
    if platform in linked_svc.APPS and linked_svc.get_app_creds(platform):
        result = {**linked_svc.test_app(platform), "source": "your saved key"}
    elif platform in linked_svc.APPS and not _integration_or_404(platform).is_configured():
        result = linked_svc.test_app(platform)  # clear save-first message
    else:
        from services.auth_users import is_super_admin
        if current_user_id.get() != 0 and not is_super_admin(current_user_id.get()):
            result = linked_svc.test_app(platform)
            log_audit(platform, "test", result.get("status", "unknown"))
            return result
        connector = _integration_or_404(platform)
        result = {**connector.test_connection(),
                  "source": "server settings (.env)"}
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
    from services.auth_users import is_super_admin
    if current_user_id.get() != 0 and not is_super_admin(current_user_id.get()):
        raise HTTPException(status_code=403, detail="Server (.env) accounts belong to the owner, Yasir. Link your own app in Link your apps.")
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
    # Image/diagram requests inside task mode must still return an
    # image — route them before the task planner (loly bug: task mode
    # me "network diagram banao" sirf text deta tha, image nahi).
    kind = detect_image_request(req.instruction)
    if kind:
        result = generate_image(req.instruction, kind=kind)
        if result.get("ok"):
            return {
                "id": 0, "instruction": req.instruction, "language": "roman_urdu",
                "plan": [{"type": "image_generation", "status": "done"}],
                "final_answer": result["reply"], "status": "done",
                "image_base64": result["image_base64"], "image_kind": kind,
            }
    conv_svc.auto_remember(req.instruction)
    history = (
        [{"role": t.role, "content": t.content} for t in req.history]
        if req.history else None
    )
    try:
        result = run_task(req.instruction, history=history)
        conv_svc.save_turn("user", req.instruction)
        conv_svc.save_turn("assistant", result.get("final_answer", ""))
        return result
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


@router.get("/reminders")
def reminders_list(status: str | None = "pending") -> dict:
    return {"reminders": list_reminders(status=status)}


@router.post("/reminders/{reminder_id}/done")
def reminder_done(reminder_id: int) -> dict:
    from services.tasks import set_reminder_status
    if not set_reminder_status(reminder_id, "done"):
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return {"done": reminder_id}


@router.delete("/reminders/{reminder_id}")
def reminder_delete(reminder_id: int) -> dict:
    from services.tasks import delete_reminder
    if not delete_reminder(reminder_id):
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return {"deleted": reminder_id}


@router.get("/briefing")
def briefing() -> dict:
    from services.tasks import daily_briefing
    return daily_briefing()


@router.get("/app/version")
def app_version() -> dict:
    """Auto-update check: latest app version + download link."""
    return {"latest_version": settings.app_latest_version,
            "download_url": settings.app_download_url,
            "notes": settings.app_update_notes}


@router.get("/offline/pack")
def offline_pack(limit: int = 2000) -> dict:
    """Offline pack for the phone: corpus subset + dictionary seed,
    cached on the phone so common questions answer with no internet."""
    from services.memory_service import list_memories
    rows = list_memories("educational", limit=max(1, min(limit, 5000)))
    qa = []
    for r in rows:
        content = r["content"]
        qpos = content.find("? ")
        if 0 < qpos < 220:
            qa.append({"q": content[:qpos + 1], "a": content[qpos + 2:]})
        elif len(content) > 40:
            qa.append({"q": content[:80], "a": content})
    dictionary = []
    try:
        seed, _rev = dict_svc._seed()
        dictionary = [{"word": w, "urdu": u} for w, u in list(seed.items())[:1000]]
    except Exception:
        pass
    return {"qa": qa, "dictionary": dictionary, "count": len(qa)}


class NetToolRequest(BaseModel):
    host: str = ""
    port: int = 0
    cidr: str = ""


@router.post("/nettools/ping")
def net_ping(req: NetToolRequest) -> dict:
    _require("nettools")
    from services import nettools
    try:
        result = nettools.ping(req.host)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {**result, "reply": nettools.format_result("ping", result)}


@router.post("/nettools/port")
def net_port(req: NetToolRequest) -> dict:
    _require("nettools")
    from services import nettools
    try:
        result = nettools.port_check(req.host, req.port)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {**result, "reply": nettools.format_result("port", result)}


@router.post("/nettools/subnet")
def net_subnet(req: NetToolRequest) -> dict:
    _require("nettools")
    from services import nettools
    try:
        result = nettools.subnet_calc(req.cidr)
    except Exception:
        raise HTTPException(status_code=422,
                            detail="Give a subnet like 192.168.1.0/24")
    return {**result, "reply": nettools.format_result("subnet", result)}


class DocGenRequest(BaseModel):
    kind: str = "report"  # letter | invoice | quotation | report
    title: str = ""
    details: str = Field(min_length=1, max_length=8000)


@router.post("/documents/generate", status_code=201)
def documents_generate(req: DocGenRequest) -> dict:
    _require("documents")
    from services import docgen
    doc = docgen.create_document(req.kind, req.title, req.details)
    return {"id": doc["id"], "kind": doc["kind"], "title": doc["title"],
            "markdown": doc["markdown"],
            "pdf_url": f"/api/documents/generated/{doc['id']}.pdf",
            "md_url": f"/api/documents/generated/{doc['id']}.md"}


@router.get("/documents/generated/{doc_id}.{fmt}")
def documents_generated_file(doc_id: int, fmt: str):
    from services import docgen
    if fmt not in ("pdf", "md"):
        raise HTTPException(status_code=404, detail="Not found.")
    path = docgen.document_file(doc_id, fmt)
    if path is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return Response(content=path.read_bytes(),
                    media_type="application/pdf" if fmt == "pdf" else "text/markdown",
                    headers={"Content-Disposition":
                             f'attachment; filename="{path.name}"'})


@router.post("/vision/ask")
async def vision_ask(image: UploadFile = File(...),
                     question: str = Form("What is in this photo?")) -> dict:
    _require("vision")
    from services import vision as vision_svc
    data = await image.read(15 * 1024 * 1024 + 1)
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Photo is too large (max 15 MB).")
    return vision_svc.ask_photo(data, question,
                                mime=image.content_type or "image/jpeg")


@router.get("/auth/users")
def auth_users_list() -> dict:
    from services.auth_users import is_admin, list_users
    if not is_admin(current_user_id.get()):
        raise HTTPException(status_code=403, detail="Owner only.")
    return {"users": list_users()}


class RoleRequest(BaseModel):
    role: str = "family"  # owner | family | limited


@router.post("/auth/users/{user_id}/role")
def auth_set_role(user_id: int, req: RoleRequest) -> dict:
    from services.auth_users import is_admin, set_role
    if not is_admin(current_user_id.get()):
        raise HTTPException(status_code=403, detail="Owner only.")
    if not set_role(user_id, req.role):
        raise HTTPException(status_code=422, detail="Role must be family, limited or kids (owner is Yasir only).")
    return {"user_id": user_id, "role": req.role}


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
    raw = document.file.read(max_bytes + 1)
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
    doc_dir = doc_dir / str(current_user_id.get())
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


# --- Security, backup & erase (Phase 10) -------------------------------------


class TokenStoreRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=8192)


class BackupImportRequest(BaseModel):
    backup: dict
    confirm: bool = False


class EraseRequest(BaseModel):
    confirm: bool = False


@router.get("/security/status")
def get_security_status() -> dict:
    """Security at a glance — no secrets, no token values, ever."""
    enc = security.encryption_status()
    counts = data_counts()
    return {
        "app": "digital-you",
        "version": "1.4.2",
        "phase": "11",
        "encryption_enabled": enc["enabled"],
        "encryption_key_source": enc["key_source"],
        "encryption_key_file_exists": enc["key_file_exists"],
        "backup_available": sum(counts.values()) > 0,
        "data_counts": counts,
        "rate_limit_max_requests": security.rate_limiter.max_requests,
        "rate_limit_window_seconds": security.rate_limiter.window_seconds,
        "security_cache_ttl_seconds": settings.security_cache_ttl_seconds,
        "max_request_bytes": settings.max_request_bytes,
        "tokens_stored": len(security.list_token_names()),
        "security_audit_events": security.count_security_events(),
    }


@router.get("/security/audit")
def get_security_audit(limit: int = 100) -> dict:
    """Security audit log, newest first. Actions only — no values,
    no message bodies."""
    return {"audit": security.list_security_events(limit=max(1, min(limit, 500)))}


@router.get("/security/tokens")
def get_stored_tokens() -> dict:
    """Stored token *names* only. Values are never listed or returned."""
    return {"tokens": security.list_token_names()}


@router.post("/security/tokens", status_code=201)
def store_a_token(req: TokenStoreRequest) -> dict:
    """Store one token, encrypted at rest (Fernet, 0600 file). The
    value is never logged and never returned."""
    try:
        result = security.store_token(req.name, req.value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    security.log_security_event("token_stored", f"name={result['name']}")
    return result


@router.delete("/security/tokens/{name}")
def delete_a_token(name: str) -> dict:
    if not security.delete_token(name):
        raise HTTPException(status_code=404, detail="token not found")
    security.log_security_event("token_deleted", f"name={name}")
    return {"deleted": name}


@router.post("/backup/export")
def export_backup() -> Response:
    """Download a local JSON backup: memories, personality samples,
    responder settings, reminders, documents, video metadata. It
    never contains tokens or secrets (keys are scrubbed at any depth).
    Keep the file somewhere safe — it holds your own data in plain
    text. Rate-limited (sensitive endpoint)."""
    payload = build_backup()
    filename = (
        "digital-you-backup-"
        + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        + ".json"
    )
    security.log_security_event(
        "backup_export", f"memories={len(payload['memories'])} samples={len(payload['personality_samples'])}"
    )
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/backup/import")
def import_a_backup(req: BackupImportRequest) -> dict:
    """Restore a backup (merge — re-importing never doubles memories).
    Requires ``{"confirm": true}``; without it, 400 and nothing
    changes. A bad format or version is 400 too. Video *files* are
    not in a backup (metadata only), so videos are reported as
    ``videos_noted``, not restored."""
    try:
        counts = import_backup(req.backup, req.confirm)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "imported": counts,
        "note": "Video files are not in a backup — only their metadata. Re-add videos from the phone if needed.",
    }


@router.delete("/data/erase")
def erase_data(req: EraseRequest) -> dict:
    """Delete ALL local user data (memories, personality, videos,
    responder data, tasks, reminders, documents, audit logs).
    Requires ``{"confirm": true}``; without it, 400 and nothing is
    deleted. Tokens and the encryption key are kept — delete them
    explicitly in Settings for a full reset."""
    try:
        return erase_all_data(req.confirm)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Business / life / backup endpoints ---------------------------------------
from fastapi.responses import Response as _Response


@router.get("/expenses/report")
def expenses_report(period: str = "month") -> dict:
    if period not in ("today", "month"):
        raise HTTPException(status_code=422, detail="period must be today or month")
    from services.business import expense_report
    return expense_report(period)


@router.get("/customers")
def customers_list() -> dict:
    from services.business import list_customers
    return {"customers": list_customers()}


@router.get("/stock")
def stock_list(low: bool = False) -> dict:
    from services.business import list_stock
    return {"stock": list_stock(low_only=low), "low": list_stock(low_only=True)}


@router.get("/appointments")
def appointments_list() -> dict:
    from services.business import list_appointments
    return {"appointments": list_appointments()}


@router.get("/meetings")
def meetings_list() -> dict:
    from services.business import list_meetings
    return {"meetings": list_meetings()}


class MeetingRequest(BaseModel):
    title: str = Field(default="Meeting", max_length=200)
    transcript: str = Field(default="", max_length=50000)


@router.post("/meetings")
def meetings_create(payload: MeetingRequest) -> dict:
    from services.business import save_meeting
    return save_meeting(payload.title or "Meeting", payload.transcript)


@router.get("/health-record")
def health_record() -> dict:
    from services.life import health_summary
    return {"markdown": health_summary()}


@router.get("/usage")
def usage() -> dict:
    from services.life import usage_report
    return usage_report()


@router.get("/backup")
def backup_download() -> _Response:
    from services.life import backup_zip
    return _Response(content=backup_zip(), media_type="application/zip",
                     headers={"Content-Disposition":
                              "attachment; filename=digital-you-backup.zip"})


@router.post("/backup/restore")
async def backup_restore(file: UploadFile = File(...)) -> dict:
    from services.life import restore_zip
    raw = await file.read(25 * 1024 * 1024 + 1)
    try:
        counts = restore_zip(raw)
    except Exception:
        raise HTTPException(status_code=400,
                            detail="That file is not a Digital You backup zip.")
    return {"restored": counts}


# --- Super admin (yasir only): training from all users ------------------------
@router.get("/admin/training")
def admin_training(q: str = "", kind: str = "") -> dict:
    from services.admin_training import list_training
    try:
        return {"items": list_training(query=q, kind=kind)}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/admin/training/{table}/{item_id}/approve")
def admin_training_approve(table: str, item_id: int) -> dict:
    from services.admin_training import require_super_admin
    try:
        require_super_admin()
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {"approved": True, "table": table, "id": item_id,
            "note": "Kept as training."}


@router.delete("/admin/training/{table}/{item_id}")
def admin_training_delete(table: str, item_id: int) -> dict:
    from services.admin_training import delete_training
    try:
        deleted = delete_training(table, item_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {"deleted": deleted, "table": table, "id": item_id}
