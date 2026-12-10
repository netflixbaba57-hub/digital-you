# Digital You — Phase 11: Final deployment

**Mobile-first — read this first.** Digital You is a **mobile
application**, not a PC application. The Flutter mobile app is the
main product. The FastAPI backend only runs on loly's PC / home
server so the phone can reach it over the LAN. There is **no Windows
desktop app, no desktop GUI, no installer, no exe, and no
tkinter/console PC app** for Digital You. The `.bat` files in
`scripts/` only install and start the *backend server*.

## What Phase 11 built

No new features and no new endpoints — Phase 11 is the deployment
pack that lets loly install and run the whole system himself.

### Deployment scripts (`scripts/`)

- `install-backend.bat` — checks Python, copies `.env.example` to
  `.env` only if `.env` does not exist yet (your settings are never
  overwritten), creates `.venv`, installs `backend/requirements.txt`.
- `start-backend.bat` — refuses to run before install, then starts
  `uvicorn main:app --host 0.0.0.0 --port 8000`. Keep the window open
  while using the app.
- `stop-backend.bat` — finds the PID listening on port 8000 via
  `netstat` and kills only that PID (it does not kill every Python
  process on the PC).

### System healthcheck (`backend/scripts/healthcheck.py`)

- Stdlib only (`urllib`) — runs with plain `python`, no venv needed.
- Checks the existing endpoints `/health`, `/api/status`,
  `/api/models`, `/api/voice/status`, `/api/integrations`,
  `/api/security/status` and prints a PASS / WARN / FAIL table.
- **WARN is not a failure**: Ollama not running, no voice tools, no
  integrations configured are expected on a fresh install. FAIL means
  the endpoint is unreachable, returns an HTTP error, or reports the
  wrong version/phase. Exit code 0 = no FAIL, 1 = a FAIL.
- Prints no secrets — only booleans, counts and version strings.

### Docs

- `docs/DEPLOYMENT.md` — the single complete install guide: PC
  backend + Ollama + Whisper/Piper + ffmpeg, phone app install via
  `flutter run` / release APK steps, LAN setup, first-run checklist,
  troubleshooting table, updating later, and what is NOT in this release.
- `docs/FINAL-SYSTEM.md` — what the final system has (all 11 phases),
  feature checklist with what works / what needs loly, the full test
  evidence table, honest limits, and data/privacy notes.

### Version bump — v1.1.0 / phase "11"

The release version genuinely changed, so it was updated
consistently everywhere: `backend/main.py` (`APP_VERSION`,
`APP_PHASE`), `backend/api/routes.py` (`/api/status` and
`/api/security/status`), `mobile/pubspec.yaml` (`1.1.0+2`),
Settings → About text, and the 15 status assertions in
`tests/test_backend.py` + `tests/test_phase2.py` …
`tests/test_phase10.py` (now asserting `phase == "11"` /
`version == "1.1.0"`). The backup *format* version stays `1.0.0`
(the format did not change) — its test assertion was left alone.

## Tests

- New: `tests/test_phase11.py` — 7 tests. Healthcheck against a
  canned local HTTP server: all-PASS on a healthy backend; WARN-only
  (exit 0) on a fresh install (no Ollama, no voice tools, no
  integrations); all-FAIL (exit 1) when the backend is down; FAIL on
  a wrong version; no secret value ever appears in a check detail;
  the real backend reports v1.1.0 / phase "11"; the deployment pack
  files exist and contain no secrets.
- Full suite: **256 passed, 0 failed** (`pytest tests -q`).
- Live test: fresh uvicorn on a temp DB + `healthcheck.py` against
  it — the table showed the real status (see below); server killed
  afterwards.

## Live healthcheck output (this VM, temp DB, no Ollama / no voice tools)

```
Digital You healthcheck — http://127.0.0.1:18001
Check               Result  Detail
----------------------------------------------------------------------------------------------------
Backend health      PASS    version 1.1.0 — backend up
System status       PASS    v1.1.0 phase 11, Ollama not running (model llama3.1:8b), memories via /api/memory, responder mode manual
AI models (Ollama)  WARN    Ollama not running — chat answers with the labelled fallback; run Ollama + pull a model for real AI replies
Voice               WARN    not installed: Whisper STT, Piper TTS — voice/video fall back honestly; see docs/DEPLOYMENT.md
Integrations        WARN    5 platforms, none configured — set up a platform in .env to use it (Phase 7)
Security            PASS    encryption on (file), 0 stored item(s), 0 token(s) stored (names only)
----------------------------------------------------------------------------------------------------
All core checks PASS (3 WARN — optional parts not set up yet, core works without them).
```

(The exact port and counts vary per run; the shape is what matters:
core PASS, optional parts WARN, no FAIL.)

