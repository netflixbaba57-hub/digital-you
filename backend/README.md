# Backend — Digital You (Phase 3)

> This backend is **only the local server the phone connects to over LAN**.
> Digital You is a mobile app — there is no desktop app, exe, or installer.

Python 3.11+ / FastAPI. Local only — no paid APIs, no external keys.

## Run (Windows PowerShell)

```powershell
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Run (Linux / macOS)

```bash
cp .env.example .env
python3 -m venv /tmp/digital-you-venv
source /tmp/digital-you-venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Endpoints

| Method | Path | Description |
| ------ | ---- | ----------- |
| GET | `/health` | Liveness check |
| GET | `/api/status` | Version, phase, Ollama reachability |
| POST | `/api/chat` | `{"message": "...", "history": [...]}` → `{reply, source, model, intent, tool, confidence}`; Ollama reply, or labelled fallback if Ollama is down |
| GET | `/api/models` | `{reachable, models, model}` — models pulled in local Ollama |
| GET | `/api/voice/status` | `{stt_available, tts_available, ffmpeg_available, wake_word_supported, ...}` — honest voice capability flags |
| POST | `/api/voice/transcribe` | Multipart `audio` upload → `{text, language, duration_seconds, segments}`; 503 when Whisper is not installed |
| POST | `/api/voice/speak` | `{"text": "..."}` → WAV audio bytes; 503 when Piper / the voice model is not installed |
| GET | `/api/memory?category=personal` | List memories |
| POST | `/api/memory` | `{"category": "...", "content": "...", "source": "..."}` |
| DELETE | `/api/memory/{id}` | Delete one memory |

## Voice (optional, Phase 3)

Voice tools are NOT in `requirements.txt` — install them only if you want
real voice on the backend:

```powershell
pip install -r requirements-voice.txt   # faster-whisper + piper-tts
```

- Whisper model (`VOICE_STT_MODEL`, default `tiny`) is downloaded by
  faster-whisper on first use (internet once, then offline).
- Piper voice: download a voice (e.g. `en_US-lessac-medium`, `.onnx` +
  `.onnx.json`) from https://huggingface.co/rhasspy/piper-voices into
  `storage/voices/` and set `VOICE_TTS_MODEL` to its `.onnx` filename.
- ffmpeg (for non-WAV uploads from the phone): https://www.gyan.dev/ffmpeg/builds/
- Without these, `/api/voice/status` reports `stt_available`/`tts_available`
  as false and the voice endpoints answer 503 with a clear message.
  Wake word (openWakeWord) is optional and NOT bundled — see `docs/PHASE-3.md`.

## Tests

```bash
python -m pytest ../tests -v
```

Phase 2 adds the local AI brain (Ollama + intent classifier + history); see `docs/PHASE-2.md`.

Memory is SQLite (`storage/digital_you.db`, created on first run, git-ignored).
Phase 5 moves this to PostgreSQL + pgvector with local embeddings.
