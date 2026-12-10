# Phase 0 + Phase 1 — Build & Test Report (2026-12-10)

## What was built
- **Phase 0:** Windows setup documented in `README.md` (Git, Python 3.11+, VS Code,
  Flutter, Android Studio, Ollama).
- **Phase 1:** Flutter app `digital_you` (mic-centred home/dashboard, Conversation,
  Memory, Video placeholder, Integrations placeholder, Settings with editable backend URL,
  bottom navigation) + FastAPI backend (`/health`, `/api/status`, `/api/chat`,
  `/api/memory` list/add/delete, SQLite memory, Ollama client that falls back to a
  labelled echo stub when Ollama is not running).

## What was tested (this Linux VM, 2026-12-10)
- `python3 -m py_compile` on all backend files: **PASS**.
- `pip install -r requirements.txt` in a venv under `/tmp` (not in the repo): **PASS**.
- `python -m pytest tests -v`: **6 passed, 0 failed** (health, status, chat echo stub,
  chat empty-reject, memory add/list/delete, memory empty-reject). One DeprecationWarning
  about `@app.on_event` was fixed by switching to a lifespan handler; re-run stayed
  6 passed with 1 remaining warning (unrelated pytest cache note).
- Live server (`uvicorn main:app`, port 8123) + curl: **all PASS**
  - `GET /health` → `{"status":"ok","app":"digital-you","version":"0.1.0"}`
  - `GET /api/status` → version 0.1.0, phase 1, `ollama_reachable: false` (no Ollama here — expected)
  - `POST /api/chat {"message":"hello digital you"}` → echo stub, `source: "echo-stub"`
  - `POST /api/memory` → created id 1; `GET /api/memory` → returned it.
- Repo cleanliness: no `__pycache__`, no `.pyc`, no `.db`, no venv, no binaries.

## What was NOT tested
- **Flutter build / `flutter analyze` / widget test: NOT run.** `flutter` and `dart`
  are not installed on this Linux VM (confirmed: `which dart flutter` → not found).
  The Dart code was written carefully (null-safe, no paid SDKs) and manually reviewed,
  but it must be verified on loly's Windows PC with the Flutter SDK:
  `flutter pub get`, `flutter analyze`, `flutter test`, `flutter run`.
  I did not download the ~1 GB Flutter SDK here — that is loly's Windows job.
- **Real phone + LAN run:** not tested here (no Android device/emulator on this VM).
- **Ollama integration:** not tested live (no Ollama server here); the client code
  path is only exercised as "unreachable → echo stub". Phase 2 tests it with a real model.
- **Voice, video, integrations:** not built — Phases 3, 6, 7.

## Windows commands for loly (Phase 1 test)
```powershell
git clone <repo-url> digital-you
cd digital-you\backend
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
# new PowerShell window:
cd digital-you\mobile
flutter pub get
flutter analyze
flutter test
flutter run --dart-define BACKEND_URL=http://10.0.2.2:8000   # emulator
# real phone, same Wi-Fi (use YOUR PC's LAN IP from ipconfig):
flutter run --dart-define BACKEND_URL=http://192.168.1.10:8000
```
