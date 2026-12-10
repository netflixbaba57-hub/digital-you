# Digital You — Phase 4: Personality & Voice Style

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where the user teaches the AI their style and sees the learned profile.
The FastAPI backend only runs on loly's PC / home server so the phone can
reach it over the LAN. There is **no Windows desktop app, no desktop GUI,
no installer, no exe, and no tkinter/console PC app** for Digital You, and
none will be built in any future phase. All user-facing work stays in the
Flutter mobile app.

## What Phase 4 built

- **Backend personality module** — `backend/services/personality.py`:
  - Samples are the user's own messages, stored locally in SQLite
    (`personality_samples` table, created by `database/db.py`). Nothing
    leaves the PC.
  - `analyse_samples()` computes a profile from the samples: sample count,
    total / average words, average sentence length, greeting style
    (Salam / Hello / …), closings, Roman Urdu ratio, preferred language
    (Roman Urdu / English mix, English with some Roman Urdu, or English),
    tone (formal / informal / mixed), reply length (short / medium / long),
    top words. Greeting/closing detection uses word boundaries — "abhi"
    does not count as "Hi" (a real bug caught by the live test, fixed
    with a regression test).
  - The profile is computed from the samples on demand, so it can never
    go stale; there is no separate profile row to drift out of sync.
- **Brain integration** — `services/brain.py`: the system prompt sent to
  Ollama now appends `build_personality_prompt()` — the learned style
  (language, tone, greeting, reply length) plus the safety guard. The
  fallback greeting also uses the learned greeting when one exists
  ("Salam!" instead of the default when loly's samples start with Salam).
- **Safety guard (non-negotiable)** — in every personality prompt, and
  enforced in the fallback replies: Digital You is an AI assistant — it
  is **not literally loly and not literally the user**. It never claims
  to be loly or any real person, never agrees to a meeting / appointment /
  payment / purchase / financial transaction on the user's behalf, never
  confirms a commitment or schedule, and never discloses private
  information. If asked to send money, book, buy, or commit, it refuses
  politely and says the user must approve it first.
- **API** — new personality endpoints in `backend/api/routes.py`:
  - `POST /api/personality/samples` (`{"text": "..."}`) → 201 with the
    stored sample id + updated profile; 422 for empty / under-3-character
    samples.
  - `GET /api/personality/profile` → the learned profile, or
    `learned:false` with zeroed stats when no samples exist.
  - `POST /api/personality/reset` (`{"confirm": true}`) → deletes all
    samples; 400 when `confirm` is not true.
  - `GET /api/personality/style-test?prompt=...` → a reply in the learned
    style via the brain (Ollama when reachable, labelled fallback
    otherwise), with `style_applied` (true only when a profile is
    learned) and `safety_guard_applied`.
  - `GET /api/status` now reports version `0.4.0`, phase `"4"`.
- **Mobile** — Settings screen has a Personality section: profile summary
  (samples • language • tone • greeting • words/message), top words, a
  text field to add a sample message, "Add sample", "Test my style"
  (sends "Salam, kya haal hai?" to style-test and shows the reply) and
  "Reset" (confirm dialog first). `ApiService` gained
  `PersonalityProfile` plus `getPersonalityProfile()`,
  `addPersonalitySample()`, `resetPersonality()`, `styleTest()`.
- **Version** — app `0.4.0`, backend `0.4.0`, phase `"4"`. No new config
  or dependencies: personality needs no env vars and no new packages.

## Voice cloning — research / optional only, NOT built

F5-TTS voice cloning is **not** bundled, not installed, and no voice
model is stored anywhere in this phase. Cloning loly's voice would need:
his own voice recordings, his explicit consent, a GPU-capable PC for
training/fine-tuning, and the resulting voice model kept local only.
That work is deliberately left for a later decision — Phase 4 learns
*writing* style only. The phone already speaks replies with Piper
(Phase 3) in a stock voice; that is not loly's voice and is never
presented as such.

## Teach it on the phone (100-sample style check)

```powershell
cd digital-you\mobile
flutter pub get
flutter run --dart-define BACKEND_URL=http://192.168.1.10:8000   # your PC's LAN IP
```

1. Backend first (on the PC, in `digital-you\backend`, venv active):
   `uvicorn main:app --host 0.0.0.0 --port 8000`
2. Phone → Settings → Personality: the profile starts at "Not learned yet".
3. Add your own messages — paste 100 of your real messages (WhatsApp /
   chat style, Roman Urdu / English mix as you actually write). Each one
   updates the profile immediately; the summary shows samples, language,
   tone, greeting and average words.
4. Tap **Test my style** — the reply should greet the way you do and
   match your usual length. With Ollama running, the model reply follows
   your style; without Ollama, the fallback greeting still uses your
   learned greeting.
5. Chat normally for a day and compare: replies should sound like your
   phrasing, in your language mix, at about your length.
6. If the style drifts wrong, Reset and re-teach with better samples.
   Reset deletes the samples from the backend — nothing is kept.

Backend-only check (PowerShell, backend running):

```powershell
curl http://localhost:8000/api/personality/profile
curl -Method POST http://localhost:8000/api/personality/samples -ContentType "application/json" -Body '{"text":"Salam bhai, aaj ka kaam theek hai? mujhe batao kya karna hai"}'
curl "http://localhost:8000/api/personality/style-test?prompt=hello"
curl -Method POST http://localhost:8000/api/personality/reset -ContentType "application/json" -Body '{"confirm":true}'
```

## What was tested (this VM, 2026-12-10)

- `python3 -m py_compile` all backend + test files: **PASS**
- `pytest tests -v`: **106 passed, 0 failed** (Phase 1+2+3: 88, Phase 4:
  18 new — profile starts empty, greeting + Roman Urdu detection,
  English-only samples, word-boundary regression ("abhi" ≠ "Hi"),
  add-sample 201 + stats update, empty/too-short 422, profile shape,
  safety-guard text (with and without a learned profile), style-test
  fallback with learned greeting, style-test empty-prompt 422,
  style-test with mocked Ollama (system prompt carries guard + style),
  reset requires confirm (400, nothing deleted), reset clears profile,
  chat regression, status phase `"4"` / version `0.4.0`, health).
  - One failure found and fixed during testing: older tests in
    `test_backend.py`, `test_phase2.py`, `test_phase3.py` hardcoded
    phase `"3"` / version `0.3.0`; updated to `"4"` / `0.4.0` and
    re-ran green.
  - One real bug found by the live test and fixed: greeting detection
    used substring matching, so "abhi" counted as "Hi". Fixed with
    word-boundary matching + a regression test; re-ran green.
- Live `uvicorn` + curl (Ollama not installed): `/health` ok,
  `/api/status` phase `"4"` version `0.4.0`; profile empty →
  `learned:false`; two Roman Urdu samples added → profile
  `learned:true`, greeting "Salam", Roman Urdu ratio 0.92, language
  "Roman Urdu / English mix", tone informal; style-test → fallback
  reply starting "Salam!" with `style_applied:true` and
  `safety_guard_applied:true`; chat → same learned greeting; short
  sample → 422; reset without confirm → 400; reset with confirm →
  profile empty again. Server shut down cleanly afterwards; no
  `__pycache__`, `*.db`, `.pytest_cache`, venv, binaries, or leftover
  uploads in the repo.

## What was NOT tested

- **No live Ollama model run.** No Ollama on this VM, so the styled
  reply was verified only through the mocked-Ollama test (the model
  receives the guard + style in its system prompt) and the labelled
  fallback path (which uses the learned greeting). A real styled model
  reply needs loly's PC with Ollama + a pulled model.
- **No Flutter build.** Flutter/Dart are not installed on this VM, so
  `flutter analyze` / `flutter pub get` / `flutter run` and the widget
  test were not run. The Dart changes are small and were reviewed by
  hand (null-safe, same patterns as Phases 1–3), but they need loly's
  PC with the Flutter SDK to confirm.
- **No voice cloning.** F5-TTS was not installed, no recordings were
  used, and no voice model was created — by design (see above).
- **No 100-sample test with loly's real messages.** The style check
  with his actual 100 messages still needs to happen on his phone
  (steps above); the tests here used a handful of representative
  Roman Urdu / English samples.
