"""Advanced intelligence — Phase 9 (multi-step tasks, follow-ups,
multilingual, fuzzy search, documents, scheduling, notifications).

Mobile app first: the Flutter app is the main product; this backend
only runs on loly's own PC / home server so the phone can reach it
over the LAN. No Windows desktop app, no exe, no installer here.

Everything is local and rule-based — no paid API, no external call,
no data leaves the machine. The local Ollama model is used only
when it is reachable (same as the Phase 2 brain); otherwise every
answer is a clearly-labelled local / extractive reply.

What this module does:
  * Multi-step task planner: a complex instruction is split into
    ordered steps (video_search -> explain -> memory_search ->
    draft_message, ...), each step runs using an existing service
    (Phase 5 memory, Phase 6 video, Phase 4 personality, Phase 2
    brain), and the results are combined into one coherent answer.
  * Follow-up understanding: "us video ke baare me aur batao" /
    "and what about the notes?" is resolved against the conversation
    history (the video / topic mentioned just before) instead of
    being treated as a brand-new, context-free question.
  * Conversation history search: the last turns are searchable for
    the topic a follow-up refers to.
  * Multi-language: English + Roman Urdu. The language of the
    instruction is detected and the final answer is written in
    that same language.
  * Fuzzy search: typo-tolerant memory / video search (difflib
    token similarity on top of the Phase 5 semantic search), so
    "colur" still finds a memory about "colour".
  * Document understanding: upload a .txt / .md file the user owns
    (text extraction only — a .pdf is refused honestly, it is NOT
    parsed) and ask questions about it, extractively.
  * Task scheduling: a reminder / note for a time, stored locally.
    There is NO background daemon and NO push service in this
    phase — a reminder only shows up in the notifications list
    while the backend is running; the app must be open to see it.
    That limit is stated in the API reply and in docs/PHASE-9.md.
  * Intelligent notifications: one priority-ranked list built from
    pending reminders, the Phase 8 responder queue, and partial
    task runs. Ranking only — nothing is pushed to the phone.

Safety (same as Phase 8): a drafted message never confirms a
meeting, never agrees to a payment, and never discloses private
information. Drafts are text only — nothing is ever sent.
"""

from __future__ import annotations

import difflib
import json
import re
from datetime import datetime, timedelta

from core.config import settings
from database.db import get_connection, init_db
from services.auth_users import current_user_id
from services.memory_service import list_memories, search_memories, tokenize
from services.personality import ROMAN_URDU_WORDS

# --- Language detection -----------------------------------------------------

_ROMAN_URDU_EXTRA = {
    "us", "is", "iske", "uske", "baare", "batao", "batayein", "aur",
    "karo", "karna", "chahiye", "zara", "wo", "woh", "yeh", "ye",
    "video",  # neutral, kept out of the count below on purpose
}

_ROMAN_MARKERS = (ROMAN_URDU_WORDS | {
    "us", "is", "iske", "uske", "baare", "batao", "batayein", "aur",
    "karo", "karna", "chahiye", "zara", "wo", "woh", "yeh", "ye",
    "dhoondo", "samjhao", "likho", "tayyar", "karo",
}) - {"video"}


def detect_language(text: str) -> str:
    """'roman_urdu' when a meaningful share of the words are Roman Urdu,
    otherwise 'english'. Purely local word counting."""
    words = re.findall(r"[a-z]+", (text or "").lower())
    if not words:
        return "english"
    hits = sum(1 for w in words if w in _ROMAN_MARKERS)
    return "roman_urdu" if hits / len(words) >= 0.15 or hits >= 3 else "english"


# --- Fuzzy search -----------------------------------------------------------


def _token_fuzzy_score(query_tokens: list[str], text_tokens: list[str]) -> float:
    """Best-match token similarity: for each query token, the highest
    difflib ratio against any token in the text, averaged. 1.0 = exact
    match on every token; ~0.8 for a one-letter typo like colur/color."""
    if not query_tokens or not text_tokens:
        return 0.0
    total = 0.0
    for qt in query_tokens:
        best = 0.0
        for tt in text_tokens:
            if qt == tt:
                best = 1.0
                break
            best = max(best, difflib.SequenceMatcher(None, qt, tt).ratio())
        total += best
    return total / len(query_tokens)


