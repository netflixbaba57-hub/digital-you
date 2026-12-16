"""Voice pipeline — Phase 3 (mobile app voice control).

Abstraction over local, free/open-source speech tools. Nothing here calls
a cloud API and nothing needs an API key:

  STT  faster-whisper (Whisper) — optional; model is downloaded by
       faster-whisper on first use, or set VOICE_STT_MODEL to a local
       model name/path. When the package is not installed, transcription
       is reported unavailable instead of crashing.
  TTS  Piper — optional; needs a Piper voice model (.onnx + .onnx.json)
       on disk, configured with VOICE_TTS_MODEL. When Piper or the voice
       model is missing, synthesis is reported unavailable.
  Audio ffmpeg — used only to normalise uploads to 16 kHz mono WAV when
       ffmpeg is present; uploads that are already WAV are used as-is,
       so the pipeline also works with no ffmpeg at all.

Every public function fails soft: it returns (result, reason) or a status
dict with honest availability flags. The API layer turns "unavailable"
into HTTP 503 with a clear message — never a 500, never a fake transcript.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import wave
from pathlib import Path

from core.config import settings

# Optional dependencies are detected, never imported at module load, so the
# backend starts and serves chat/memory even when no voice tool is installed.
def _spec_available(module: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(module) is not None


FASTER_WHISPER_AVAILABLE = _spec_available("faster_whisper")
PIPER_AVAILABLE = _spec_available("piper")

ALLOWED_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}

# Cached model instances (loaded lazily, once per process).
_whisper_model = None
_piper_voice = None
_piper_voices: dict = {}


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _resolve_tts_model_path(model: str | None = None) -> Path | None:
    """Piper voice model (.onnx). Accepts an absolute path, or a filename
    under <storage>/voices/ (the documented place to put voice models)."""
    raw = (model or settings.voice_tts_model or "").strip()
    if not raw:
        return None
    p = Path(raw)
    if p.is_file():
        return p
    candidate = Path(settings.storage_dir) / "voices" / raw
    if candidate.is_file():
        return candidate
    return None


def tts_available() -> bool:
    """True only when Piper is installed AND a voice model file exists."""
    return bool(PIPER_AVAILABLE) and _resolve_tts_model_path() is not None


def voice_status() -> dict:
    """Honest capability report for GET /api/voice/status."""
    tts_path = _resolve_tts_model_path()
    return {
        "stt_available": bool(FASTER_WHISPER_AVAILABLE),
        "stt_engine": "faster-whisper" if FASTER_WHISPER_AVAILABLE else None,
        "stt_model": settings.voice_stt_model,
        "tts_available": tts_available(),
        "tts_engine": "piper" if PIPER_AVAILABLE else None,
        "tts_model": str(tts_path) if tts_path else settings.voice_tts_model,
        "ffmpeg_available": ffmpeg_available(),
        "wake_word_supported": True,
        "wake_word_note": "foreground keyword check; true always-on needs a custom openWakeWord model — not bundled",
        "wake_word_mode": "foreground keyword check (tap wake button, say "
                          "'Hey Digital You'); true always-on needs a custom "
                          "openWakeWord model trained for this phrase — not bundled",
        "tts_urdu_available": _resolve_tts_model_path(settings.voice_tts_model_ur) is not None,
        "tts_urdu_model": settings.voice_tts_model_ur,
        "voice_language": settings.voice_language,
    }


def _normalise_to_wav(src: Path) -> Path:
    """Return a 16 kHz mono WAV for Whisper. WAV uploads are used as-is;
    anything else is converted with ffmpeg when available. Raises
    ValueError with a human message when conversion is impossible."""
    if src.suffix.lower() == ".wav":
        return src
    if not ffmpeg_available():
        raise ValueError(
            "this audio format needs ffmpeg to convert, and ffmpeg is not "
            "installed on the backend machine"
        )
    out = src.with_suffix(".norm.wav")
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src),
            "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(out),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0 or not out.is_file():
        raise ValueError(f"ffmpeg could not convert this audio file: {proc.stderr.strip()[-300:]}")
    return out


def transcribe_file(audio_path: str | Path, language: str | None = None) -> tuple[dict | None, str | None]:
    """Transcribe an audio file. Returns (result, None) on success or
    (None, reason) when transcription is unavailable / failed.

    Result: {"text", "language", "duration_seconds", "segments"}.
    The model is loaded lazily on first use; faster-whisper downloads the
    named model (e.g. "tiny") from Hugging Face on first use, so the first
    real transcription needs internet once, then works offline.
    """
    if not FASTER_WHISPER_AVAILABLE:
        return None, (
            "speech recognition is not available: faster-whisper is not installed. "
            "Install it with: pip install -r backend/requirements-voice.txt "
            "and restart the backend."
        )
    path = Path(audio_path)
    if not path.is_file():
        return None, "audio file not found"
    try:
        wav_path = _normalise_to_wav(path)
    except ValueError as exc:
        return None, str(exc)

    try:
        from faster_whisper import WhisperModel
    except Exception as exc:  # pragma: no cover - import already probed
        return None, f"faster-whisper could not be imported: {exc}"

    global _whisper_model
    try:
        if _whisper_model is None:
            _whisper_model = WhisperModel(
                settings.voice_stt_model, device="cpu", compute_type="int8"
            )
        # Fast settings: greedy decode (beam 1) is ~2-3x faster than the
        # default beam 5 on CPU with tiny model, quality loss negligible
        # for short commands. Language hint: caller may pass ur/en; auto
        # otherwise (Whisper detects Urdu/English).
        segments, info = _whisper_model.transcribe(
            str(wav_path), language=language or None, vad_filter=True,
            beam_size=1, best_of=1, temperature=0.0,
            condition_on_previous_text=False,
            vad_parameters={"min_silence_duration_ms": 300},
        )
        text_parts: list[str] = []
        seg_list: list[dict] = []
        for seg in segments:
            text_parts.append(seg.text.strip())
            seg_list.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
        return {
            "text": " ".join(p for p in text_parts if p).strip(),
            "language": info.language,
            "duration_seconds": round(float(info.duration), 2),
            "segments": seg_list,
        }, None
    except ValueError as exc:
        # faster-whisper + vad_filter + no language: when VAD finds no
        # speech at all (silence, a pure tone), language detection gets
        # an empty list and faster-whisper raises "max() iterable
        # argument is empty". That is a valid recording with no speech,
        # not a failure — answer 200 with an empty transcript instead
        # of a 503. (Found live 2026-12-10: a 1s 440 Hz sine WAV.)
        if "max()" in str(exc) and "empty" in str(exc):
            return {
                "text": "",
                "language": language or "en",
                "duration_seconds": _wav_duration_seconds(wav_path),
                "segments": [],
            }, None
        return None, f"transcription failed: {exc}"
    except Exception as exc:
        return None, f"transcription failed: {exc}"


def _wav_duration_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wf:
            return round(wf.getnframes() / max(wf.getframerate(), 1), 2)
    except Exception:
        return 0.0


def preload_voice_models() -> None:
    """Warm Whisper + Piper at startup (background thread) so the first
    mic tap does not pay model-load time. Fails soft."""
    global _whisper_model, _piper_voice
    try:
        if FASTER_WHISPER_AVAILABLE and _whisper_model is None:
            from faster_whisper import WhisperModel
            _whisper_model = WhisperModel(
                settings.voice_stt_model, device="cpu", compute_type="int8")
    except Exception:
        pass
    try:
        mp = _resolve_tts_model_path()
        if PIPER_AVAILABLE and mp is not None and _piper_voice is None:
            from piper import PiperVoice
            _piper_voice = PiperVoice.load(str(mp))
    except Exception:
        pass


def tts_text(text: str, max_chars: int = 600) -> str:
    """Text actually spoken: first sentences up to max_chars (full reply
    stays on screen). Long replies spoken fully = long wait."""
    import re as _re
    clean = _re.sub(r"\[[^\]]*\]", "", text or "").strip()
    if len(clean) <= max_chars:
        return clean
    parts = _re.split(r"(?<=[.!?])\s+", clean)
    out = ""
    for part in parts:
        if out and len(out) + len(part) + 1 > max_chars:
            break
        out = f"{out} {part}".strip()
    return out or clean[:max_chars]


_ROMAN_URDU_HINTS = {"hai", "hain", "nahi", "karo", "kar", "mujhe", "mera",
                     "meri", "kya", "kaise", "batao", "chahiye", "theek",
                     "aap", "tum", "yeh", "woh", "aur", "bhi", "kal", "aaj"}
_PRONOUNCE = {"hai": "hay", "hain": "hain", "nahi": "nahee", "kya": "kyaa",
              "mujhe": "mujhay", "chahiye": "chaahiye", "theek": "theek",
              "batao": "bataao", "kaise": "kaisay", "aap": "aap"}


def detect_speech_language(text: str) -> str:
    """'ur' for Urdu script or Roman Urdu, else 'en'."""
    if any("\u0600" <= ch <= "\u06ff" for ch in text or ""):
        return "ur"
    words = {w.strip(".,!?").lower() for w in (text or "").split()}
    return "ur" if len(words & _ROMAN_URDU_HINTS) >= 2 else "en"


def normalize_roman_urdu(text: str) -> str:
    """Pronunciation help so the English Piper voice reads Roman Urdu
    closer to correct when no Urdu voice is installed."""
    return " ".join(_PRONOUNCE.get(w.lower(), w) for w in (text or "").split())


WAKE_PHRASES = ("hey digital you", "hi digital you", "hello digital you",
                "digital you", "hey digital", "suno digital you")


def is_wake_phrase(transcript: str) -> bool:
    low = " ".join((transcript or "").lower().strip(" .!?").split())
    return any(p in low for p in WAKE_PHRASES)


def speak_text(text: str, lang: str | None = None) -> tuple[bytes | None, str | None]:
    """Synthesise ``text`` to WAV bytes with Piper. Returns (wav_bytes, None)
    on success or (None, reason) when TTS is unavailable."""
    if not PIPER_AVAILABLE:
        return None, (
            "text-to-speech is not available: piper-tts is not installed. "
            "Install it with: pip install -r backend/requirements-voice.txt "
            "and restart the backend."
        )
    want = lang or settings.voice_language
    if want == "auto":
        want = detect_speech_language(text)
    model_path = None
    if want == "ur":
        model_path = _resolve_tts_model_path(settings.voice_tts_model_ur)
        if model_path is None:
            text = normalize_roman_urdu(text)  # English voice fallback
    if model_path is None:
        model_path = _resolve_tts_model_path()
    if model_path is None:
        return None, (
            "text-to-speech is not available: no Piper voice model installed. "
            "Download a voice (e.g. en_US-lessac-medium) into "
            "storage/voices/ and set VOICE_TTS_MODEL to its .onnx filename."
        )
    try:
        from piper import PiperVoice
    except Exception as exc:  # pragma: no cover - import already probed
        return None, f"piper-tts could not be imported: {exc}"

    global _piper_voice
    try:
        # Cache per model file: Urdu request must not reuse the
        # already-loaded English voice (and vice versa).
        if str(model_path) not in _piper_voices:
            _piper_voices[str(model_path)] = PiperVoice.load(str(model_path))
        _piper_voice = _piper_voices[str(model_path)]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(_piper_voice.config.sample_rate)
            # piper-tts >= 1.3 changed synthesize(): it no longer takes a
            # wav file — it yields AudioChunk objects. The old call
            # synthesize(text, wf) passed the wave writer as the synthesis
            # config and produced an empty (44-byte) WAV. Iterate the
            # chunks and write their 16-bit PCM bytes instead.
            # (Fixed live 2026-12-10 against piper-tts 1.9.0.)
            for chunk in _piper_voice.synthesize(tts_text(text)):
                wf.writeframes(chunk.audio_int16_bytes)
        return buf.getvalue(), None
    except Exception as exc:
        return None, f"speech synthesis failed: {exc}"
