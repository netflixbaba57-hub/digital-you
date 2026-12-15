# Digital You — app v1.2.0 / backend v1.1.0 (Phases 0–11 + multi-server)

**Mobile application — not a PC application.** Digital You is a Flutter
**mobile app**; that app is the main product. The FastAPI backend only runs
on loly's own PC / home server so the phone can reach the local AI brain
over the LAN. There is no Windows desktop app, desktop GUI, installer, exe,
or tkinter/console PC app for Digital You, and none will be built.

Standalone, self-hosted personal AI. Free / open-source only.
No paid AI APIs, no external API keys, no subscriptions for the core system.

- **Mobile app:** Flutter (`mobile/`) — voice-first UI, dashboard, conversation, memory, integrations, Tools, settings. **Multi-server login:** save many backend servers (presets: live IP `http://103.177.241.50:1123`, LAN `http://192.168.9.198:1123`), add/edit/delete/select any of them on the login page or in Settings; the login page always appears on a fresh install and each server keeps its own session token.
- **Local backend:** Python + FastAPI (`backend/`) — runs on your own Windows PC / home server.
- **Local AI brain:** Ollama (Phase 2 — real integration: the backend talks to your
  local Ollama model, classifies intent locally, and falls back to a
  clearly-labelled local reply when Ollama is not running; no model is
  required to run the app, but a pulled model is required for real AI replies).
- **Voice:** local Whisper STT + Piper TTS (Phase 3 — optional tools; the
  app records on the phone, your PC transcribes and speaks back; when the
  tools are not installed the app says so honestly instead of faking it.
  No wake word yet — openWakeWord is optional, not bundled).
- **Personality:** style learning from your own messages (Phase 4 — SQLite samples, Roman Urdu / English mix, tone, greeting, reply length; safety guard: never literally you, never commits to meetings/payments). F5-TTS voice cloning is research/optional only — NOT bundled.
- **Memory:** SQLite + local hashing embeddings in Phase 5 (semantic
  search, categories, duplicate merge, source references; PostgreSQL +
  pgvector is the later scale-up, same API).
- **Video learning:** Phase 6 — upload a video you own from the phone,
  ffmpeg extracts audio, local Whisper transcribes, Ollama (or a
  labelled extractive summary) summarises, and the result is indexed
  in memory as `educational` so you can ask about it any time. Only
  authorised videos — never downloads online videos.

> Honest limits (Phase 8): no real auto-reply to a real person was
> run on this Linux VM (no accounts/credentials here — sends were
> only exercised through mocked provider calls and the honest
> 409/403 gates), and the Flutter build was not run here either —
> both need loly's PC + phone + his own developer accounts. The
> responder answers only with template replies, never confirms a
> meeting or a payment, never discloses private information, and
> sending is double-gated on the backend (Phase 7) plus an explicit
> approval in the app. WhatsApp / Gmail / Instagram / Facebook can
> only ever work through their official account permissions and
> supported integrations; no architecture can guarantee unrestricted access to them.

## Install — start here

**Read [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)** — the single
complete install guide (PC backend + Ollama + voice/video tools +
phone app + first-run checklist + troubleshooting). Short version:

```powershell
git clone https://github.com/netflixbaba57-hub/digital-you.git
cd digital-you
.\scripts\install-backend.bat
.\scripts\start-backend.bat
# then in mobile/: flutter run --dart-define BACKEND_URL=http://<PC-LAN-IP>:8000
```

Check the system any time with the backend running:
`python backend\scripts\healthcheck.py` — no FAIL rows means ready.
Full final summary: [`docs/FINAL-SYSTEM.md`](docs/FINAL-SYSTEM.md).

## Phase 0 — Windows setup

Install, in this order:

1. **Git** — https://git-scm.com/download/win
2. **Python 3.11+** — https://www.python.org/downloads/windows/ — tick **"Add python.exe to PATH"**
3. **Visual Studio Code** — https://code.visualstudio.com/
4. **Flutter SDK** — https://docs.flutter.dev/get-started/install/windows
   (also installs Dart; run `flutter doctor`)