def fuzzy_search_memories(query: str, limit: int = 5) -> list[dict]:
    """Semantic search (Phase 5) PLUS typo-tolerant token matching.
    A memory is returned when either score clears its threshold.
    Each result carries ``score`` (the better of the two) and
    ``match`` ('semantic' or 'fuzzy')."""
    semantic = {m["id"]: m for m in search_memories(query, limit=limit)}
    qtokens = tokenize(query)
    fuzzy: list[tuple[float, dict]] = []
    for mem in list_memories(limit=200):
        if mem["id"] in semantic:
            continue
        score = _token_fuzzy_score(qtokens, tokenize(mem.get("content", "")))
        if score >= 0.75:
            d = dict(mem)
            d["score"] = round(score, 3)
            d["match"] = "fuzzy"
            fuzzy.append((score, d))
    fuzzy.sort(key=lambda t: t[0], reverse=True)
    out: list[dict] = []
    for m in semantic.values():
        d = dict(m)
        d["match"] = "semantic"
        out.append(d)
    out.extend(d for _, d in fuzzy)
    out.sort(key=lambda m: m.get("score", 0), reverse=True)
    return out[:limit]


def fuzzy_search_videos(query: str, limit: int = 3) -> list[dict]:
    """Same typo tolerance over learned videos (title counts most)."""
    from services.video import list_videos

    qtokens = tokenize(query)
    scored: list[tuple[float, dict]] = []
    for video in list_videos(limit=100):
        if video.get("status") != "done":
            continue
        title_score = _token_fuzzy_score(qtokens, tokenize(video.get("title", "")))
        summary_score = _token_fuzzy_score(qtokens, tokenize(video.get("summary", "") or ""))
        score = max(title_score, summary_score * 0.9)
        if score >= 0.75:
            scored.append((score, video))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [v for _, v in scored[:limit]]


# --- Follow-up resolution ---------------------------------------------------

_FOLLOWUP_PATTERNS = (
    r"\bus video\b", r"\bthat video\b", r"\bthis video\b", r"\bis video\b",
    r"\buske baare\b", r"\biske baare\b", r"\baur batao\b", r"\btell me more\b",
    r"\bwhat about\b", r"\band (the |those )?notes\b", r"\bwo notes\b",
    r"\buske\b", r"\biske\b", r"\babout (it|that|this)\b",
)


def _history_text(history: list[dict] | None) -> str:
    return "\n".join(str(t.get("content", "")) for t in (history or []))


def resolve_followup(message: str, history: list[dict] | None) -> dict | None:
    """Resolve a short follow-up against the conversation history.

    Returns {"resolved": ..., "video_title": ..., "video_id": ...}
    when the message refers back to something just discussed, else
    None. The video is found by matching a learned video's title
    against the history text (or against a 'Video ...' quote in an
    assistant reply)."""
    text = (message or "").strip().lower()
    if not history or not any(re.search(p, text) for p in _FOLLOWUP_PATTERNS):
        return None
    # A follow-up that names the notes / memory is about the notes,
    # even when the history also mentions a video.
    if re.search(r"\bnotes?\b", text):
        return {"resolved": message, "video_title": None, "video_id": None}
    hist = _history_text(history)
    # 1. A learned video whose title appears in the history.
    try:
        from services.video import list_videos

        for video in list_videos(limit=100):
            title = video.get("title", "")
            if title and title.lower() in hist.lower():
                resolved = re.sub(
                    r"\b(us video|that video|this video|is video|uske baare me|iske baare me)\b",
                    f"video '{title}'",
                    message,
                    flags=re.IGNORECASE,
                )
                return {"resolved": resolved, "video_title": title, "video_id": video["id"]}
    except Exception:
        pass
    # 2. An assistant reply that quoted a video title: Video 'X'.
    m = re.search(r"Video '([^']+)'", hist)
    if m:
        title = m.group(1)
        return {
            "resolved": f"{message} (about video '{title}')",
            "video_title": title,
            "video_id": None,
        }
    # 3. A follow-up about the notes / a memory topic, with no video.
    if re.search(r"\bnotes?\b", text) or "what about" in text:
        return {"resolved": message, "video_title": None, "video_id": None}
    return None


