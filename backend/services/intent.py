"""Local, rule-based intent classification — Phase 2.

No external API, no model call, no data leaves the machine. A small set of
weighted regex patterns (English + Roman Urdu) scores each intent; the
highest score wins. Anything with no matching pattern falls back to
``general_chat`` (a normal multi-word message) or ``unknown`` (gibberish,
numbers, punctuation, or a single unrecognised token).

Intents: greeting, ask_time, ask_memory, find_video, set_reminder,
ask_status, general_chat, unknown.

Tool selection lives here too, so the brain can say which tool (if any)
serves the intent: memory_search (Phase 5 semantics, Phase 2 keyword
search), video_search (Phase 6 — stub until then), reminder (Phase 9 —
not stored yet), or none.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Intent -> tool the brain should use for it (None = answer directly).
INTENT_TOOLS: dict[str, str | None] = {
    "greeting": None,
    "ask_time": None,
    "ask_memory": "memory_search",
    "find_video": "video_search",
    "set_reminder": "reminder",
    "ask_status": None,
    "general_chat": None,
    "unknown": None,
}

# (regex, weight) per intent. Order does not matter — scores decide.
_PATTERNS: dict[str, list[tuple[str, int]]] = {
    "greeting": [
        (r"^(hi|hello|hey|aoa|salam|assalam|adab|yo)\b", 3),
        (r"\bgood (morning|afternoon|evening|night)\b", 3),
        (r"\bhow are you\b", 3),
        (r"\bhow'?s it going\b", 3),
        (r"\bkya haal\b", 3),
        (r"\bkaise ho\b", 3),
        (r"\bhal chaal\b", 3),
        (r"\bwhat'?s up\b", 3),
        (r"\bhello\b", 2),
        (r"\bhi there\b", 2),
        (r"\bassalam ?o ?alaikum\b", 3),
    ],
    "ask_time": [
        (r"\bwhat(?:'s| is) the time\b", 3),
        (r"\bwhat time\b", 3),
        (r"\bcurrent time\b", 3),
        (r"\bkitne baje\b", 3),
        (r"\bwaqt kya\b", 3),
        (r"\btime (kya|hai|batao|bata)\b", 3),
        (r"\bbaje (kya|hain|hai)\b", 3),
        (r"\btime\b", 2),
        (r"\bclock\b", 2),
    ],
    "ask_memory": [
        (r"\bdo you remember\b", 3),
        (r"\bwhat do you remember\b", 3),
        (r"\bwhat did i (tell|teach|say|save)\b", 3),
        (r"\bwhat do you know about\b", 3),
        (r"\brecall\b", 3),
        (r"\bremember\b", 2),
        (r"\btaught you\b", 3),
        (r"\bi told you\b", 3),
        (r"\byaad hai\b", 3),
        (r"\bmaine (tumhe|tujhe) (bataya|sikhaya|kaha)\b", 3),
        (r"\bsikhaya\b", 2),
        (r"\bbataya\b", 2),
        (r"\bmy (favourite|favorite)\b", 2),
        (r"\bwhat (did|have) i (saved|taught)\b", 3),
    ],
    "find_video": [
        (r"\bvideo\b", 4),
        (r"\bwatch\b", 2),
        (r"\bdikhayi (thi|tha)\b", 2),
        (r"\bdhoondo\b", 2),
    ],
    "set_reminder": [
        (r"\bremind (me|us)\b", 3),
        (r"\breminder\b", 3),
        (r"\bset (a )?reminder\b", 3),
        (r"\byaad dila", 3),
        (r"\balarm\b", 2),
    ],
    "ask_status": [
        (r"\bstatus\b", 3),
        (r"\bare you (working|online|ok|okay|running|up)\b", 3),
        (r"\bis (the )?(backend|system|app) (working|up|running|ok)\b", 3),
        (r"\bbackend\b", 2),
        (r"\bhow is (the )?system\b", 3),
        (r"\btheek chal\b", 3),
        (r"\bchal raha hai\b", 2),
        (r"\bhealth\b", 2),
        (r"\bworking\?\s*$", 2),
    ],
}

# Common English / Roman Urdu words. A single-token message made of a word
# outside this set (e.g. "asdfghjkl") is gibberish, not a chat message.
_COMMON_WORDS = frozenset(
    """
    a an the is are was were do does did what when where who why how can could
    will would should i you he she we they me him her us them my your his its
    our their this that these those and or but if then so not no yes please
    hello hi hey time day today tomorrow yesterday morning evening night video
    help tell show find give get make take go come see know think want need
    like love good bad big small new old first last one two three
    salam aoa bhai jan yaar acha theek kya hai hain ho ga gi kar karo mujhe
    tumhe mera tera apna kab kahan kyun kaise kitne baje subah shaam raat
    """.split()
)


@dataclass
class IntentResult:
    intent: str
    confidence: float
    tool: str | None
    score: int = 0


def _score(text: str) -> dict[str, int]:
    scores: dict[str, int] = {}
    for intent, patterns in _PATTERNS.items():
        total = 0
        for pattern, weight in patterns:
            if re.search(pattern, text):
                total += weight
        scores[intent] = total
    return scores


def classify(message: str) -> IntentResult:
    """Classify ``message`` into an intent, with a tool and confidence."""
    text = (message or "").strip().lower()
    if not text:
        return IntentResult("unknown", 0.1, None, 0)

    scores = _score(text)
    best_intent = max(scores, key=lambda k: scores[k])
    best_score = scores[best_intent]

    if best_score >= 2:
        confidence = min(0.95, 0.55 + 0.10 * best_score)
        return IntentResult(best_intent, round(confidence, 2), INTENT_TOOLS[best_intent], best_score)

    # No pattern matched: gibberish / numbers / punctuation -> unknown,
    # a normal multi-word message -> general chat.
    words = re.findall(r"[a-z]+", text)
    if not words:
        return IntentResult("unknown", 0.2, None, 0)
    if len(words) == 1 and words[0] not in _COMMON_WORDS:
        return IntentResult("unknown", 0.25, None, 0)
    return IntentResult("general_chat", 0.35, None, 0)
