"""Gemini-style answer layout: summary first, clean headings, lists,
tables, and a helpful next step — never a wall of text.

Used for every chat answer (corpus / Ollama / provider / dictionary /
research / brain) so the app can render one consistent markdown layout.
Plain short answers stay short; only longer answers get structure.
"""
from __future__ import annotations

import re

FORMAT_INSTRUCTIONS = (
    "Answer layout (always, like a clean assistant reply): "
    "Start with a 1-2 line summary of the direct answer. "
    "Then use short markdown headings (## ...) only when the answer has "
    "parts, short paragraphs, and bullet or numbered lists for steps, "
    "checks, or options. Use a markdown table only for comparisons. "
    "Use **bold** for key names/values and `code` for commands, IPs, "
    "ports and settings. End longer answers with a short "
    "'## Next steps' or one helpful suggestion line. "
    "Simple words, no wall of text, no repeating the question. "
    "Short questions get short answers — do not force headings on a "
    "one-line answer."
)

_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")
_STEP_HINT = re.compile(
    r"\b(check|step|first|then|phir|pehle|us ke baad|verify|restart|"
    r"open|go to|set|enable|disable|test)\b", re.I)


def _sentences(text: str) -> list[str]:
    parts = [s.strip() for s in _SENT.split(text.strip()) if s.strip()]
    return parts or [text.strip()]


def _already_structured(text: str) -> bool:
    return bool(re.search(r"(^|\n)\s*(#{1,3}\s|[-*]\s|\d+[.)]\s|\|)", text))


def format_answer(text: str, kind: str | None = None) -> str:
    """Return markdown with summary/headings/lists/suggestion.

    Deterministic and safe: never invents facts — it only re-arranges
    the sentences it was given. The closing suggestion is an offer to
    explain more, not a factual claim.
    """
    raw = (text or "").strip()
    if not raw:
        return raw
    # Fallback tag stays honest but becomes a small italic note.
    tag = ""
    m = re.match(r"\[fallback[^\]]*\]\s*", raw)
    if m:
        tag = "_Fallback — local reply (AI model not reachable)._\n\n"
        raw = raw[m.end():].strip()
    if kind in ("research", "research_show") or raw.startswith("# "):
        return tag + raw  # papers already have full structure
    if _already_structured(raw):
        # Normalise spacing; add a suggestion only to long answers.
        out = re.sub(r"\n{3,}", "\n\n", raw)
        if len(out) > 700 and "next step" not in out.lower() \
                and "suggestion" not in out.lower():
            out += "\n\n**Suggestion:** Ask me to explain any part in simple words, or to make a diagram of it."
        return tag + out
    sents = _sentences(raw)
    if len(sents) <= 2 or (len(raw) <= 180 and len(sents) <= 3):
        return tag + raw
    summary = sents[0]
    rest = sents[1:]
    lines = [f"**Summary:** {summary}", ""]
    # Steps/checks read best as a numbered list; facts as bullets.
    step_like = sum(1 for s in rest if _STEP_HINT.search(s))
    if step_like >= max(2, len(rest) // 2):
        lines.append("## Steps")
        lines += [f"{i}. {s}" for i, s in enumerate(rest, 1)]
    else:
        lines.append("## Details")
        # Group 2 sentences per bullet so bullets stay readable.
        for i in range(0, len(rest), 2):
            lines.append("- " + " ".join(rest[i:i + 2]))
    lines += ["", "**Suggestion:** Want this in simple words, as a checklist, "
              "or as a diagram? Just ask."]
    return tag + "\n".join(lines)


def strip_markdown(text: str) -> str:
    """Plain text for speech (TTS must not read markdown symbols)."""
    out = re.sub(r"```[a-zA-Z]*\n?", " ", text or "")
    out = re.sub(r"^#{1,6}\s+", "", out, flags=re.M)
    out = re.sub(r"(\*\*|__|\*|_|`)", "", out)
    out = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", out)
    out = re.sub(r"^\s*[-*]\s+", "", out, flags=re.M)
    out = re.sub(r"\|", " ", out)
    return re.sub(r"\s+", " ", out).strip()
