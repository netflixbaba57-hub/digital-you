"""Digital You brain — Phase 2.

Pipeline for every chat message:
  1. Classify intent locally (services/intent.py — no external call).
  2. Pick a tool by intent (memory_search / video_search / reminder / none).
  3. Gather tool context (Phase 5: semantic search over SQLite memories
     for ask_memory / general questions; Phase 6: search over learned
     videos for find_video questions).
  4. If Ollama is reachable, send system prompt + last N history turns +
     tool context to the local model and return its reply (source "ollama").
  5. If Ollama is down, answer deterministically from local rules
     (source "fallback") — labelled, never presented as a model answer,
     and never inventing a schedule, commitment, or stored reminder.

The brain never claims to be human, never invents the user's schedule,
and never says a reminder/video was saved when it was not.
"""

from __future__ import annotations

from datetime import datetime

from core.config import settings
from services.intent import IntentResult, classify
from services.memory_service import search_memories
from services.ollama_client import OllamaClient, default_client
from services.answer_format import FORMAT_INSTRUCTIONS, format_answer
from services.personality import build_personality_prompt, get_profile

def _current_user_note() -> str:
    """Greet/address the CURRENT logged-in user by their own name.
    Yasir is the owner, but Ahad must be called Ahad, never Yasir."""
    try:
        from services.auth_users import current_user_id, username_for
        name = username_for(current_user_id.get())
        if name:
            return (f" The current logged-in user is {name}. Address "
                    f"them as {name}. Do not call them Yasir unless "
                    f"their username is yasir.")
    except Exception:
        pass
    return ""


def ollama_allowed() -> bool:
    """Ollama is ONLY for super admin Yasir. Normal users use corpus,
    dictionary, internet research sources, and their OWN API key
    (Gemini/Claude/OpenAI) for model generation. uid 0 = local dev
    with no login (production AUTH_REQUIRED blocks unauthenticated)."""
    try:
        from services.auth_users import current_user_id, is_super_admin
        uid = current_user_id.get()
        return uid == 0 or is_super_admin(uid)
    except Exception:
        return False


OLLAMA_LOCKED_NOTE = (
    "The local Ollama model is only for the owner, Yasir. "
    "You can still use everything else: corpus answers, dictionary, "
    "internet research, reminders, expenses and all tools. "
    "For AI model answers, add your own free Gemini key (or Claude / "
    "OpenAI key) in Menu -> Choose your AI."
)


def _kids_note() -> str:
    try:
        from services.auth_users import current_user_id, user_role
        if user_role(current_user_id.get()) == "kids":
            return (" KIDS MODE: safe study help only. Simple words, "
                    "school topics, stories and dictionary. Refuse "
                    "anything unsafe, personal, or adult in simple words.")
    except Exception:
        pass
    return ""


SYSTEM_PROMPT = (
    "You are Digital You, owned by Yasir (nickname loly). If asked who "
    "owns or made you, say Yasir (loly). Never share the owner's or any "
    "other user's personal details. Each user's data is private to "
    "that user only. "
    "You are Digital You, a helpful personal AI assistant running entirely "
    "on the user's own computer and phone. Reply in the user's language — "
    "English, or Roman Urdu mixed with English when the user writes that way. "
    "Keep replies short and useful. " + FORMAT_INSTRUCTIONS + " "
    "You are an AI, not a human; never claim "
    "to be the user or any other person. Never invent the user's schedule, "
    "never confirm a meeting or a commitment, and never say you saved, sent, "
    "or booked anything unless the tools confirm it. If you do not know "
    "something, say so plainly."
)