5. **Android Studio** — https://developer.android.com/studio (for Android SDK + emulator / device testing)
6. **Ollama** — https://ollama.com/download (optional in Phase 1, required from Phase 2 for real AI replies)
   - After installing, pull the default model: `ollama pull llama3.1:8b`
   - Lighter alternative on 8 GB RAM: `ollama pull qwen2.5:3b`; also `qwen2.5:7b` / `gemma2:9b`
   - 16 GB RAM is a reasonable start; 32 GB is better for larger models. A GPU helps but is not mandatory.

Verify on Windows (PowerShell):

```powershell
git --version
python --version
flutter doctor
ollama --version
```

## Phase 1 — Run it

### 1. Backend (your PC)

```powershell
cd digital-you\backend
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

Check in a browser: http://localhost:8000/health → `{"status":"ok",...}`

Find your PC's LAN IP (PowerShell: `ipconfig` — look for IPv4, e.g. `192.168.1.10`).
Your phone must be on the same Wi-Fi / LAN.

### 2. Mobile app

```powershell
cd digital-you\mobile
flutter pub get
# Emulator (backend on same PC):
flutter run --dart-define BACKEND_URL=http://10.0.2.2:8000
# Real phone on same LAN (replace with YOUR PC's LAN IP):
flutter run --dart-define BACKEND_URL=http://192.168.1.10:8000
```

Without `--dart-define`, the app defaults to `http://10.0.2.2:8000` (Android emulator
alias for the host PC). The Settings screen also lets you type the backend URL in-app.

### 3. Completion test (Phase 1)

- [ ] App opens on Android, dashboard shows.
- [ ] Status card shows backend reachable (`/health` OK).
- [ ] Type a message in Conversation → backend replies (Ollama model if running, labelled fallback if not; the label under the reply shows source • model • intent).
- [ ] Add a memory in Memory screen → it persists after app restart (SQLite on backend).
- [ ] Works with the phone on the same LAN; no internet needed for core chat/memory.

## Phase 2 — Local AI brain (done, see `docs/PHASE-2.md`)

- Real Ollama client (`/api/tags`, `/api/chat`, `/api/generate`), brain with system prompt + last-10-turn history, local rule-based intent classifier (56 phrasings tested: greeting / time / memory / video / reminder / status / general / unknown), tool selection (`memory_search`, `video_search`, `reminder`).
- `POST /api/chat` returns `{reply, source, model, intent, tool, confidence}`; `GET /api/models` lists pulled models. When Ollama is down the app answers with a labelled fallback and never crashes.
- Backend tests: **73 passed, 0 failed** (`pytest tests -v`). Live-model test still needs a PC with Ollama + a pulled model — see `docs/PHASE-2.md`.

## Phase 3 — Voice control (done, see `docs/PHASE-3.md`)

- Local Whisper STT (`POST /api/voice/transcribe`, multipart audio → text) and Piper TTS (`POST /api/voice/speak`, text → WAV), plus `GET /api/voice/status` with honest availability flags. Both tools are optional: when not installed the endpoints answer 503 with a clear message and the app shows it — never a fake transcript or fake audio.
- Mobile: tap-to-talk mic on Home and in Chat (record → transcribe → auto-send), speaker button on assistant replies (Piper playback, tap again to interrupt), Cancel while recording, voice-status card on Home. No wake word yet (openWakeWord optional, not bundled).
- Backend tests: **88 passed, 0 failed** (`pytest tests -v`). Real voice test still needs a PC with `backend/requirements-voice.txt` installed + a Piper voice model, and the phone app — see `docs/PHASE-3.md`.

## Phase 4 — Personality & voice style (done, see `docs/PHASE-4.md`)

