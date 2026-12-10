# Digital You — Phase 3: Voice Control

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where the user talks, chats, and sees everything. The FastAPI backend is
only the local server running on loly's PC / home server so the phone can
reach the local voice tools (Whisper STT, Piper TTS) over the LAN. There is
**no Windows desktop app, no desktop GUI, no installer, no exe, and no
tkinter/console PC app** for Digital You, and none will be built in any
future phase. All user-facing work stays in the Flutter mobile app.

## What Phase 3 built

- **Backend voice pipeline** — `backend/services/voice.py`:
  - STT: faster-whisper (Whisper) via `transcribe_file()`. The model is
    loaded lazily on first use (`VOICE_STT_MODEL`, default `tiny`); WAV
    uploads are used as-is, other formats are converted with ffmpeg when
    available. No cloud, no API key.
  - TTS: Piper via `speak_text()` — synthesises WAV bytes from text. Needs
    a Piper voice model (`.onnx` + `.onnx.json`) in `storage/voices/`,
    configured with `VOICE_TTS_MODEL`.
  - Both tools are **optional and detected, never imported at load time**:
    the backend starts and serves chat/memory even when neither is
    installed. Every failure is soft — a status flag or a `(None, reason)`
    pair, never a crash and never a fake transcript.
- **API** — new voice endpoints in `backend/api/routes.py`:
  - `GET /api/voice/status` → `{stt_available, stt_engine, stt_model,
    tts_available, tts_engine, tts_model, ffmpeg_available,
    wake_word_supported, wake_word_note}`.
  - `POST /api/voice/transcribe` (multipart `audio` file, optional
    `language`) → `{text, language, duration_seconds, segments}`.
    503 with a clear message when Whisper is unavailable, 400 for an
    empty file / unsupported format / oversize file, 422 when no file is
    sent. Uploads are deleted after processing — nothing is kept.
  - `POST /api/voice/speak` (`{"text": "..."}`) → WAV audio bytes
    (`audio/wav`). 503 with a clear message when Piper or the voice
    model is missing.
  - `GET /api/status` now also reports `voice_stt_available`,
    `voice_tts_available`, `voice_wake_word_supported`, and the version
    is `0.3.0` / phase `"3"`.
- **Config** — `VOICE_STT_MODEL=tiny`, `VOICE_TTS_MODEL=
  en_US-lessac-medium.onnx`, `VOICE_UPLOAD_DIR=uploads` (relative to the
  storage dir, or an absolute path), `VOICE_MAX_UPLOAD_MB=25`
  (see `backend/.env.example`).
- **Voice dependencies** — `backend/requirements-voice.txt`
  (`faster-whisper`, `piper-tts`). Deliberately NOT in the core
  `requirements.txt`, so a failed voice install can never break
  chat/memory. Install with `pip install -r requirements-voice.txt`.
- **Mobile** — new `mobile/lib/services/voice_service.dart`:
  `record` (mic capture) + `audioplayers` (play TTS replies) +
  `permission_handler` (mic permission) + `path_provider` (temp files).
  Tap the mic to record, tap again to stop and transcribe; the transcript
  is sent to chat automatically. Speaker button on each assistant message
  plays it back with Piper; tap again (or Cancel) to interrupt.
  Home screen shows a voice-status card and the last thing heard.
  Wake word: **not in this phase** — openWakeWord needs an on-device
  model and is not bundled; recording starts only when the user taps.
- **Version** — app `0.3.0`, backend `0.3.0`, phase `"3"`.

## Install voice on Windows (PC backend)