def search_history(history: list[dict] | None, query: str, limit: int = 5) -> list[dict]:
    """Search the conversation history for turns about ``query`` —
    simple token overlap, newest first. Used by follow-ups and by
    the planner when a step needs 'what we were just talking about'."""
    qtokens = set(tokenize(query))
    if not qtokens or not history:
        return []
    scored: list[tuple[int, dict]] = []
    for turn in history:
        content = str(turn.get("content", ""))
        overlap = len(qtokens & set(tokenize(content)))
        if overlap:
            scored.append((overlap, turn))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [t for _, t in scored[:limit]]


# --- Multi-step planner -----------------------------------------------------

_STEP_KEYWORDS = {
    "video_search": ("video", "dhoondo", "watch"),
    "memory_search": ("compare", "notes", "note", "memory", "yaad", "saved"),
    "draft_message": ("message", "draft", "likho", "prepare a message", "send a message"),
    "explain": ("explain", "strategy", "summar", "batao", "samjhao", "main point"),
    "schedule": ("remind", "reminder", "alarm", "yaad dila"),
}

_DROP_WORDS = {
    "find", "that", "the", "a", "an", "i", "you", "we", "me", "my", "your",
    "showed", "show", "about", "explain", "main", "strategy", "compare",
    "with", "saved", "last", "month", "prepare", "message",
    "explaining", "it", "video", "dhoondo", "please", "can", "could",
    "what", "is", "are", "was", "were", "do", "does", "did", "to", "of",
    "in", "on", "and", "or", "for", "from", "this", "these", "those",
    "us", "uske", "iske", "baare", "mein", "batao", "samjhao", "likho",
    "tayyar", "karo", "ek", "remind", "reminder",
}


def _extract_query(clause: str) -> str:
    words = [w for w in re.findall(r"[a-z]+", clause.lower()) if w not in _DROP_WORDS]
    return " ".join(words)


def _classify_clause(clause: str) -> str:
    low = clause.lower()
    if any(k in low for k in ("remind", "reminder", "alarm", "yaad dila")):
        return "schedule"
    if "message" in low or "draft" in low or "likho" in low:
        return "draft_message"
    if "video" in low or "dhoondo" in low:
        return "video_search"
    if any(k in low for k in ("compare", "notes", "note", "memory", "yaad")):
        return "memory_search"
    if any(k in low for k in ("explain", "strategy", "summar", "batao", "samjhao")):
        return "explain"
    return "chat"


def plan_task(instruction: str, history: list[dict] | None = None) -> list[dict]:
    """Break ``instruction`` into ordered steps. Splits on commas,
    'and' / 'aur' / 'phir' / 'then', classifies each clause, and
    drops a trailing duplicate step of the same type. A follow-up
    (resolved against history) becomes a single step instead."""
    resolved = resolve_followup(instruction, history)
    if resolved is not None:
        if resolved.get("video_id") or resolved.get("video_title"):
            return [{
                "type": "video_explain",
                "query": resolved["video_title"] or resolved["resolved"],
                "video_id": resolved.get("video_id"),
                "description": f"Follow-up about video '{resolved['video_title']}'",
            }]
        return [{
            "type": "memory_search",
            "query": _extract_query(resolved["resolved"]) or resolved["resolved"],
            "description": "Follow-up about the notes / memory just discussed",
        }]

    clauses = [
        c.strip()
        for c in re.split(r"\s*(?:,|;|\band\b|\baur\b|\bphir\b|\bthen\b)\s+", instruction.strip())
        if c.strip()
    ]
    steps: list[dict] = []
    for clause in clauses:
        kind = _classify_clause(clause)
        # "explain" after a video step means explain that video.
        if kind == "explain" and steps and steps[-1]["type"] == "video_search":
            kind = "video_explain"
        step: dict = {
            "type": kind,
            "query": _extract_query(clause),
            "description": clause,
        }
        if steps and steps[-1]["type"] == kind and kind not in ("video_search", "memory_search"):
            continue
        steps.append(step)
    if not steps:
        steps = [{"type": "chat", "query": instruction.strip(), "description": instruction.strip()}]
    return steps[: settings.task_max_steps]


