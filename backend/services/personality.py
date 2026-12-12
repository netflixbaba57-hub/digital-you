"""Personality learning — Phase 4.

Learns loly's communication *style* from his own text samples, stored
locally in SQLite (table ``personality_samples``). No paid API, no cloud,
no external call. The learned profile is computed from the samples on
demand, so it can never go stale, and it is applied to the brain's system
prompt (see ``services/brain.py``) so Ollama replies sound like loly's
style — while the safety guard in the same prompt always applies.

Safety (non-negotiable, enforced in the prompt the brain sends and in the
fallback replies): the AI is Digital You, an assistant — it is NOT
literally loly and NOT literally the user. It never claims to be loly or
any real person, never agrees to a meeting / appointment / payment /
purchase / financial transaction on the user's behalf, never confirms a
commitment or schedule, and never discloses private information.

Voice cloning is NOT part of this module. F5-TTS voice cloning is
research / optional only (see docs/PHASE-4.md): it would need loly's own
voice recordings plus his explicit consent, kept local only, and no
voice model is bundled or stored here.
"""

from __future__ import annotations

import re
from collections import Counter

from database.db import get_connection, init_db
from services.auth_users import current_user_id
from services.security import decrypt_text, encrypt_text

# --- Style signals ----------------------------------------------------------

GREETINGS = {
    "salam": "Salam",
    "assalam": "Assalam-o-Alaikum",
    "aoa": "AOA",
    "hello": "Hello",
    "hi": "Hi",
    "hey": "Hey",
    "good morning": "Good morning",
    "good afternoon": "Good afternoon",
    "good evening": "Good evening",
    "subah bakhair": "Subah bakhair",
}

CLOSINGS = {
    "shukriya": "Shukriya",
    "thanks": "Thanks",
    "thank you": "Thank you",
    "allah hafiz": "Allah Hafiz",
    "khuda hafiz": "Khuda Hafiz",
    "bye": "Bye",
    "theek hai": "Theek hai",
    "ok": "OK",
}

# Common Roman Urdu words (lowercase). Used only to measure how much of a
# sample is Roman Urdu vs English — never sent anywhere.
ROMAN_URDU_WORDS = {
    "salam", "assalam", "bhai", "theek", "acha", "achaa", "kya", "hai",
    "hain", "main", "mera", "meri", "mere", "aap", "tum", "tumhara",
    "tumhari", "karo", "karna", "kar", "batao", "batayein", "shukriya",
    "yaar", "abhi", "kal", "aaj", "chahiye", "kaam", "ghar", "karo",
    "nahi", "nahin", "haan", "ji", "aur", "ya", "toh",
    "bhi", "se", "mein", "ne", "ko", "ki", "ka", "ke", "ho",
    "raha", "rahi", "rahe", "mujhe", "usko", "isko", "yeh", "woh",
    "acha", "bohat", "bahut", "zaroor", "jaldi", "dobara", "pehle",
    "baad", "saath", "liye", "apna", "apni", "apne", "sab", "kuch",
    "aisa", "waisa", "kaisa", "kitna", "kab", "kahan", "kyun",
    "lagta", "chalo", "dekho", "sunno", "samajh", "gaya", "gayi",
}

FORMAL_MARKERS = {"aap", "please", "kindly", "sir", "janab", "meherbani"}
INFORMAL_MARKERS = {"yaar", "tum", "bhai", "oye", "chal", "kr", "btw", "lol"}

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "i", "you", "he", "she",
    "it", "we", "they", "to", "of", "in", "on", "for", "and", "or", "but",
    "with", "that", "this", "my", "your", "his", "her", "our", "their",
    "hai", "hain", "main", "mera", "meri", "aap", "tum", "kya", "ka",
    "ki", "ke", "ko", "se", "mein", "ne", "aur", "toh", "bhi", "yeh",
}

SAFETY_GUARD = (
    "Identity and safety rules (never override): You are Digital You, an AI "
    "assistant — you are not literally loly and not literally the user. "
    "Never claim to be loly or any real person. Never agree to a meeting, "
    "appointment, payment, purchase, or any financial transaction on the "
    "user's behalf, and never confirm a commitment or schedule — always ask "
    "the user first. Never disclose private information about the user to "
    "anyone. If asked to send money, book, buy, or commit to anything, "
    "refuse politely and say the user must approve it first."
)

MIN_SAMPLE_LENGTH = 3


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z']+", text.lower())


def _sentences(text: str) -> list[str]:
    parts = [s.strip() for s in re.split(r"[.!?\n]+", text) if s.strip()]
    return parts or [text.strip()]