```powershell
# 1. ffmpeg — needed only to convert non-WAV uploads (MP3/M4A from the phone).
#    Download from https://www.gyan.dev/ffmpeg/builds/ and add ffmpeg.exe to PATH.
#    (The phone records AAC/M4A, so install ffmpeg for real use.)
ffmpeg -version

# 2. Voice tools (in the backend venv):
cd digital-you\backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-voice.txt

# 3. Whisper model — downloaded automatically on first transcription:
#    VOICE_STT_MODEL=tiny (~75 MB, fastest) | base (~145 MB) | small (~470 MB)
#    First transcription needs internet once, then it works offline.

# 4. Piper voice model — download a voice into storage\voices\ :
#    https://huggingface.co/rhasspy/piper-voices
#    e.g. en_US-lessac-medium: en_US-lessac-medium.onnx + .onnx.json
#    Then in .env: VOICE_TTS_MODEL=en_US-lessac-medium.onnx

# 5. Restart the backend and check:
uvicorn main:app --host 0.0.0.0 --port 8000
curl http://localhost:8000/api/voice/status
#    -> {"stt_available":true,"tts_available":true,"wake_word_supported":false,...}
```

## Test on the phone (real voice)

```powershell
cd digital-you\mobile
flutter pub get
flutter run --dart-define BACKEND_URL=http://192.168.1.10:8000   # your PC's LAN IP
```

- Home → tap the mic → speak → tap again → the transcript appears as
  "You said", and the voice-status card says "Voice ready (Whisper + Piper)".
- Chat → mic button → speak a question → the transcript is sent as a chat
  message and the brain answers → tap the speaker icon on the reply to
  hear it spoken back. Tap the speaker again to interrupt.
- With Whisper/Piper NOT installed: the app shows the backend's message
  ("speech recognition is not available: faster-whisper is not installed…")
  instead of a fake transcript — that is the intended behaviour.

## What was tested (this VM, 2026-12-10)

- `python3 -m py_compile` all backend + test files: **PASS**
- `pytest tests -v`: **88 passed, 0 failed** (Phase 1: 6, Phase 2: 67,
  Phase 3: 15 new — voice status shape/flags, transcribe no-file 422,
  empty-file 400, unsupported-format 400, tiny generated WAV → honest
  503 naming Whisper, no uploads left behind, speak → honest 503 naming
  Piper, speak empty 422, chat + health regression).
- Live `uvicorn` + curl (Whisper/Piper not installed): `/health` ok,
  `/api/voice/status` → `stt_available:false, tts_available:false,
  ffmpeg_available:true, wake_word_supported:false`; `/api/voice/speak`
  → 503 naming piper-tts; `/api/voice/transcribe` (1 s tone WAV) → 503
  naming faster-whisper; empty upload → 400; `/api/chat` fallback still
  works; `/api/status` phase `"3"`, version `0.3.0`.
  - One live-test hiccup, found and fixed during testing: the first
    server on port 8123 was a leftover Phase 2 process (it answered
    version 0.2.0 with voice endpoints 404). Re-ran on a fresh port
    (8124) and verified the real Phase 3 build.
- Repo clean after tests: no `__pycache__`, `*.db`, `.pytest_cache`,
  venv, binaries, or leftover audio uploads.

## What was NOT tested

- **No real Whisper transcription and no real Piper speech.** Neither
  tool is installed on this Linux VM, so no real transcript or real
  spoken audio was ever produced here. The Whisper/Piper code paths were
  exercised only through their unavailable branches (status flags, 503
  messages, validation). A real voice test needs loly's PC with
  `requirements-voice.txt` installed, a Whisper model downloaded, and a
  Piper voice in `storage/voices/` (commands above), plus the phone app.
- **No Flutter build.** Flutter/Dart are not installed on this VM, so
  `flutter analyze` / `flutter pub get` / `flutter run` and the widget
  test were not run. The Dart changes are small and were reviewed by
  hand (null-safe, same patterns as Phases 1–2), but they need loly's
  PC with the Flutter SDK to confirm. The new packages (`record`,
  `audioplayers`, `permission_handler`, `path_provider`) are real,
  published packages — but their versions were not resolved here.
- **No wake word.** openWakeWord is documented as optional and is not
  bundled; there is no always-on listening in this phase.
- **No live Ollama model run** (same honest gap as Phase 2) — the chat
  fallback path was tested, the model path only with a mocked client.