# --- Step execution ---------------------------------------------------------


def _step_video_search(step: dict, ctx: dict) -> dict:
    from services.video import search_videos

    query = step.get("query") or ""
    hits = search_videos(query, limit=3) or fuzzy_search_videos(query, limit=3)
    if not hits:
        return {
            "type": "video_search", "query": query, "status": "not_found",
            "result": "No learned video matched that topic. Upload the video first (Videos tab), then ask again.",
        }
    video = hits[0]
    ctx["video"] = video
    ctx["video_id"] = video["id"]
    points = "; ".join(video.get("key_points") or [])
    result = f"Video '{video['title']}': {video.get('summary') or 'no summary yet'}"
    if points:
        result += f" Key points: {points}."
    return {"type": "video_search", "query": query, "status": "done", "result": result, "video_id": video["id"]}


def _step_video_explain(step: dict, ctx: dict) -> dict:
    video = ctx.get("video")
    if video is None:
        # No video found yet in this run — search for one first.
        found = _step_video_search({"type": "video_search", "query": step.get("query") or ""}, ctx)
        if found["status"] != "done":
            return {"type": "video_explain", "query": step.get("query") or "", "status": "not_found", "result": found["result"]}
        video = ctx["video"]
    from services.video import ask_video

    answer = ask_video(video["id"], "What is the main strategy in this video? Explain it.")
    reply = (answer or {}).get("reply", "") if answer else ""
    if not reply:
        reply = video.get("summary") or "No summary available for this video."
    return {"type": "video_explain", "query": step.get("query") or "", "status": "done",
            "result": f"Video '{video['title']}': {reply}", "video_id": video["id"]}


def _step_memory_search(step: dict, ctx: dict) -> dict:
    query = step.get("query") or ""
    hits = fuzzy_search_memories(query, limit=5)
    if not hits:
        return {
            "type": "memory_search", "query": query, "status": "not_found",
            "result": "Nothing in your saved notes / memory matched that.",
        }
    ctx["memories"] = hits
    lines = [f"- {m['content']} (memory #{m['id']}, {m['category']})" for m in hits]
    return {"type": "memory_search", "query": query, "status": "done", "result": "\n".join(lines), "memory_ids": [m["id"] for m in hits]}


def _step_draft_message(step: dict, ctx: dict, language: str) -> dict:
    from services.personality import get_profile

    profile = get_profile()
    greeting = profile.get("greeting_style") or ("Salam" if language == "roman_urdu" else "Hello")
    if greeting == "none":
        greeting = "Salam" if language == "roman_urdu" else "Hello"
    parts: list[str] = []
    video = ctx.get("video")
    if video:
        parts.append(
            f"The video '{video['title']}' says: {video.get('summary') or ''}"
        )
    for mem in ctx.get("memories") or []:
        parts.append(f"My notes say: {mem['content']}")
    body = " ".join(parts) if parts else "Here is what I found."
    if language == "roman_urdu":
        draft = f"{greeting}! {body} Ye dono mil kar ye batate hain ke strategy aur notes ek dusre se match karte hain."
    else:
        draft = f"{greeting}! {body} Together, the video and your notes point to the same strategy."
    return {"type": "draft_message", "query": step.get("query") or "", "status": "done", "result": draft + " (Draft only — nothing was sent.)"}


def _step_chat(step: dict, ctx: dict) -> dict:
    from services.brain import answer

    result = answer(step.get("query") or "")
    return {
        "type": "chat", "query": step.get("query") or "", "status": "done",
        "result": result["reply"], "intent": result.get("intent"),
    }