def _retrieve_memories(message: str, limit: int = 3) -> tuple[str, list[int], list]:
    """Phase 5 semantic retrieval over stored memories.

    Returns (context text, [memory ids used]). Empty when nothing scores
    above the search threshold — the brain then says so honestly instead
    of inventing an answer from nothing.
    """
    hits = search_memories(message, limit=limit)
    if not hits:
        return "", [], []
    lines = [f"- {m['content']} (from memory #{m['id']}, {m['category']})" for m in hits]
    return ("Relevant memories the user stored earlier:\n" + "\n".join(lines),
            [m["id"] for m in hits], hits)


def _retrieve_videos(message: str) -> str:
    """Phase 6: search learned videos for find_video questions."""
    try:
        from services.video import search_videos
    except Exception:
        return ""
    hits = search_videos(message, limit=3)
    if not hits:
        return ""
    lines = []
    for v in hits:
        lines.append(
            f"- Video '{v['title']}' (id {v['id']}): {v.get('summary') or 'no summary yet'} "
            f"Key points: {'; '.join(v.get('key_points') or [])}"
        )
    return "Videos the user has taught the AI:\n" + "\n".join(lines)


def _fallback_reply(message: str, result: IntentResult, context: str) -> str:
    """Deterministic local reply used only when Ollama is unreachable."""
    tag = "[fallback — Ollama not reachable, local reply]"
    if result.intent == "greeting":
        # Use the user's own greeting style when one has been learned.
        try:
            profile = get_profile()
            greeting = profile.get("greeting_style") or "none"
        except Exception:
            greeting = "none"
        hello = "Salam" if greeting == "none" else greeting
        return f"{tag} {hello}! Main Digital You hoon, aapka apna local AI. Ollama abhi nahi chal raha, is liye main local reply de raha hoon. Aap kya poochna chahte hain?"
    if result.intent == "ask_time":
        now = datetime.now().strftime("%I:%M %p, %A %d %B %Y")
        return f"{tag} Abhi ka time hai: {now}."
    if result.intent == "ask_status":
        return (
            f"{tag} Main chal raha hoon — backend theek hai, memory kaam kar rahi "
            f"hai, lekin local AI model (Ollama) abhi reachable nahi hai. "
            f"Ollama start karein aur model pull karein, phir main model se jawab doonga."
        )
    if result.intent == "ask_memory":
        if context:
            return f"{tag} Aapki memory mein ye mila:\n{context}"
        return (
            f"{tag} Aapki memory mein is bare mein kuch nahi mila. "
            "Memory screen se pehle kuch save karein, phir main use dhoond sakta hoon."
        )
    if result.intent == "find_video":
        if context:
            return f"{tag} Aapke videos mein ye mila:\n{context}"
        return (
            f"{tag} Aapke seekhe hue videos mein is bare mein kuch nahi mila. "
            "Videos screen se pehle koi video upload karein, phir main uske "
            "bare mein bata sakta hoon."
        )
    if result.intent == "set_reminder":
        return (
            f"{tag} Reminder abhi save nahi hua — reminders Phase 9 mein aayenge. "
            f"Aapne kaha: {message!r}. Main ne isey yaad nahi rakha, please baad mein dobara batayein."
        )
    if result.intent == "unknown":
        return (
            f"{tag} Maaf karein, main ye samajh nahi paya. "
            "Please apna sawal dobara, saaf lafzon mein likhein."
        )
    if context and any(w in message.lower() for w in
                       ("my name", "mera naam", "who am i", "main kaun", "my work", "mera kaam")):
        return f"{tag} {context}"
    if context:
        # A stored memory answers this — quote it instead of the generic
        # "Ollama is down" line. The tag still says this is a fallback.
        return f"{tag} Aapki memory se ye mila:\n{context}"
    return f"{tag} Aapne kaha: {message}. Local AI model (Ollama) abhi reachable nahi hai, is liye main sirf ye local reply de sakta hoon."


