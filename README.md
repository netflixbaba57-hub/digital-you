# Digital You — Phase 0 + Phase 1

Standalone, self-hosted personal AI. Free / open-source only.
No paid AI APIs, no external API keys, no subscriptions for the core system.

- **Mobile app:** Flutter (`mobile/`) — voice-first UI, dashboard, conversation, memory, integrations, settings.
- **Local backend:** Python + FastAPI (`backend/`) — runs on your own Windows PC / home server.
- **Local AI brain:** Ollama (pluggable in Phase 1 — the backend talks to Ollama when it is
  running, and falls back to a clearly-labelled echo stub when it is not; no model is
  required to run Phase 1).
- **Memory:** SQLite in Phase 1 (PostgreSQL + pgvector later, Phase 5).

> Honest limits (Phase 1): the AI brain, voice, video learning, personality learning and
> messaging integrations are **not built yet** — they are Phases 2–8. WhatsApp / Gmail /
> Instagram / Facebook can only ever work through their official account permissions and
> supported integrations; no architecture can guarantee unrestricted access to them.

## Phase 0 — Windows setup

Install, in this order:

1. **Git** — https://git-scm.com/download/win
2. **Python 3.11+** — https://www.python.org/downloads/windows/ — tick **"Add python.exe to PATH"**
3. **Visual Studio Code** — https://code.visualstudio.com/
4. **Flutter SDK** — https://docs.flutter.dev/get-started/install/windows
   (also installs Dart; run `flutter doctor`)
5. **Android Studio** — https://developer.android.com/studio (for Android SDK + emulator / device testing)
6. **Ollama** — https://ollama.com/download (optional in Phase 1, required from Phase 2)
   - After installing, pull a small model when you are ready, e.g. `ollama pull qwen2.5:3b`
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
- [ ] Type a message in Conversation → backend replies (echo / Ollama if running).
- [ ] Add a memory in Memory screen → it persists after app restart (SQLite on backend).
- [ ] Works with the phone on the same LAN; no internet needed for core chat/memory.

## Project structure

```
digital-you/
├── mobile/        Flutter app (digital_you)
├── backend/       FastAPI backend
├── ai_models/     Local model notes (models themselves are NOT committed)
├── storage/       Local data (never committed)
├── tests/         Backend pytest suite
├── docs/          Phase notes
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
