# Digital You — Deployment guide (Phase 11, final)

**Mobile application — not a PC application.** The Flutter mobile app is
the main product. The FastAPI backend only runs on your own PC / home
server so the phone can reach the local AI brain over the LAN. There is
**no Windows desktop app, no desktop GUI, no installer, no exe, and no
tkinter/console PC app** for Digital You — the `.bat` files in `scripts/`
only install and start the *backend server*; the app itself is the
Flutter app on your phone.

Everything here is free / open-source. No paid AI APIs, no external
API keys, no subscriptions for the core system. Platform integrations
(Phase 7) still need their own official developer accounts.

## What you need

| Thing | Why | Minimum |
|---|---|---|
| Windows PC (your own) | Runs the backend + Ollama | Python 3.11+, 16 GB RAM (32 GB better for bigger models) |
| Android phone | The app itself | Android 8+, same Wi-Fi / LAN as the PC |
| Internet, once | Downloads, model pulls, Flutter packages | Afterwards the core works offline on the LAN |
| Git, Flutter SDK, Android Studio | Build + install the phone app | See Phase 0 |
| Ollama | Real AI replies | Optional to start; required for real (non-fallback) chat |
| ffmpeg | Video learning (Phase 6) | Optional; backend says so honestly without it |
| faster-whisper + Piper voice | Voice (Phase 3) | Optional; backend says so honestly without them |

iOS: the Flutter code is written to build for iOS too, but **no iOS
build was tested here** (no macOS / Xcode on this VM). Building for
iOS needs a Mac with Xcode — see "Phone app — iOS" below.

## Step 1 — Get the code

```powershell
git clone https://github.com/netflixbaba57-hub/digital-you.git
cd digital-you
```

Or download the ZIP from that page and extract it.

## Step 2 — Install + start the backend (PC)

Double-click **`scripts\install-backend.bat`**, or in PowerShell:

```powershell
.\scripts\install-backend.bat
```

It does: check Python → copy `.env.example` to `.env` (only if `.env`
does not exist yet — your settings are never overwritten) → create
`.venv` → `pip install -r requirements.txt`.

Then start it:

```powershell
.\scripts\start-backend.bat
```

Keep that window open while you use the app. Stop it with Ctrl+C in
that window, or run `scripts\stop-backend.bat` (it stops only the
process listening on port 8000).

Check in a browser: http://localhost:8000/health →
`{"status":"ok","app":"digital-you","version":"1.1.0"}`

> Note (2026-12-10): the three `.bat` scripts were review-verified
> against the real repo layout on a Linux VM — paths
> (`..\backend`, `.env.example`, `.venv\Scripts\activate.bat`,
> `requirements.txt`, `main:app`, port 8000), commands and env vars
> all check out — but they were **not executed on Windows** here, so
> run them once on your PC and report any error back; the fix will be
> made there. `stop-backend.bat` stops only the process listening on
> port 8000, never every Python process.

Find your PC's LAN IP — PowerShell: `ipconfig`, look for the IPv4
address, e.g. `192.168.1.10`. Your phone must be on the **same Wi-Fi**.

> Security: the backend is plain HTTP on your LAN only (`0.0.0.0:8000`).
> Do **not** expose port 8000 to the internet. No HTTPS in this release.

## Step 3 — Ollama (real AI brain)

```powershell
ollama pull llama3.1:8b
ollama serve
```

Lighter model on 8 GB RAM: `ollama pull qwen2.5:3b`.
Alternatives: `qwen2.5:7b`, `gemma2:9b` (both ~16 GB).
Change the model in `backend\.env`: `OLLAMA_MODEL=qwen2.5:7b`,
then restart the backend.

Without Ollama the app still works — chat answers with a clearly
labelled fallback reply and never pretends a model answered.

## Step 4 — Voice + video tools (optional)

Voice (Whisper STT + Piper TTS):

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-voice.txt
```

Then download a Piper voice (`.onnx`, e.g. `en_US-lessac-medium`)
from https://huggingface.co/rhasspy/piper-voices into
`backend\storage\voices\` and set `VOICE_TTS_MODEL` in `.env` if the
filename differs. The first Whisper run downloads its model from
Hugging Face — that one download needs internet.

Video learning: install ffmpeg and make sure `ffmpeg` is on PATH:
https://ffmpeg.org/download.html (Windows builds at
https://www.gyan.dev/ffmpeg/builds/). The app tells you honestly if
ffmpeg / Whisper is missing — it never fakes a transcript.

## Step 5 — Phone app

### Android — quick run (development install)

```powershell
cd mobile
flutter pub get
flutter doctor
# Real phone on the same LAN (replace with YOUR PC's LAN IP):
flutter run --dart-define BACKEND_URL=http://192.168.1.10:8000
# Android emulator on the same PC:
flutter run --dart-define BACKEND_URL=http://10.0.2.2:8000
```

Without `--dart-define` the app defaults to `http://10.0.2.2:8000`
(emulator). The Settings screen also lets you type the backend URL
in the app. Enable USB debugging / "Install via USB" on the phone
when prompted.

### Android — release APK (install without a cable, keep the file)

```powershell
cd mobile
flutter build apk --release --dart-define BACKEND_URL=http://192.168.1.10:8000
```