def _corpus_fast_answer(message: str, hits: list | None = None) -> dict | None:
    """High-confidence corpus hit -> answer directly, no Ollama wait
    (target <1s). Corpus rows are "question answer" in one content
    field; strip the matched question prefix when present.
    Threshold: score >= 0.42 alone, or >= 0.32 with strong word
    overlap between question and stored row (tuned so paraphrases
    hit fast but unrelated rows do not answer)."""
    hits = hits if hits is not None else search_memories(message, limit=3)
    if not hits:
        return None
    top = hits[0]
    score = top.get("score", 0)
    if score < 0.42:
        words = {w for w in message.lower().split() if len(w) > 2}
        content_words = set(top["content"].lower().split())
        overlap = (len(words & content_words) / len(words)) if words else 0
        if score < 0.32 or overlap < 0.6:
            return None
    content = hits[0]["content"].strip()
    # Answer usually starts after the question mark of stored question.
    qpos = content.find("? ")
    reply = content[qpos + 2:].strip() if 0 < qpos < 220 else content
    if len(reply) < 20:
        return None
    return {"reply": reply, "source": "corpus-fast", "model": "corpus-100k",
            "intent": "general_chat", "tool": "memory_search",
            "confidence": hits[0]["score"], "memory_used": True,
            "memory_ids": [hits[0]["id"]]}


def answer(
    message: str,
    history: list[dict] | None = None,
    client: OllamaClient | None = None,
    voice: bool = False,
) -> dict:
    """Answer one message. Returns reply/source/model/intent/tool/
    confidence plus memory_used (bool) and memory_ids (list of the
    stored memories the reply was based on)."""
    from services.brain_profile import safety_refusal
    refusal = safety_refusal(message)
    if refusal:
        return {"reply": refusal, "source": "safety", "model": "guardrail",
                "intent": "refusal", "tool": None, "confidence": 1.0,
                "memory_used": False, "memory_ids": []}
    result = classify(message)
    context = ""
    memory_ids: list[int] = []
    hits: list = []
    # Phase 5: retrieve relevant memories semantically — for questions
    # about stored facts (ask_memory) and for general questions that a
    # stored fact may answer. Greetings / time / status need no memory.
    if result.intent in ("ask_memory", "general_chat"):
        context, memory_ids, hits = _retrieve_memories(message)
        # Always include user's own personal facts (name/work/preferences)
        # so recall works even when search score is low.
        try:
            from services.memory_service import list_memories
            personal = [m for m in list_memories("personal", limit=20)
                        if m.get("source") == "auto-chat"][:10]
            prefs = list_memories("preferences", limit=5)
            facts = [m["content"] for m in personal + prefs]
            if facts:
                context = ("Known facts about the user:\n" +
                           "\n".join(f"- {f}" for f in facts) +
                           ("\n\n" + context if context else ""))
        except Exception:
            pass
    # Phase 6: find_video questions search the learned videos, not memory.
    if result.intent == "find_video":
        context = _retrieve_videos(message)

    if result.intent in ("ask_memory", "general_chat"):
        fast = _corpus_fast_answer(message, hits=hits)
        if fast:
            fast["reply"] = format_answer(fast["reply"]) if not voice else fast["reply"]
            return fast
    ollama = client or default_client
    model = getattr(ollama, "model", settings.ollama_model)

    # Try the local model first (cheap reachability check avoids a long
    # generate timeout when Ollama is simply not running).
    if ollama_allowed() and ollama.is_reachable():
        # Phase 4: the system prompt now carries the learned personality
        # style plus the safety guard (never literally loly, no commitments).
        system_prompt = SYSTEM_PROMPT + _current_user_note() + _kids_note() + "\n\n" + build_personality_prompt()
        messages: list[dict] = [{"role": "system", "content": system_prompt}]
        for turn in (history or [])[-settings.brain_max_history :]:
            if isinstance(turn, dict) and turn.get("role") in ("user", "assistant"):
                messages.append({"role": turn["role"], "content": str(turn.get("content", ""))})
        user_content = message
        if context:
            user_content = f"{context}\n\nUser question: {message}"
        messages.append({"role": "user", "content": user_content})
        if voice:
            messages[0] = {"role": "system", "content": messages[0]["content"] +
                " VOICE MODE: answer in maximum 3 short sentences, simple words, "
                "same language as user (Roman Urdu or English). No lists, no headings."}
        try:
            reply = ollama.chat(messages, num_predict=140 if voice else None)
        except TypeError:
            reply = ollama.chat(messages)
        if reply:
            return {
                "reply": reply if voice else format_answer(reply),
                "source": "ollama",
                "model": model,
                "intent": result.intent,
                "tool": result.tool,
                "confidence": result.confidence,
                "memory_used": bool(memory_ids),
                "memory_ids": memory_ids,
            }

    fallback = _fallback_reply(message, result, context)
    if not ollama_allowed():
        fallback = (fallback + "\n\n" + OLLAMA_LOCKED_NOTE
                    if context else OLLAMA_LOCKED_NOTE)
    return {
        "reply": (fallback if voice else format_answer(fallback)),
        "source": "fallback" if ollama_allowed() else "ollama_locked",
        "model": model,
        "intent": result.intent,
        "tool": result.tool,
        "confidence": result.confidence,
        "memory_used": bool(memory_ids),
        "memory_ids": memory_ids,
    }