- Style learning from your own messages: Settings → Personality — add samples, see the learned profile (language, tone, greeting, reply length), Test my style, Reset. Backend endpoints: `POST /api/personality/samples`, `GET /api/personality/profile`, `POST /api/personality/reset`, `GET /api/personality/style-test`.
- Safety guard in every brain prompt: the AI is never literally you, never agrees to meetings/payments/purchases, never discloses private info.
- Voice cloning NOT built: F5-TTS is research/optional only — no recordings, no voice model.
- Backend tests: **106 passed, 0 failed** (`pytest tests -v`). Live Ollama styled reply + Flutter build still need a PC with Ollama/Flutter — see `docs/PHASE-4.md`.

## Phase 5 — Permanent AI memory (done, see `docs/PHASE-5.md`)

- Local hashing embeddings in SQLite: semantic search (`GET /api/memory?q=...`, ranked with scores), six categories with counts, duplicate merge (same fact stored once), source references, update (re-embeds) + delete, chat returns `memory_used` / `memory_ids` and quotes the memory it used. Old Phase 1–4 rows are migrated + backfilled, nothing is lost.
- Mobile: Memory screen with semantic search box, category chips with counts, add with category + source, edit, delete, match % on results.
- Backend tests: **127 passed, 0 failed** (`pytest tests -v`). Live restart test passed — memory survives a backend stop/start. Real Postgres/pgvector is the documented upgrade path, not built in this phase; Flutter build + live Ollama reply still need a PC with Ollama/Flutter — see `docs/PHASE-5.md`.

## Phase 6 — Video learning (done, see `docs/PHASE-6.md`)

- Upload a video you own from the phone (Videos → Upload video, `.mp4` / `.mov` / `.mkv` / `.webm`, max 100 MB by default): ffmpeg extracts the audio, local Whisper transcribes it, Ollama summarises it when reachable (otherwise a clearly-labelled extractive summary), and the result is indexed in memory as `educational` (source `video: <title>`).
- Endpoints: `POST /api/videos/upload`, `GET /api/videos`, `GET /api/videos/{id}`, `DELETE /api/videos/{id}`, `POST /api/videos/{id}/ask`. Asking a video quotes its transcript (extractive, greedy coverage) or answers via Ollama; a failed video answers "not ready" with its honest reason. Chat `find_video` now searches learned videos instead of the old stub message.
- Mobile: Videos screen with upload + title, status chips, detail page (summary, key points, topics, transcript, ask box). Only authorised videos — the app never downloads online videos.
- Backend tests: **151 passed, 0 failed** (`pytest tests -v`). Live test passed, including restart persistence (a learned video stays askable after a backend restart). Real Whisper transcription + live Ollama summary + Flutter build still need a PC with ffmpeg / faster-whisper / Ollama / Flutter — see `docs/PHASE-6.md`.

## Phase 7 — Communication integrations (done, see `docs/PHASE-7.md`)