The APK is at `mobile\build\app\outputs\flutter-apk\app-release.apk`.
Copy it to the phone and tap it to install (allow "Install unknown
apps" for the file manager / browser once). The backend URL is baked
in at build time — **rebuild the APK if your PC's LAN IP changes**,
or change the URL afterwards in the app's Settings screen.

> The APK is **not** built here and is **not** committed to the repo
> (`.gitignore` excludes `*.apk`). Building it needs Flutter + the
> Android SDK on your PC — it was not possible on the Linux VM used
> to write this code, and no APK build is claimed.

For a Play-Store style bundle instead: `flutter build appbundle --release`
with the same `--dart-define`.

### iOS (not tested)

Needs a Mac with Xcode + a signed Apple developer account for a real
device. From macOS:

```bash
cd mobile
flutter pub get
flutter build ios --release --dart-define BACKEND_URL=http://192.168.1.10:8000
```

Then open `ios/Runner.xcworkspace` in Xcode to sign and install.
No iOS build, biometric test, or App Store submission was done here.

## Step 6 — First-run checklist

- [ ] Backend starts: http://localhost:8000/health returns `status: ok`, version `1.1.0`
- [ ] Healthcheck passes (see below) — no FAIL rows
- [ ] Phone on the same Wi-Fi; app opens, dashboard shows, status card says backend reachable
- [ ] Chat: type "salam" → a reply (Ollama model name shown under it, or the labelled fallback if Ollama is off)
- [ ] Memory: add one memory → it is still there after restarting the backend
- [ ] Voice (if installed): tap mic → speak → transcribed reply; speaker button plays the answer
- [ ] Settings → Security: turn on biometric lock (needs one unlock first)
- [ ] Settings → Backup: export a backup and keep the file somewhere safe
- [ ] Integrations (optional): set up **one** platform first — easiest is Telegram via @BotFather (see `docs/PHASE-7.md`); leave the rest disabled until you need them

## System healthcheck

Any time, with the backend running:

```powershell
cd backend
python scripts\healthcheck.py
python scripts\healthcheck.py --base-url http://192.168.1.10:8000
```

It prints a PASS / WARN / FAIL table for `/health`, `/api/status`,
`/api/models`, `/api/voice/status`, `/api/integrations` and
`/api/security/status`. **WARN is not a failure** — it means an
optional part is not set up yet (Ollama off, no voice tools, no
platform configured). A fresh install is expected to show WARNs; it
must show **no FAILs**. Exit code 0 = no FAIL, 1 = something failed.
It prints no secrets — only booleans, counts and version strings.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| App says backend unreachable / orange Offline banner | Phone and PC on different Wi-Fi, or backend not running, or wrong IP | Same Wi-Fi; backend window open; `ipconfig` for the real LAN IP; check Settings → backend URL in the app |
| `http://localhost:8000/health` fails on the PC | Backend not started, or port 8000 in use | Run `scripts\start-backend.bat`; if the port is busy, `scripts\stop-backend.bat` then start again |
| Chat always shows the fallback label | Ollama not running / no model pulled | `ollama serve`, then `ollama pull llama3.1:8b`; restart backend; check `/api/models` |
| `pip install` fails | No internet, or Python not on PATH | Check connection; reinstall Python with "Add python.exe to PATH" ticked |
| `flutter run` — no devices found | USB debugging off / phone not authorised | Enable Developer options → USB debugging; accept the PC fingerprint prompt on the phone |
| `flutter build apk` fails on Gradle | Android SDK / licences missing | Run `flutter doctor`, accept licences: `flutter doctor --android-licenses` |
| Voice transcribe returns 503 | faster-whisper / Piper not installed | `pip install -r backend\requirements-voice.txt`; Piper `.onnx` in `storage\voices\` |
| Video upload fails | ffmpeg missing, or file > 100 MB | Install ffmpeg on PATH; or lower `VIDEO_MAX_UPLOAD_MB` in `.env` |
| Integration test says `not_configured` | Token / IDs missing in `.env` | Fill that platform's fields in `backend\.env` (see `docs/PHASE-7.md`); keep `*_ENABLED=false` until tested |
| Send returns 403 | Double gate: approval and/or `*_ENABLED` | Approve in the app's Responder queue AND set the platform `*_ENABLED=true` in `.env`, then restart |
| Forgot the encryption key | Key lost = encrypted fields unrecoverable | That is by design. Restore from a backup export (samples are exported as plaintext) and set a new `DIGITAL_YOU_KEY` |
| Backup import says format error | Wrong file / old backup | Use a file exported by this app (`digital-you-backup` format); re-export from the old install first |

## Updating later

```powershell
git pull
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\..\scripts\start-backend.bat
```

Your data lives in `backend\storage\` (SQLite + uploads) and is
**never** touched by `git pull`. Back up first anyway:
Settings → Backup → Export, or `POST /api/backup/export`. Never
commit `.env`, `storage/`, or the encryption key file — all are
git-ignored.

## What is NOT in this release

- No iOS build tested, no APK built here, no Play Store / App Store listing.
- No HTTPS — LAN-only HTTP. Do not expose port 8000 to the internet.
- No background jobs / Celery — video processing is synchronous-but-bounded; reminders show in the notifications list while the backend runs, nothing is pushed.
- No Postgres/pgvector yet — SQLite + local hashing embeddings (documented upgrade path, same API).
- No wake word bundled (openWakeWord is optional), no voice cloning (F5-TTS research only).
- Platform sends need your own developer accounts; WhatsApp personal accounts and Snapchat personal chat have no approved automation API.
