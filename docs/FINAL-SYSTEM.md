# Digital You — Final system (v1.1.0, Phase 11)

**Mobile application — not a PC application.** The Flutter mobile app
is the main product. The FastAPI backend only runs on your own PC /
home server so the phone can reach the local AI brain over the LAN.
There is no Windows desktop app, desktop GUI, installer, exe, or
tkinter/console PC app. The `.bat` files only install/start the
backend server.

Free / open-source only. No paid AI APIs, no external API keys, no
subscriptions for the core system.

## Feature checklist

| # | Feature | Status | What works | Still needs loly |
|---|---|---|---|---|
| 0 | Environment | ✅ Done | Windows setup documented (Git, Python, Flutter, Android Studio, Ollama) | Install on his PC |
| 1 | App foundation | ✅ Done | Flutter app: mic-centred Home, Chat, Memory, Videos, Integrations, Responder, Settings; FastAPI backend `/health`, `/api/status`, `/api/chat`, `/api/memory` (SQLite) | Flutter build + run on his PC/phone |
| 2 | Local AI brain | ✅ Done | Real Ollama client, local intent classifier (56 phrasings), context/history, tool selection, labelled fallback when Ollama is down | Ollama + a pulled model on his PC for real replies |
| 3 | Voice control | ✅ Done | Whisper STT + Piper TTS endpoints, tap-to-talk, interrupt, voice-status card; honest 503 when tools missing | faster-whisper + Piper voice model on his PC; real phone test |
| 4 | Personality | ✅ Done | Style learning from his own samples (greeting, Roman Urdu ratio, tone, length); safety guard — never literally him, never commits to meetings/payments | His real message samples; live styled reply |
| 5 | Permanent memory | ✅ Done | 6 categories, local semantic search, duplicate merge, update/delete, source refs, chat uses stored memory (`memory_used`), restart persistence proven | Real Postgres/pgvector is a later upgrade, not built |
| 6 | Video learning | ✅ Done | Upload MP4/MOV, ffmpeg probe+audio extract, Whisper transcribe, Ollama/extractive summary, indexed into memory, ask-about-video, delete | Real Whisper + live Ollama summary; no vision model yet (transcript only); synchronous processing |
| 7 | Integrations | ✅ Done | WhatsApp Business, Telegram Bot, Gmail OAuth, Messenger, Instagram — official APIs only, draft-only in app, double-gated send, audit log without message bodies | His own developer accounts + credentials; real sends |
| 8 | AI responder | ✅ Done | 4 modes (default Manual), template-only replies, decision engine + approval queue + history, never confirms meetings/money, private-info blocked unapprovable | Real auto-reply to a real person |
| 9 | Advanced intelligence | ✅ Done | Multi-step task planner, follow-up resolution, Roman Urdu/English, fuzzy search, .txt/.md document Q&A, reminders, ranked notifications | Live Ollama answer in a task — ✅ done 2026-12-10 with `qwen2.5:0.5b` (task ran `done`); no daemon/push yet |
| 10 | Security & optimisation | ✅ Done | Fernet encryption at rest for personality samples, encrypted token store, security headers, rate limiting, caching, backup export/import, erase with confirm, biometric lock + offline banner | Biometric on a real device; still plain HTTP on LAN only |
| 11 | Final deployment | ✅ Done | Deployment pack: install/start/stop scripts, healthcheck script, install guide, this summary | APK build + install on his phone; iOS build (Mac/Xcode) |

## What the final system has

- **Android application** — Flutter source in `mobile/`; build with
  `flutter build apk --release --dart-define BACKEND_URL=http://<PC-LAN-IP>:8000`
  (APK not built here — see honest limits).
- **iOS application** — Flutter source builds for iOS from a Mac with
  Xcode; **not tested here**.
- **Self-hosted AI backend** — Python + FastAPI in `backend/`, runs on
  the user's own PC; `scripts/install-backend.bat` /
  `scripts/start-backend.bat` / `scripts/stop-backend.bat`.
- **Local language model** — Ollama (Llama / Qwen / Gemma); the
  backend talks to it over `http://localhost:11434`.
- **Local voice recognition** — Whisper / faster-whisper (optional
  install, `backend/requirements-voice.txt`).
- **Local voice generation** — Piper TTS (optional install).
- **Long-term memory** — SQLite + local hashing embeddings.
- **Video learning** — ffmpeg + Whisper + Ollama/extractive summary.
- **Personality learning** — style profile from the user's own samples.
- **Communication connectors** — 5 official-API connectors, draft-only
  by default, double-gated send.
- **Security and backup systems** — encryption at rest, token store,
  rate limiting, headers, backup export/import, erase, biometric lock.

## Test evidence (backend pytest, this VM)

| Phase | Tests passed | Notes |
|---|---|---|
| 0–1 | 6 | Health, status, chat fallback, memory add/list/delete |
| 2 | 73 total | +56 intent phrasings, mocked Ollama, fallback, models |
| 3 | 88 total | Voice status/transcribe/speak, honest 503s |
| 4 | 106 total | Personality profile, style-test, safety guard |
| 5 | 127 total | Semantic search, duplicate merge, categories, restart persistence |
| 6 | 151 total | Video upload/ask/delete, extractive summary, ffmpeg probe |
| 7 | 177 total | Connectors, draft, double-gated send, audit |
| 8 | 210 total | Responder modes, decide/approve/reject, history |
| 9 | 234 total | Multi-step tasks, follow-ups, fuzzy search, documents, reminders |
| 10 | 249 total | Encryption, tokens, rate limiting, cache, backup round-trip, erase |
| 11 | 256 total | +7 healthcheck tests (all-pass, fresh-install WARNs, backend-down FAIL, wrong-version FAIL, no-secrets, deployment-pack files) |