- Official APIs only: WhatsApp Business Cloud, Telegram Bot, Gmail OAuth, Messenger Platform, Instagram Messaging — one connector module per platform in `backend/connectors/`, all sharing one base interface. Snapchat was investigated and has no approved personal-chat API, so there is no Snapchat connector.
- Endpoints: `GET /api/integrations` (status of all 5, no secrets), `POST /api/integrations/{platform}/test` (dry-run, never sends), `POST /api/integrations/{platform}/draft` (suggested reply from the local brain, `sent: false` always), `POST /api/integrations/{platform}/send` (double-gated: explicit `"approved": true` AND the platform's `*_ENABLED` flag, else 403/409), `GET /api/integrations/audit` (every test/draft/send attempt, no message bodies by default).
- Mobile: Apps screen is real now — per-platform status cards with can-do / cannot-do / setup guide, Test connection, draft-a-reply box, and the audit log. No send button in the app in this phase.
- Backend tests: **177 passed, 0 failed** (`pytest tests -v`). Live test passed on a fresh server (not-configured answers, draft, both 403 send gates, audit order, unknown platform 404). A real send or live provider test still needs loly's own developer accounts + credentials — easiest first: Telegram via @BotFather, see `docs/PHASE-7.md`.

## Phase 8 — Personal AI responder (done, see `docs/PHASE-8.md`)

- Four modes (Available / Busy / Unavailable / Manual, default Manual), contact categories (family / work / friends / unknown), priority levels, confidence scoring, and an approval queue. Replies are **template text only** — the free-text brain never improvises a reply to someone else.
- Safety first: it NEVER confirms a meeting or invents your schedule, NEVER agrees to money/payments, NEVER discloses private information (a password/address request is `blocked` and cannot even be approved), and NEVER sends a sensitive message without your explicit approval.
- Endpoints: `GET/PUT /api/responder/settings`, `GET/POST /api/responder/inbox`, `POST /api/responder/inbox/{id}/decide` (never sends), `POST /api/responder/inbox/{id}/approve` (the only way a reply is sent — and only when the Phase 7 gates pass: connector configured + `*_ENABLED`), `POST /api/responder/inbox/{id}/reject`, `GET /api/responder/history`. `decide()` on "Are you available for a meeting tomorrow?" returns `needs_approval` with a holding reply that says it can't confirm meetings.
- Mobile: new Responder tab — mode dropdown, allowed-contact checkboxes, test-message box, approval queue (Decide / Approve & send / Reject), history.
- Backend tests: **210 passed, 0 failed** (`pytest tests -v`, Phase 8: 33 new). Live test passed on a fresh server (meeting → needs_approval 0.90, approve → 409 not configured, greeting → send 0.85, reject, history order). A real auto-reply to a real person + the Flutter build still need loly's PC + phone + his own developer accounts — see `docs/PHASE-8.md`.

## Phase 9 — Advanced intelligence (done, see `docs/PHASE-9.md`)

- Multi-step tasks: `POST /api/tasks/run` plans a complex instruction into ordered steps (video search → explain → memory search → draft message), runs them with the Phase 5/6/2 services, and returns one combined answer with per-step status. Follow-ups ("us video ke baare me aur batao") resolve against conversation history; language is detected (English / Roman Urdu) and the answer is written in that language; fuzzy search finds "colour" from "colur".
- Documents: upload a .txt/.md file you own and ask about it (extractive answers; .pdf is refused honestly — no PDF parsing in this phase). Reminders are stored local notes for an ISO time — **no background daemon / push in this phase**, they only show in the ranked notifications list (`GET /api/notifications`) while the backend runs. Chat has a "Multi-step task" switch showing the plan steps; Home has a Notifications card.
- Backend tests: **234 passed, 0 failed** (`pytest tests -v`). Live roadmap example ran end-to-end on a fresh server (4 steps done). No live Ollama answer and no Flutter build on this Linux VM — both need loly's PC + phone. See `docs/PHASE-9.md`.

## Phase 10 — Security & optimisation (done, see `docs/PHASE-10.md`)

- Encryption at rest (Fernet): personality samples are stored encrypted (`enc1:` values, key from `DIGITAL_YOU_KEY` or auto-generated `storage/.digital-you.key`, 0600); tokens live as encrypted files under `storage/tokens/` and only their *names* are ever listed. Memory content is deliberately not encrypted (semantic search needs plaintext) — see `docs/PHASE-10.md` for the trade-off.
- Security headers on every response, 110 MB request-size cap (413), per-IP rate limiting on the sensitive endpoints (300 / 60 s, configurable), TTL caching for `/api/status` + memory search (writes invalidate), and a security audit log (actions only — no values, no bodies).
- Backup export (`POST /api/backup/export`, local JSON download — never tokens/secrets), merge import (`POST /api/backup/import`, needs `confirm: true`), and erase-all-data (`DELETE /api/data/erase`, needs `confirm: true`, reports per-table counts). `GET /api/security/status` shows encryption, backup, rate-limit and counts.
- Mobile: biometric lock on startup (Settings → Security, `local_auth`, graceful when the device has no biometrics), backup export/restore + erase buttons in Settings, and an orange Offline banner on Home when the backend is unreachable. Still no HTTPS — plain HTTP on the LAN only, keep the backend off the internet. No background jobs / Celery yet — video processing stays synchronous-but-bounded.
- Backend tests: **249 passed, 0 failed** (`pytest tests -v`, Phase 10: 15 new). Live test on a fresh server: export → import round-trip restored a deleted memory, erase wiped everything (only the `data_erased` audit row left), key + token files are 0600, headers present. No Flutter build, no biometric test on a real device, no iOS build, no battery test — all need loly's PC + phone. See `docs/PHASE-10.md`.

## Phase 11 — Final deployment (done, see `docs/PHASE-11.md` + `docs/DEPLOYMENT.md` + `docs/FINAL-SYSTEM.md`)

- No new features, no new endpoints. Deployment pack only: `scripts/install-backend.bat` (Python check → `.env` copy only if missing → `.venv` → `pip install -r requirements.txt`), `scripts/start-backend.bat` (refuses before install, serves `0.0.0.0:8000`), `scripts/stop-backend.bat` (kills only the PID listening on port 8000).
- New system healthcheck (`backend/scripts/healthcheck.py`, stdlib only): checks `/health`, `/api/status`, `/api/models`, `/api/voice/status`, `/api/integrations`, `/api/security/status` and prints a PASS / WARN / FAIL table, exit 0 = no FAIL, 1 = a FAIL. WARN is expected on a fresh install (Ollama off, no voice tools, no platforms configured). Prints no secrets.
- Version bump to **v1.1.0 / phase "11"**, updated consistently: `backend/main.py`, `backend/api/routes.py` (status + security/status), `mobile/pubspec.yaml` (`1.1.0+2`), Settings → About, and the 15 status assertions in the tests. Backup *format* version stays `1.0.0` (format unchanged).
- Backend tests: **256 passed, 0 failed** (`pytest tests -q`, Phase 11: 7 new healthcheck tests). Live healthcheck against a fresh uvicorn on a temp DB: core PASS, 3 WARN (Ollama / voice / integrations not set up on this VM), 0 FAIL; server killed afterwards.
- **Live verification (2026-12-10, after v1.1.0 — see `docs/PHASE-11.md`):** Flutter 3.50.2 installed on this VM — `flutter analyze` **No issues found**, `flutter test` **1/1 passed** (Android scaffold regenerated; APK build blocked only by this VM's Java-loopback policy, not by the project). Real Ollama run: `qwen2.5:0.5b` answered live via `/api/chat` with `source: "ollama"`; real Whisper/Piper round-trip: Piper spoke "Hello, this is Digital You.", Whisper transcribed it back as "Hello, this is DigitalU."; `/api/voice/speak` returned real 82 KB WAV audio. 4 real bugs found and fixed in this pass (see CHANGELOG). Still not tested here: APK install on a real phone, iOS build (no macOS/Xcode), real platform sends, biometric/battery on a real device, and the `.bat` scripts were review-verified only (not executed on Windows).

## Project structure

```
digital-you/
├── mobile/        Flutter app (digital_you) — the main product
├── backend/       FastAPI backend (+ scripts/healthcheck.py)
├── scripts/       Windows backend install / start / stop (.bat)
├── ai_models/     Local model notes (models themselves are NOT committed)
├── storage/       Local data (never committed)
├── tests/         Backend pytest suite
├── docs/          Phase notes + DEPLOYMENT.md + FINAL-SYSTEM.md
├── CHANGELOG.md
└── PROJECT-PLAN.md
```

## Rules (whole project)

1. Never move to the next phase before testing the current one.
2. Open-source wherever possible; never make a paid AI API a dependency.
3. All personal memory stays under your control, on your own machine.
4. Never lose previously learned information during updates.
5. Keep every module separate and maintainable.
6. Test on a real phone, not only an emulator.
7. Backups + version control for everything.