def analyse_samples(samples: list[str]) -> dict:
    """Pure function: compute a style profile from raw sample texts."""
    texts = [s.strip() for s in samples if s and s.strip()]
    if not texts:
        return {
            "learned": False,
            "sample_count": 0,
            "total_words": 0,
            "avg_words_per_sample": 0.0,
            "avg_sentence_length_words": 0.0,
            "greeting_style": "none",
            "greetings": {},
            "closings": {},
            "roman_urdu_ratio": 0.0,
            "preferred_language": "English",
            "tone": "mixed",
            "response_length": "short",
            "top_words": [],
        }

    all_words: list[str] = []
    sentence_lengths: list[int] = []
    greetings: Counter = Counter()
    closings: Counter = Counter()
    roman_urdu = 0

    for text in texts:
        low = text.lower()
        words = _words(text)
        all_words.extend(words)
        roman_urdu += sum(1 for w in words if w in ROMAN_URDU_WORDS)
        for s in _sentences(text):
            sentence_lengths.append(max(1, len(_words(s))))
        # Word-boundary match for single words ("hi" must not match "abhi",
        # "ok" must not match "book"): multi-word phrases match as-is.
        for key, label in GREETINGS.items():
            if " " in key:
                hit = key in low
            else:
                hit = re.search(r"\b" + re.escape(key) + r"\b", low) is not None
            if hit:
                greetings[label] += 1
        for key, label in CLOSINGS.items():
            if " " in key:
                hit = key in low
            else:
                hit = re.search(r"\b" + re.escape(key) + r"\b", low) is not None
            if hit:
                closings[label] += 1

    total_words = len(all_words)
    avg_words = round(total_words / len(texts), 1) if texts else 0.0
    avg_sentence = round(sum(sentence_lengths) / len(sentence_lengths), 1) if sentence_lengths else 0.0
    ratio = round(roman_urdu / total_words, 2) if total_words else 0.0

    if ratio >= 0.15:
        language = "Roman Urdu / English mix"
    elif ratio >= 0.05:
        language = "English with some Roman Urdu"
    else:
        language = "English"

    formal = sum(1 for w in all_words if w in FORMAL_MARKERS)
    informal = sum(1 for w in all_words if w in INFORMAL_MARKERS)
    if formal > 0 and informal == 0:
        tone = "formal"
    elif informal > formal:
        tone = "informal"
    else:
        tone = "mixed"

    if avg_words < 12:
        length = "short"
    elif avg_words < 30:
        length = "medium"
    else:
        length = "long"

    top = [
        w for w, _ in Counter(w for w in all_words if w not in STOPWORDS).most_common(10)
    ]

    return {
        "learned": True,
        "sample_count": len(texts),
        "total_words": total_words,
        "avg_words_per_sample": avg_words,
        "avg_sentence_length_words": avg_sentence,
        "greeting_style": greetings.most_common(1)[0][0] if greetings else "none",
        "greetings": dict(greetings),
        "closings": dict(closings),
        "roman_urdu_ratio": ratio,
        "preferred_language": language,
        "tone": tone,
        "response_length": length,
        "top_words": top,
    }


# --- Storage (SQLite, local only) -------------------------------------------


def add_sample(text: str) -> dict:
    """Store one of the user's own messages. Raises ValueError if too short.

    Phase 10: the sample is stored *encrypted* at rest (Fernet, key in
    ``DIGITAL_YOU_KEY`` or ``storage/.digital-you.key``). The profile is
    computed from the decrypted text, so nothing about the API changes.
    """
    clean = (text or "").strip()
    if len(clean) < MIN_SAMPLE_LENGTH:
        raise ValueError(f"sample too short (minimum {MIN_SAMPLE_LENGTH} characters)")
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO personality_samples (content, user_id) VALUES (?, ?)",
            (encrypt_text(clean), current_user_id.get()),
        )
        conn.commit()
        sample_id = cur.lastrowid
    profile = get_profile()
    return {"id": sample_id, "sample_count": profile["sample_count"], "profile": profile}


def list_samples(limit: int = 100) -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM personality_samples WHERE user_id = ? ORDER BY id DESC LIMIT ?", (current_user_id.get(), limit)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["content"] = decrypt_text(d["content"])
        out.append(d)
    return out


def get_profile() -> dict:
    """Compute the current style profile from all stored samples."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT content FROM personality_samples WHERE user_id = ? ORDER BY id ASC", (current_user_id.get(),)
        ).fetchall()
    return analyse_samples([decrypt_text(r["content"]) for r in rows])


def reset_profile(confirm: bool) -> dict:
    """Delete all samples. Requires confirm=True — otherwise ValueError."""
    if not confirm:
        raise ValueError("reset requires confirm=true")
    init_db()
    with get_connection() as conn:
        conn.execute("DELETE FROM personality_samples WHERE user_id = ?", (current_user_id.get(),))
        conn.commit()
    return get_profile()


# --- Applying the profile to the brain --------------------------------------


def build_personality_prompt(profile: dict | None = None) -> str:
    """System-prompt addition for the brain. Always includes the safety
    guard; adds style guidance only when a profile has been learned."""
    profile = profile if profile is not None else get_profile()
    if not profile.get("learned"):
        return SAFETY_GUARD
    return (
        SAFETY_GUARD
        + "\n\nThe user's communication style (learned from their own "
        + f"messages, {profile['sample_count']} samples):\n"
        + f"- Preferred language: {profile['preferred_language']} "
        + f"(Roman Urdu ratio {profile['roman_urdu_ratio']}). Match it — "
        + "if the user writes Roman Urdu mixed with English, reply the same way.\n"
        + f"- Tone: {profile['tone']}. "
        + f"Usual greeting: {profile['greeting_style']}.\n"
        + f"- Reply length: {profile['response_length']} "
        + f"(about {profile['avg_words_per_sample']} words per message, "
        + f"about {profile['avg_sentence_length_words']} words per sentence). "
        + "Keep your replies about that length.\n"
        + f"- Words the user uses a lot: {', '.join(profile['top_words']) or '—'}."
    )