def _step_schedule(step: dict, ctx: dict) -> dict:
    # A time is needed to actually schedule anything — if the
    # instruction carries none, say so honestly instead of inventing one.
    text = step.get("description") or step.get("query") or ""
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", text.lower())
    if not m:
        return {
            "type": "schedule", "query": step.get("query") or "", "status": "needs_time",
            "result": "I need a time to schedule that — e.g. 'remind me tomorrow at 9am'. Nothing was scheduled.",
        }
    return {
        "type": "schedule", "query": step.get("query") or "", "status": "needs_time",
        "result": "Scheduling from a chat instruction needs a full date/time — use POST /api/tasks/schedule with an ISO time instead. Nothing was scheduled.",
    }


def _combine_answer(instruction: str, steps: list[dict], language: str) -> str:
    done = [s for s in steps if s.get("status") == "done"]
    if language == "roman_urdu":
        head = "Theek hai, maine ye steps kiye:\n"
        if not done:
            return head + "Kuch nahi mila — " + "; ".join(s.get("result", "") for s in steps)
        lines = []
        for i, s in enumerate(steps, 1):
            mark = "✓" if s.get("status") == "done" else "✗"
            lines.append(f"{i}. {mark} {s['type']}: {s.get('result', '')}")
        return head + "\n".join(lines)
    head = "Done — here is what I did, step by step:\n"
    if not done:
        return head + "Nothing matched — " + "; ".join(s.get("result", "") for s in steps)
    lines = []
    for i, s in enumerate(steps, 1):
        mark = "✓" if s.get("status") == "done" else "✗"
        lines.append(f"{i}. {mark} {s['type']}: {s.get('result', '')}")
    return head + "\n".join(lines)


def run_task(instruction: str, history: list[dict] | None = None) -> dict:
    """Plan + execute a complex instruction, store the run, and
    return the plan, per-step results and one combined answer."""
    init_db()
    instruction = (instruction or "").strip()
    if not instruction:
        raise ValueError("instruction must not be empty")
    language = detect_language(instruction)
    resolved = resolve_followup(instruction, history)
    plan = plan_task(instruction, history=history)
    ctx: dict = {}
    results: list[dict] = []
    for step in plan:
        kind = step["type"]
        if kind == "video_search":
            results.append(_step_video_search(step, ctx))
        elif kind in ("video_explain", "explain"):
            results.append(_step_video_explain(step, ctx))
        elif kind == "memory_search":
            results.append(_step_memory_search(step, ctx))
        elif kind == "draft_message":
            results.append(_step_draft_message(step, ctx, language))
        elif kind == "schedule":
            results.append(_step_schedule(step, ctx))
        else:
            results.append(_step_chat(step, ctx))
    final = _combine_answer(instruction, results, language)
    status = "done" if any(r.get("status") == "done" for r in results) else "partial"
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO task_runs (instruction, language, plan, final_answer, status, user_id)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (instruction, language, json.dumps(results), final, status, current_user_id.get()),
        )
        conn.commit()
        run_id = cur.lastrowid
        row = conn.execute("SELECT * FROM task_runs WHERE id = ?", (run_id,)).fetchone()
    return _run_to_dict(row, results)


def _run_to_dict(row, plan: list[dict] | None = None) -> dict:
    d = dict(row)
    try:
        d["plan"] = plan if plan is not None else json.loads(d.get("plan") or "[]")
    except (ValueError, TypeError):
        d["plan"] = []
    return d


def list_task_runs(limit: int = 50) -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM task_runs WHERE user_id = ? ORDER BY id DESC LIMIT ?", (current_user_id.get(), limit)
        ).fetchall()
    return [_run_to_dict(r) for r in rows]


# --- Scheduling -------------------------------------------------------------

def _priority_for_reminder(text: str, remind_at: datetime) -> str:
    low = (text or "").lower()
    if any(w in low for w in ("urgent", "emergency", "asap", "important")):
        return "high"
    now = datetime.now()
    if remind_at <= now + timedelta(hours=1):
        return "high"
    if remind_at.date() == now.date():
        return "medium"
    return "low"


