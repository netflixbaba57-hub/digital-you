"""Digital You brain — Phase 2.

Pipeline for every chat message:
  1. Classify intent locally (services/intent.py — no external call).
  2. Pick a tool by intent (memory_search / video_search / reminder / none).
  3. Gather tool context (Phase 2: keyword search over SQLite memories for
     ask_memory; video_search is a Phase 6 stub that says so honestly).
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
from services.memory_service import list_memories
from services.ollama_client import OllamaClient, default_client
from services.personality import build_personality_prompt, get_profile

SYSTEM_PROMPT = (
    "You are Digital You, a helpful personal AI assistant running entirely "
    "on the user's own computer and phone. Reply in the user's language — "
    "English, or Roman Urdu mixed with English when the user writes that way. "
    "Keep replies short and useful. You are an AI, not a human; never claim "
    "to be the user or any other person. Never invent the user's schedule, "
    "never confirm a meeting or a commitment, and never say you saved, sent, "
    "or booked anything unless the tools confirm it. If you do not know "
    "something, say so plainly."
)


def _memory_context(message: str, limit: int = 3) -> str:
    """Keyword search over stored memories; '' when nothing matches."""
    import re

    words = [w for w in re.findall(r"[a-z]+", message.lower()) if len(w) > 3]
    if not words:
        return ""
    scored: list[tuple[int, dict]] = []
    for mem in list_memories(limit=100):
        content = str(mem.get("content", "")).lower()
        score = sum(1 for w in words if w in content)
        if score:
            scored.append((score, mem))
    scored.sort(key=lambda t: t[0], reverse=True)
    if not scored:
        return ""
    lines = [f"- {m['content']}" for _, m in scored[:limit]]
    return "Relevant memories the user stored earlier:\n" + "\n".join(lines)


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
        return (
            f"{tag} Video learning abhi nahi bana — ye Phase 6 ka kaam hai. "
            "Is liye main abhi koi video dhoond ya samajh nahi sakta."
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
    return f"{tag} Aapne kaha: {message}. Local AI model (Ollama) abhi reachable nahi hai, is liye main sirf ye local reply de sakta hoon."


def answer(
    message: str,
    history: list[dict] | None = None,
    client: OllamaClient | None = None,
) -> dict:
    """Answer one message. Returns reply/source/model/intent/tool/confidence."""
    result = classify(message)
    context = ""
    if result.tool == "memory_search":
        context = _memory_context(message)

    ollama = client or default_client
    model = getattr(ollama, "model", settings.ollama_model)

    # Try the local model first (cheap reachability check avoids a long
    # generate timeout when Ollama is simply not running).
    if ollama.is_reachable():
        # Phase 4: the system prompt now carries the learned personality
        # style plus the safety guard (never literally loly, no commitments).
        system_prompt = SYSTEM_PROMPT + "\n\n" + build_personality_prompt()
        messages: list[dict] = [{"role": "system", "content": system_prompt}]
        for turn in (history or [])[-settings.brain_max_history :]:
            if isinstance(turn, dict) and turn.get("role") in ("user", "assistant"):
                messages.append({"role": turn["role"], "content": str(turn.get("content", ""))})
        user_content = message
        if context:
            user_content = f"{context}\n\nUser question: {message}"
        messages.append({"role": "user", "content": user_content})
        reply = ollama.chat(messages)
        if reply:
            return {
                "reply": reply,
                "source": "ollama",
                "model": model,
                "intent": result.intent,
                "tool": result.tool,
                "confidence": result.confidence,
            }

    return {
        "reply": _fallback_reply(message, result, context),
        "source": "fallback",
        "model": model,
        "intent": result.intent,
        "tool": result.tool,
        "confidence": result.confidence,
    }