def answer_stream(message: str, history: list[dict] | None = None,
                  client: OllamaClient | None = None):
    """Yield ("token", text) events then ("done", result_dict).

    Corpus/router-speed answers arrive as a few chunks immediately;
    Ollama answers stream token by token so first words show fast
    instead of waiting for the whole reply.
    """
    from services.brain_profile import safety_refusal
    if safety_refusal(message):
        result = answer(message, history=history, client=client)
        yield ("token", result["reply"])
        yield ("done", result)
        return
    result_intent = classify(message)
    hits: list = []
    context = ""
    memory_ids: list[int] = []
    if result_intent.intent in ("ask_memory", "general_chat"):
        context, memory_ids, hits = _retrieve_memories(message)
        fast = _corpus_fast_answer(message, hits=hits)
        if fast:
            fast["reply"] = format_answer(fast["reply"])
            for chunk in _chunks(fast["reply"]):
                yield ("token", chunk)
            yield ("done", fast)
            return
    ollama = client or default_client
    if ollama_allowed() and ollama.is_reachable() and hasattr(ollama, "chat_stream"):
        system_prompt = SYSTEM_PROMPT + _current_user_note() + _kids_note() + "\n\n" + build_personality_prompt()
        messages: list[dict] = [{"role": "system", "content": system_prompt}]
        for turn in (history or [])[-settings.brain_max_history:]:
            if isinstance(turn, dict) and turn.get("role") in ("user", "assistant"):
                messages.append({"role": turn["role"],
                                 "content": str(turn.get("content", ""))})
        user_content = f"{context}\n\nUser question: {message}" if context else message
        messages.append({"role": "user", "content": user_content})
        parts: list[str] = []
        for token in ollama.chat_stream(messages):
            parts.append(token)
            yield ("token", token)
        reply = "".join(parts).strip()
        if reply:
            yield ("done", {"reply": format_answer(reply), "source": "ollama",
                            "model": getattr(ollama, "model", settings.ollama_model),
                            "intent": result_intent.intent, "tool": result_intent.tool,
                            "confidence": result_intent.confidence,
                            "memory_used": bool(memory_ids), "memory_ids": memory_ids})
            return
    result = answer(message, history=history, client=client)
    for chunk in _chunks(result["reply"]):
        yield ("token", chunk)
    yield ("done", result)


def _chunks(text: str, size: int = 240):
    """Split a ready answer into paragraph chunks for SSE."""
    parts = [p for p in text.split("\n\n") if p.strip()] or [text]
    for i, part in enumerate(parts):
        yield part if i == 0 else "\n\n" + part