## Live verification (2026-12-10, after v1.1.0 — this VM)

The gaps listed below were closed on this Linux VM after the v1.1.0
release. Version stays **1.1.0** (the fixes are patch-level; no
version/phase assertion needed changing, and the full suite still
passes 256/256).

- **Flutter — DONE:** Flutter 3.50.2 stable + Dart 3.14.2 installed
  outside the repo (`~/tools/flutter`). `flutter pub get` resolved
  107 dependencies. `flutter analyze` → **No issues found!**
  `flutter test` → **1/1 passed** (home screen dashboard + mic
  button). Fixes made: migrated imports to the official
  `material_ui` package (Flutter 3.50 formally deprecates
  `package:flutter/material.dart` — see docs.flutter.dev), fixed a
  real `_searching` vs `searching` typo in `memory_screen.dart`, a
  `_draft` method/field collision, `ActionChip(label:)` now needing
  a Widget, and the widget test (SharedPreferences mock + tall
  viewport). Android scaffold regenerated (`flutter create
  --platforms=android` — previously only the manifest existed, so
  no APK could ever build); manifest preserved byte-for-byte.
  **APK build: SKIPPED, sandbox-blocked, not a project problem** —
  Gradle 9.5.0 runs but its daemon fails "Could not dispatch a
  message to the daemon" (Broken pipe): this VM intercepts TCP from
  JVM processes and the Gradle daemon needs loopback TCP. Build the
  APK on loly's PC — all project-side prerequisites are in place.
- **Live Ollama — DONE:** Ollama v0.40.21 installed outside the
  repo (`~/tools/ollama`), model `qwen2.5:0.5b` pulled (397 MB).
  Real `POST /api/chat` "What is the capital of France?" →
  `source: "ollama"`, `model: "qwen2.5:0.5b"`, reply *"The capital
  of France is Paris."* Real multi-step task ran `done` (3 steps);
  real video summary via Ollama (`method: "ollama"`). Caveat: the
  tiny 0.5b model ignored injected memory context on a direct
  question even though the backend correctly supplied it
  (`memory_used: true`) — a small-model limit, not a backend bug;
  use ≥3b on loly's PC.
- **Real voice — DONE:** faster-whisper 1.0.3 + piper-tts 1.9.0,
  Whisper `tiny` (~75 MB), Piper voice `en_US-lessac-medium`
  (63 MB). Round-trip: Piper spoke *"Hello, this is Digital You."*
  (74,284-byte WAV, 1.68 s) → Whisper transcribed it back as
  *"Hello, this is DigitalU."* (tiny model merges the two words).
  `POST /api/voice/speak` → HTTP 200, `audio/wav`, 82,476 bytes,
  valid WAV (ffprobe-verified, 1.87 s).
- **Bugs found live and fixed (4):**
  1. Ollama falsely "unreachable": httpx raised `InvalidURL` on
     every request because `NO_PROXY` on this VM contains bracketed
     IPv6 entries (`[::1]`, `[fd8b:...]`). Fix:
     `trust_env=False` on all Ollama calls in
     `backend/services/ollama_client.py` (cloud connectors
     untouched — they genuinely need the egress proxy).
  2. `backend/requirements-voice.txt` uninstallable:
     `piper-tts==1.2.0` needs `piper-phonemize~=1.1.0`, which has
     no cp312 manylinux wheel → pin raised to `piper-tts==1.9.0`.
  3. Silent empty TTS: piper-tts ≥1.3 `synthesize()` is a
     generator yielding `AudioChunk`s; the old call produced a
     valid-looking but empty 44-byte WAV with HTTP 200. Fixed to
     iterate chunks and write `chunk.audio_int16_bytes`.
  4. No-speech audio → 503: faster-whisper with `vad_filter`
     raises `ValueError: max() iterable argument is empty` on
     silence; now returns HTTP 200 with an empty transcript.
- **`.bat` scripts — review-verified:** all three scripts check
  out against the real repo layout (paths, commands, env vars);
  they were **not executed on Windows** here — see the note in
  `docs/DEPLOYMENT.md`.
- Full suite after all fixes: **256 passed, 0 failed**
  (`pytest tests -q`, clean venv, Ollama/voice not installed in
  that venv). All live servers killed afterwards; ports closed.

## Still NOT tested here

- APK install + on-phone test (mic recording, playback, LAN
  connect, biometric lock, offline banner) — needs loly's phone.
- iOS build (no macOS / Xcode) — impossible on this VM.
- Real platform sends (no user credentials here).
- Biometric / battery on a real phone.
- Postgres/pgvector, Celery, HTTPS, wake word, voice cloning —
  later upgrades, out of scope; docs already say so.
