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

## NOT tested here

- Flutter build / APK (no Flutter or Android SDK on this VM) — no
  APK was built and none is claimed; the build needs loly's PC.
- iOS build (no macOS / Xcode).
- Live Ollama / Whisper / Piper run (none installed on this VM) —
  the healthcheck WARN rows above are the honest result on this
  machine, not a failure.
- Real platform sends, biometric auth on a real device, battery /
  network-interruption behaviour on a real phone.
- The `.bat` scripts were written for Windows and were **not
  executed** here (this is a Linux VM) — they are plain, short batch
  files; loly runs `scripts\install-backend.bat` first on his PC.