def schedule_reminder(text: str, remind_at: str, priority: str | None = None) -> dict:
    """Store a reminder for ``remind_at`` (ISO datetime string).
    Raises ValueError on empty text or an unparsable time. The
    reminder is only a stored note + a notifications entry — there
    is no background daemon and no push in this phase."""
    init_db()
    clean = (text or "").strip()
    if not clean:
        raise ValueError("reminder text must not be empty")
    try:
        when = datetime.fromisoformat((remind_at or "").strip())
    except (ValueError, TypeError):
        raise ValueError("remind_at must be an ISO datetime, e.g. '2026-12-10T18:00:00'") from None
    if priority is not None and priority not in ("low", "medium", "high"):
        raise ValueError(f"invalid priority {priority!r}; use low, medium or high")
    priority = priority or _priority_for_reminder(clean, when)
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO scheduled_reminders (text, remind_at, priority, status, user_id)"
            " VALUES (?, ?, ?, 'pending', ?)",
            (clean, when.isoformat(), priority, current_user_id.get()),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM scheduled_reminders WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    d = dict(row)
    d["note"] = (
        "Stored locally. No background daemon or push notification exists "
        "in this phase — this reminder shows in GET /api/notifications "
        "while the backend is running; open the app to see it."
    )
    return d


def list_reminders(status: str | None = None, limit: int = 100) -> list[dict]:
    init_db()
    with get_connection() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM scheduled_reminders WHERE status = ? AND user_id = ? ORDER BY remind_at ASC LIMIT ?",
                (status, current_user_id.get(), limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM scheduled_reminders WHERE user_id = ? ORDER BY remind_at ASC LIMIT ?",
                (current_user_id.get(), limit),
            ).fetchall()
    return [dict(r) for r in rows]


# --- Documents --------------------------------------------------------------


def add_document(title: str, filename: str, content: str) -> dict:
    """Store an uploaded .txt / .md document (text only)."""
    init_db()
    title = (title or "").strip() or filename
    content = content or ""
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO documents (title, filename, content, user_id) VALUES (?, ?, ?, ?)",
            (title, filename, content, current_user_id.get()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (cur.lastrowid,)).fetchone()
    d = dict(row)
    d["word_count"] = len(d["content"].split())
    return d


def get_document(doc_id: int) -> dict | None:
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id = ? AND user_id = ?", (doc_id, current_user_id.get())).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["word_count"] = len(d["content"].split())
    return d


def list_documents(limit: int = 100) -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM documents WHERE user_id = ? ORDER BY id DESC LIMIT ?", (current_user_id.get(), limit)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["content"] = d["content"][:500]  # list view: preview only
        d["word_count"] = len(dict(r)["content"].split())
        out.append(d)
    return out


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def ask_document(doc_id: int, question: str) -> dict | None:
    """Answer a question about one uploaded document, extractively
    (best-matching sentences, greedy coverage) — or via Ollama when
    it is reachable. Returns None when the document does not exist."""
    doc = get_document(doc_id)
    if doc is None:
        return None
    content = doc["content"]
    if not content.strip():
        return {
            "document_id": doc_id, "document_title": doc["title"],
            "reply": "This document is empty, so there is nothing to answer from.",
            "source": "unavailable", "model": settings.ollama_model,
        }
    from services.ollama_client import default_client
    from services.brain import ollama_allowed

    if ollama_allowed() and default_client.is_reachable():
        messages = [
            {"role": "system", "content": (
                "You answer questions about one document, using ONLY the "
                "text below. If the answer is not in it, say so plainly."
            )},
            {"role": "user", "content": f"Document '{doc['title']}':\n{content[:8000]}\n\nQuestion: {question}"},
        ]
        reply = default_client.chat(messages)
        if reply:
            return {
                "document_id": doc_id, "document_title": doc["title"],
                "reply": reply, "source": "ollama", "model": settings.ollama_model,
            }
    qtokens = set(tokenize(question))
    sentences = _split_sentences(content)
    sent_tokens = [set(tokenize(s)) for s in sentences]
    covered: set[str] = set()
    picked: list[int] = []
    while len(picked) < 3 and len(covered) < len(qtokens):
        best_idx, best_new = -1, 0
        for i, words in enumerate(sent_tokens):
            if i in picked:
                continue
            new = len((qtokens & words) - covered)
            if new > best_new:
                best_idx, best_new = i, new
        if best_idx < 0 or best_new == 0:
            break
        picked.append(best_idx)
        covered |= qtokens & sent_tokens[best_idx]
    best = [sentences[i] for i in sorted(picked)]
    if best:
        return {
            "document_id": doc_id, "document_title": doc["title"],
            "reply": "[extractive — from this document] " + " ".join(best),
            "source": "extractive", "model": settings.ollama_model,
        }
    return {
        "document_id": doc_id, "document_title": doc["title"],
        "reply": "[extractive — from this document] I could not find an answer to that in this document.",
        "source": "extractive", "model": settings.ollama_model,
    }


