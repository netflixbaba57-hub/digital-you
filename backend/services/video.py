"""Video learning — Phase 6 (mobile app learns from videos).

The phone uploads a video it owns; the backend (on the user's own PC)
extracts the audio with ffmpeg, transcribes it with local Whisper
(Phase 3 voice service), summarises it with the local Ollama brain when
one is reachable — otherwise with an extractive summary that is honestly
labelled as such — and indexes the result in Phase 5 memory
(category ``educational``, source ``video: <title>``) so the user can
ask about the video later, even after restarting the app.

Authorised content only: only process videos the user owns or is
authorised to use. This service never downloads anything from the
internet — no YouTube / online-video download, no transcript extraction
from platforms that restrict it. Uploads come from the phone's own
gallery / files only.

Every step fails soft and honestly:
  * ffmpeg missing       -> probe / audio extraction report it, no crash
  * faster-whisper missing -> transcription reports unavailable (503-style
    reason stored on the record as status "failed" + error text)
  * Ollama down          -> extractive summary, labelled "extractive"
  * unreadable file      -> status "failed" with the ffprobe/ffmpeg reason
A video record is created for every accepted upload, so the mobile app
can always show what happened — "done" or "failed" with the reason —
instead of a silent error or a fake transcript.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

from core.config import settings
from database.db import get_connection, init_db
from services.auth_users import current_user_id
from services.memory_service import (
    add_memory,
    delete_memory,
    get_memory,
    tokenize,
)
from services.ollama_client import default_client
from services.voice import ffmpeg_available, transcribe_file

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".3gp", ".avi", ".m4v"}

# Statuses stored on the videos row.
STATUS_PROCESSING = "processing"
STATUS_DONE = "done"
STATUS_FAILED = "failed"


def video_dir() -> Path:
    """Directory video files live in (created on demand)."""
    d = Path(settings.video_upload_dir)
    if not d.is_absolute():
        d = Path(settings.storage_dir) / d
    d.mkdir(parents=True, exist_ok=True)
    return d


def _row_to_dict(row, detail: bool = False) -> dict:
    d = dict(row)
    for key in ("key_points", "notes"):
        raw = d.get(key)
        try:
            d[key] = json.loads(raw) if raw else []
        except (ValueError, TypeError):
            d[key] = []
    if not detail:
        # List view: keep the payload small — no full transcript.
        d.pop("transcript", None)
    d["source"] = f"video: {d.get('title', '')}"
    return d


def _set_status(video_id: int, status: str, **fields) -> None:
    init_db()
    sets = ["status = ?", "updated_at = CURRENT_TIMESTAMP"]
    values: list = [status]
    for key, value in fields.items():
        sets.append(f"{key} = ?")
        values.append(value)
    values.append(video_id)
    with get_connection() as conn:
        conn.execute(
            f"UPDATE videos SET {', '.join(sets)} WHERE id = ?", values
        )
        conn.commit()


def create_video_record(title: str, filename: str, original_filename: str | None = None) -> dict:
    """Create a video row in status 'processing'. Returns the row dict."""
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO videos (title, filename, original_filename, status, user_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (title, filename, original_filename, STATUS_PROCESSING, current_user_id.get()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM videos WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_dict(row, detail=True)


def get_video(video_id: int) -> dict | None:
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM videos WHERE id = ? AND user_id = ?", (video_id, current_user_id.get())).fetchone()
    return _row_to_dict(row, detail=True) if row else None


def list_videos(limit: int = 100) -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM videos WHERE user_id = ? ORDER BY id DESC LIMIT ?", (current_user_id.get(), limit)
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def delete_video(video_id: int) -> bool:
    """Delete a video row, its file, and the memory it indexed (only when
    that memory is clearly this video's — source ``video: <title>``).
    Returns False when the id does not exist."""
    record = get_video(video_id)
    if record is None:
        return False
    path = video_dir() / record["filename"]
    path.unlink(missing_ok=True)
    memory_id = record.get("memory_id")
    if memory_id:
        mem = get_memory(memory_id)
        if mem and mem.get("source") == f"video: {record['title']}":
            delete_memory(memory_id)
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM videos WHERE id = ? AND user_id = ?", (video_id, current_user_id.get()))
        conn.commit()
        return cur.rowcount > 0


# --- ffmpeg helpers (soft-fail: None + reason, never raise) ------------------


def probe_video(path: Path) -> tuple[dict | None, str | None]:
    """ffprobe metadata: duration / size / codec. (None, reason) when
    ffprobe is missing or cannot read the file."""
    if shutil.which("ffprobe") is None:
        return None, "ffprobe is not installed on the backend machine"
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=60,
        )
    except Exception as exc:
        return None, f"ffprobe failed: {exc}"
    if proc.returncode != 0:
        return None, (
            "could not read this video file (ffprobe could not parse it — "
            "the file may be corrupt or not a real video)"
        )
    try:
        info = json.loads(proc.stdout or "{}")
    except ValueError:
        return None, "could not read this video file (ffprobe output unreadable)"
    duration = None
    try:
        duration = float(info.get("format", {}).get("duration") or 0) or None
    except (TypeError, ValueError):
        duration = None
    return {
        "duration_seconds": duration,
        "format": info.get("format", {}).get("format_name"),
        "streams": len(info.get("streams", [])),
    }, None


def extract_audio(path: Path) -> tuple[Path | None, str | None]:
    """Extract 16 kHz mono WAV audio for Whisper. (None, reason) when
    ffmpeg is missing or the conversion fails."""
    if not ffmpeg_available():
        return None, (
            "ffmpeg is not installed on the backend machine — install it "
            "to extract audio from videos (see docs/PHASE-6.md)"
        )
    out = path.with_suffix(".wav")
    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(path),
             "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(out)],
            capture_output=True, text=True, timeout=600,
        )
    except Exception as exc:
        return None, f"ffmpeg audio extraction failed: {exc}"
    if proc.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        detail = (proc.stderr or "").strip()[-300:]
        return None, f"ffmpeg could not extract audio from this video: {detail}"
    return out, None


# --- Summarising -------------------------------------------------------------


def _split_sentences(text: str) -> list[str]:
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    # Keep very long "sentences" usable: cap at ~40 words each.
    out: list[str] = []
    for s in parts:
        words = s.split()
        if len(words) > 40:
            out.extend(" ".join(words[i:i + 40]) for i in range(0, len(words), 40))
        else:
            out.append(s)
    return out


def extractive_summary(transcript: str) -> tuple[str, list[str], list[str]]:
    """Summary from the transcript itself — no model needed.

    Sentences are scored by how often their content words appear in the
    whole transcript; the best sentences (in original order) are the
    summary, the top sentences are the key points, and the most frequent
    content words are the notes/topics. Always labelled 'extractive' by
    the caller, never presented as an AI summary.
    """
    sentences = _split_sentences(transcript)
    if not sentences:
        return "", [], []
    freq = Counter(tokenize(transcript))
    scored: list[tuple[float, int, str]] = []
    for i, s in enumerate(sentences):
        words = tokenize(s)
        score = sum(freq.get(w, 0) for w in words) / max(len(words), 1)
        scored.append((score, i, s))
    ranked = sorted(scored, key=lambda t: t[0], reverse=True)
    top_n = min(3, len(sentences))
    summary_sents = sorted(ranked[:top_n], key=lambda t: t[1])
    summary = " ".join(s for _, _, s in summary_sents)
    key_points = [s for _, _, s in ranked[: min(5, len(sentences))]]
    notes = [w for w, _ in freq.most_common(8)]
    return summary, key_points, notes


def summarise(transcript: str, title: str) -> tuple[str, list[str], list[str], str]:
    """Summarise a transcript. Returns (summary, key_points, notes, method)
    where method is 'ollama' or 'extractive' — the API reports it so the
    app never presents an extractive summary as a model summary."""
    from services.brain import ollama_allowed
    if ollama_allowed() and default_client.is_reachable():
        prompt = (
            f"Summarise this video transcript titled '{title}' in 3-5 sentences. "
            "Then list 3-5 key points, one per line starting with '- '. "
            "Then list the main topics, one per line starting with '# '. "
            "Keep it factual and only use what is in the transcript.\n\n"
            f"Transcript:\n{transcript[:8000]}"
        )
        reply = default_client.generate(prompt)
        if reply:
            lines = [ln.strip() for ln in reply.splitlines() if ln.strip()]
            summary_lines = [ln for ln in lines if not ln.startswith(("-", "#"))]
            key_points = [ln.lstrip("- ").strip() for ln in lines if ln.startswith("- ")]
            notes = [ln.lstrip("# ").strip() for ln in lines if ln.startswith("# ")]
            summary = " ".join(summary_lines).strip()
            if summary:
                return (
                    summary,
                    key_points or extractive_summary(transcript)[1],
                    notes or extractive_summary(transcript)[2],
                    "ollama",
                )
    summary, key_points, notes = extractive_summary(transcript)
    return summary, key_points, notes, "extractive"


# --- Ingest + ask ------------------------------------------------------------


def ingest_transcript(video_id: int, transcript: str) -> dict | None:
    """Finish a video from an already-known transcript (used after Whisper
    succeeds, and by tests for the metadata-only path). Generates the
    summary, indexes transcript+summary in Phase 5 memory (category
    'educational'), and marks the video 'done'. Returns the full record,
    or None when the video does not exist."""
    record = get_video(video_id)
    if record is None:
        return None
    transcript = (transcript or "").strip()
    if not transcript:
        _set_status(video_id, STATUS_FAILED, error="transcript was empty — no speech found in this video")
        return get_video(video_id)
    summary, key_points, notes, method = summarise(transcript, record["title"])
    memory_content = (
        f"Video '{record['title']}': {summary} "
        f"Key points: {'; '.join(key_points)}"
    )
    memory_id = None
    try:
        mem = add_memory("educational", memory_content, source=f"video: {record['title']}")
        memory_id = mem.get("id")
    except ValueError:
        memory_id = None
    _set_status(
        video_id,
        STATUS_DONE,
        transcript=transcript,
        summary=summary,
        key_points=json.dumps(key_points),
        notes=json.dumps(notes),
        error=None,
        memory_id=memory_id,
    )
    done = get_video(video_id)
    if done is not None:
        done["summary_method"] = method
    return done


def process_upload_background(video_id: int, user_id: int) -> None:
    """Run pipeline in a thread so upload returns fast; app polls status.
    User context must be restored in the thread for isolation."""
    import threading
    def _run():
        current_user_id.set(user_id)
        try:
            process_upload(video_id)
        except Exception as exc:  # never leave row stuck in processing
            try:
                _set_status(video_id, STATUS_FAILED,
                            error=f"processing failed: {exc}")
            except Exception:
                pass
    threading.Thread(target=_run, daemon=True).start()


def process_upload(video_id: int) -> dict | None:
    """Run the full pipeline for an uploaded video file, synchronously
    but bounded (ffmpeg timeouts apply). Updates the row to 'done' or
    'failed' with an honest reason. Never raises for a bad file."""
    record = get_video(video_id)
    if record is None:
        return None
    path = video_dir() / record["filename"]
    if not path.is_file():
        _set_status(video_id, STATUS_FAILED, error="uploaded video file not found on the backend")
        return get_video(video_id)
    probe, reason = probe_video(path)
    if probe is None:
        _set_status(video_id, STATUS_FAILED, error=reason)
        return get_video(video_id)
    _set_status(video_id, STATUS_PROCESSING, duration_seconds=probe.get("duration_seconds"))
    audio_path, reason = extract_audio(path)
    if audio_path is None:
        _set_status(video_id, STATUS_FAILED, error=reason)
        return get_video(video_id)
    try:
        result, reason = transcribe_file(audio_path)
    finally:
        audio_path.unlink(missing_ok=True)
    if result is None:
        _set_status(video_id, STATUS_FAILED, error=reason or "transcription unavailable")
        return get_video(video_id)
    text = (result.get("text") or "").strip()
    if not text:
        _set_status(video_id, STATUS_FAILED, error="no speech detected in this video")
        return get_video(video_id)
    return ingest_transcript(video_id, text)


def search_videos(query: str, limit: int = 3) -> list[dict]:
    """Keyword search over learned videos (title counts most, then
    summary, then transcript) — used by the brain for find_video
    questions. Returns full records, best first."""
    tokens = set(tokenize(query))
    if not tokens:
        return []
    scored: list[tuple[int, dict]] = []
    for video in list_videos(limit=100):
        if video.get("status") != STATUS_DONE:
            continue
        score = 0
        for tok in tokens:
            if tok in tokenize(video.get("title", "")):
                score += 3
            if tok in tokenize(video.get("summary", "") or ""):
                score += 2
            if tok in tokenize((get_video(video["id"]) or {}).get("transcript", "") or ""):
                score += 1
        if score > 0:
            scored.append((score, video))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [v for _, v in scored[:limit]]


def ask_video(video_id: int, question: str) -> dict | None:
    """Answer a question about one learned video.

    Returns None when the video does not exist. When the video is not
    'done' yet, the reply says so honestly (with source 'unavailable').
    With Ollama reachable the local model answers from the transcript;
    otherwise the best matching transcript sentences are quoted
    (source 'extractive'), or a labelled 'not found in this video' reply.
    """
    record = get_video(video_id)
    if record is None:
        return None
    if record.get("status") != STATUS_DONE or not record.get("transcript"):
        return {
            "video_id": video_id,
            "video_title": record["title"],
            "reply": (
                f"This video ('{record['title']}') is not ready to ask about yet — "
                f"its status is '{record.get('status')}'"
                + (f": {record.get('error')}" if record.get("error") else ".")
            ),
            "source": "unavailable",
            "model": settings.ollama_model,
        }
    transcript = record["transcript"]
    context = (
        f"Video title: {record['title']}\n"
        f"Summary: {record.get('summary') or ''}\n"
        f"Key points: {'; '.join(record.get('key_points') or [])}\n\n"
        f"Transcript:\n{transcript[:8000]}"
    )
    from services.brain import ollama_allowed
    if ollama_allowed() and default_client.is_reachable():
        messages = [
            {"role": "system", "content": (
                "You answer questions about one video, using ONLY the "
                "transcript and summary below. If the answer is not in "
                "them, say so plainly instead of inventing it."
            )},
            {"role": "user", "content": f"{context}\n\nQuestion: {question}"},
        ]
        reply = default_client.chat(messages)
        if reply:
            return {
                "video_id": video_id,
                "video_title": record["title"],
                "reply": reply,
                "source": "ollama",
                "model": settings.ollama_model,
            }
    # Extractive fallback: quote the transcript sentences that best
    # match the question's content words. Greedy maximum coverage:
    # repeatedly pick the sentence covering the most question words
    # not yet covered, so a question naming two topics ("SEO and email
    # marketing") gets sentences about both, not just the two
    # highest-scoring sentences about one of them.
    qtokens = set(tokenize(question))
    sentences = _split_sentences(transcript)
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
            "video_id": video_id,
            "video_title": record["title"],
            "reply": "[extractive — from this video's transcript] " + " ".join(best),
            "source": "extractive",
            "model": settings.ollama_model,
        }
    return {
        "video_id": video_id,
        "video_title": record["title"],
        "reply": (
            "[extractive — from this video's transcript] I could not find "
            "an answer to that in this video's transcript. Try asking "
            "about something the video actually covers."
        ),
        "source": "extractive",
        "model": settings.ollama_model,
    }