Full per-phase evidence lives in `docs/PHASE-0-1.md` … `docs/PHASE-11.md`.
Every phase was run live against a fresh uvicorn server on this VM
before it was marked done; the server was killed afterwards each time.

## Live verification (2026-12-10, after v1.1.0)

The remaining gaps were closed on this Linux VM after the release.
Version stays **1.1.0** (patch-level fixes; suite still 256/256).

- **Flutter:** Flutter 3.50.2 + Dart 3.14.2 installed outside the
  repo. `flutter analyze` → **No issues found**, `flutter test` →
  **1/1 passed**. Migrated to the official `material_ui` package
  (Flutter 3.50 deprecates `package:flutter/material.dart`), fixed a
  real `_searching` typo and a `_draft` collision, regenerated the
  missing Android scaffold. **APK build skipped** — this VM blocks
  loopback TCP from JVM processes, so the Gradle daemon cannot
  dispatch; all project-side prerequisites are in place, build it
  on loly's PC.
- **Live Ollama:** Ollama v0.40.21 + `qwen2.5:0.5b` (397 MB).
  Real `/api/chat` → `source: "ollama"`, *"The capital of France
  is Paris."* Real multi-step task `done`; real Ollama video
  summary. Tiny-model caveat: 0.5b ignores injected memory context
  — use ≥3b on loly's PC.
- **Real voice:** faster-whisper 1.0.3 (tiny) + piper-tts 1.9.0
  (`en_US-lessac-medium`). Piper → Whisper round-trip: *"Hello,
  this is Digital You."* transcribed back as *"Hello, this is
  DigitalU."* `/api/voice/speak` → real 82,476-byte WAV.
- **4 real bugs found live and fixed:** (1) Ollama falsely
  unreachable — httpx `InvalidURL` from bracketed IPv6 entries in
  `NO_PROXY`; fixed with `trust_env=False` on Ollama calls only.
  (2) `piper-tts==1.2.0` uninstallable on Python 3.12 Linux (no
  cp312 wheel for `piper-phonemize`) → pin raised to 1.9.0.
  (3) Silent empty TTS — piper-tts ≥1.3 `synthesize()` is a
  generator; backend now iterates `AudioChunk`s (old code made an
  empty 44-byte WAV with HTTP 200). (4) No-speech audio crashed
  Whisper VAD (`max() empty`) → now an empty transcript, HTTP 200.
- **`.bat` scripts:** review-verified against the real repo layout;
  not executed on Windows (see `docs/DEPLOYMENT.md`).

## Honest limits — what was NOT tested here

- **APK install / on-phone test:** no phone here. The APK builds
  from the repo on a normal PC (see above for the VM-only Gradle
  block); install + mic / playback / LAN / biometric / offline
  behaviour still need loly's phone.
- **iOS:** no macOS / Xcode here; no iOS build, no signing, no store listing.
- **Live Ollama / Whisper / Piper:** ✅ done 2026-12-10 (see
  above) — real `qwen2.5:0.5b` chat, real Whisper/Piper round-trip.
  What still needs loly's PC: a **bigger model** (≥3b — the 0.5b
  model ignores injected memory context) and a **real video with
  speech** uploaded from the phone (transcribe → Ollama summary
  end-to-end through the API).
- **Real platform sends:** no real WhatsApp / Telegram / Gmail /
  Messenger / Instagram accounts or credentials here. Sends were
  exercised through mocked providers and the 403/409 gates.
  WhatsApp personal-account automation and Snapchat personal-chat
  automation have no approved API — they are not in this app.
- **Biometrics / battery / network:** biometric lock, battery use and
  network-interruption behaviour were not tested on a real device.
- **Background jobs:** no Celery / daemon / push notifications.
  Reminders and notifications are ranking-only while the backend runs.
- **HTTPS:** plain HTTP on the LAN only. Do not expose port 8000 to
  the internet.
- **Postgres/pgvector:** SQLite + hashing embeddings only; the
  Postgres upgrade is a documented later step, not built.
- **Voice cloning / wake word:** F5-TTS is research only (not built);
  openWakeWord is optional (not bundled).

## Data & privacy

- All personal data lives in `backend/storage/` on the user's own PC
  (SQLite + uploads). It is never synced anywhere and never committed
  (git-ignored). Backups are local JSON files the user controls.
- Personality samples are Fernet-encrypted at rest; tokens are stored
  encrypted and only their names are ever listed. No token or secret
  is ever printed — including by the Phase 11 healthcheck.
- The AI never claims to be literally the user, never confirms a
  meeting or a payment, and never discloses private information.
  Sending a message to another person always needs an explicit
  approval plus the platform's `*_ENABLED` flag.

## Where to start

Read `docs/DEPLOYMENT.md` — it is the single complete install guide
(PC backend + Ollama + voice/video tools + phone app + first-run
checklist + troubleshooting). Then run
`python backend/scripts/healthcheck.py` with the backend up: no FAIL
rows means the system is ready.