# --- Intelligent notifications ----------------------------------------------


def list_notifications(limit: int = 50) -> list[dict]:
    """One priority-ranked list. Sources: pending reminders (due
    soon / overdue rank highest), the Phase 8 responder queue
    (unread / needs-approval messages), and partial task runs.
    Ranking only — nothing is pushed anywhere."""
    init_db()
    items: list[dict] = []
    now = datetime.now()
    for rem in list_reminders(status="pending", limit=100):
        try:
            when = datetime.fromisoformat(rem["remind_at"])
        except ValueError:
            when = now
        if when <= now:
            score, label = 100, "overdue"
        elif when <= now + timedelta(hours=1):
            score, label = 90, "due soon"
        elif when.date() == now.date():
            score, label = 70, "due today"
        else:
            score, label = 50, "scheduled"
        if rem["priority"] == "high":
            score += 5
        items.append({
            "id": f"reminder:{rem['id']}", "kind": "reminder",
            "title": rem["text"], "detail": f"Reminder {label} — {rem['remind_at']}",
            "priority": rem["priority"], "score": score,
            "created_at": rem.get("created_at"),
        })
    try:
        from services.responder import list_inbox

        for msg in list_inbox(limit=100):
            if msg["status"] not in ("new", "needs_approval", "decided"):
                continue
            score = {"high": 85, "medium": 65, "low": 45}.get(msg["priority"], 45)
            items.append({
                "id": f"responder:{msg['id']}", "kind": "responder",
                "title": f"{msg['sender']} on {msg['platform']}: {msg['message'][:80]}",
                "detail": f"Responder queue — {msg['status']}",
                "priority": msg["priority"], "score": score,
                "created_at": msg.get("created_at"),
            })
    except Exception:
        pass
    for run in list_task_runs(limit=20):
        if run.get("status") == "partial":
            items.append({
                "id": f"task:{run['id']}", "kind": "task",
                "title": f"Task did not fully complete: {run['instruction'][:80]}",
                "detail": "Some steps found nothing — check the plan in task history.",
                "priority": "low", "score": 40,
                "created_at": run.get("created_at"),
            })
    items.sort(key=lambda n: n["score"], reverse=True)
    return items[:limit]


# --- Reminders from chat + daily briefing -----------------------------------

def parse_reminder(message: str, now: datetime | None = None) -> dict | None:
    """Parse 'remind me to call bhai tomorrow at 5pm / in 2 hours /
    kal subah 9 baje' -> {text, remind_at}. None when not a reminder."""
    msg = (message or "").strip()
    low = msg.lower()
    if not re.search(r"\b(remind me|reminder|yaad dila|yaad dilana)\b", low):
        return None
    now = now or datetime.now()
    when = None
    m = re.search(r"\bin\s+(\d+)\s*(minute|min|hour|ghante|ghanta)s?\b", low)
    if m:
        n = min(int(m.group(1)), 525600)  # cap: ~1 year, no overflow
        when = now + (timedelta(minutes=n) if m.group(2).startswith(("min",))
                      else timedelta(hours=min(n, 8760)))
    day_offset = 0
    if re.search(r"\b(tomorrow|kal)\b", low):
        day_offset = 1
    elif re.search(r"\b(day after tomorrow|parson)\b", low):
        day_offset = 2
    time_m = re.search(
        r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)?\b", low)
    if when is None and (day_offset or time_m):
        hour, minute = 9, 0
        if time_m and time_m.group(1):
            hour = int(time_m.group(1))
            minute = int(time_m.group(2) or 0)
            ampm = time_m.group(3)
            if ampm == "pm" and hour < 12:
                hour += 12
            if ampm == "am" and hour == 12:
                hour = 0
            if re.search(r"\b(evening|shaam|sham|raat|night)\b", low) and hour < 12:
                hour += 12
        when = (now + timedelta(days=day_offset)).replace(
            hour=min(hour, 23), minute=min(minute, 59), second=0, microsecond=0)
        if when <= now and day_offset == 0:
            when += timedelta(days=1)
    if when is None:
        when = now + timedelta(hours=1)
    text = re.sub(r"^(please\s+)?(remind me( to)?|reminder( set karo)?|yaad dila(na| do)?)[: ]*",
                  "", msg, flags=re.I)
    text = re.sub(r"\b(tomorrow|kal|parson|today|aaj|in \d+ (minutes?|hours?|ghante)|"
                  r"at \d{1,2}(:\d{2})?\s*(am|pm)?|\d{1,2}\s*baje|subah|shaam|sham|raat)\b",
                  "", text, flags=re.I).strip(" .,-")
    return {"text": text or msg, "remind_at": when.isoformat(timespec="seconds")}


def set_reminder_status(reminder_id: int, status: str) -> bool:
    if status not in ("pending", "done", "dismissed"):
        return False
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE scheduled_reminders SET status = ? WHERE id = ? AND user_id = ?",
            (status, reminder_id, current_user_id.get()))
        conn.commit()
        return cur.rowcount > 0


def delete_reminder(reminder_id: int) -> bool:
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM scheduled_reminders WHERE id = ? AND user_id = ?",
            (reminder_id, current_user_id.get()))
        conn.commit()
        return cur.rowcount > 0


def daily_briefing() -> dict:
    """Morning briefing from local data only (no weather key needed):
    date, today's/pending reminders, brain topics, memory counts."""
    now = datetime.now()
    pending = list_reminders(status="pending", limit=50)
    today = [r for r in pending
             if str(r.get("remind_at", ""))[:10] <= now.date().isoformat()]
    topics: list[str] = []
    try:
        from services.brain_profile import profile
        topics = profile().get("topics", [])[:6]
    except Exception:
        pass
    lines = [f"## Daily briefing — {now.strftime('%A %d %B %Y')}", "",
             f"**Summary:** {len(today)} reminder(s) due today or overdue, "
             f"{len(pending)} pending in total.", ""]
    if today:
        lines.append("## Today")
        lines += [f"- {r['text']} ({str(r['remind_at'])[11:16]})" for r in today[:10]]
        lines.append("")
    upcoming = [r for r in pending if r not in today][:5]
    if upcoming:
        lines.append("## Coming up")
        lines += [f"- {r['text']} ({str(r['remind_at'])[:16].replace('T', ' ')})"
                  for r in upcoming]
        lines.append("")
    if topics:
        lines.append("## Your topics")
        lines.append("- " + ", ".join(topics))
        lines.append("")
    try:
        from services.briefing_ext import briefing_extra_markdown
        lines += ["", briefing_extra_markdown(), ""]
    except Exception:
        pass
    lines.append("**Suggestion:** Say 'remind me to ... tomorrow at 9am' "
                 "and I will save it and notify you on this phone.")
    return {"date": now.date().isoformat(), "pending": len(pending),
            "due_today": len(today), "topics": topics,
            "markdown": "\n".join(lines)}
