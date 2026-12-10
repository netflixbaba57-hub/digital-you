# Digital You — Phase 2: Local AI Brain

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where the user chats, talks, and sees everything. The FastAPI backend is
only the local server running on loly's PC / home server so the phone can
reach the local AI brain over the LAN. There is **no Windows desktop app,
no desktop GUI, no installer, no exe, and no tkinter/console PC app** for
Digital You, and none will be built in any future phase. All user-facing
work stays in the Flutter mobile app (screens, voice, chat).

## What Phase 2 built

- **Real Ollama integration** — `backend/services/ollama_client.py`:
  `GET /api/tags` (model list + reachability), `POST /api/chat`
  (messages, stream off), `POST /api/generate` (plain completion).
  Every call fails soft (None / [] / False) when Ollama is down.
- **Brain** — `backend/services/brain.py`: system prompt (helpful local
  assistant, Roman Urdu/English mix ok, never claims to be human, never
  invents a schedule or commitment), conversation history (last
  `BRAIN_MAX_HISTORY` turns, default 10), tool context from memory search.
- **Intent classification** — `backend/services/intent.py`: local
  rule-based classifier, no external API. Intents: `greeting`, `ask_time`,
  `ask_memory`, `find_video`, `set_reminder`, `ask_status`, `general_chat`,
  `unknown`. Tools: `memory_search` (ask_memory), `video_search`
  (find_video — Phase 6 stub, says so honestly), `reminder`
  (set_reminder — Phase 9, not stored yet, says so honestly).
- **API** — `POST /api/chat` now returns
  `{reply, source, model, intent, tool, confidence}` where `source` is
  `"ollama"` (local model answered) or `"fallback"` (Ollama down — a
  clearly-labelled local reply, never a fake model answer). New
  `GET /api/models` returns `{reachable, models, model}`.
  `/api/memory` and `/health` are unchanged.
- **Config** — `OLLAMA_URL` (default `http://localhost:11434`),
  `OLLAMA_MODEL` (default `llama3.1:8b`), `BRAIN_MAX_HISTORY=10`,
  `CHAT_TIMEOUT_SECONDS=60` (see `backend/.env.example`).
- **Mobile (small change only)** — `ApiService.sendChat` now returns a
  `ChatReply` with source/model/intent/tool, and the Conversation screen
  shows it as a small label under each assistant message
  (e.g. "Ollama • llama3.1:8b • greeting"). No screen was rebuilt.

## Model choice (RAM guidance)

| Model | Approx. RAM | Notes |
| --- | --- | --- |
| `llama3.1:8b` (default) | ~16 GB | Good balance; default in `.env.example` |
| `qwen2.5:7b` | ~16 GB | Strong alternative, good multilingual |
| `gemma2:9b` | ~16 GB | Google Gemma, check its licence before sharing |
| `qwen2.5:3b` | ~8 GB | Lighter — use this on an 8 GB machine |
| `llama3.1:70b` | 64 GB+ | Do NOT use on a 16 GB machine |

Check each model's licence before distributing it. Models themselves are
never committed to the repo — they live in Ollama on loly's PC only.

## Test on Windows (real Ollama model)

```powershell
# 1. Install Ollama: https://ollama.com/download — then pull a model:
ollama pull llama3.1:8b
ollama list            # should show llama3.1:8b
# 2. Backend (new PowerShell window):
cd digital-you\backend
copy .env.example .env   # OLLAMA_MODEL=llama3.1:8b is already the default
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
# 3. Check the model is seen:
curl http://localhost:8000/api/models
#    -> {"reachable":true,"models":["llama3.1:8b"],"model":"llama3.1:8b"}
# 4. Chat from the phone app (same LAN, backend URL in Settings):
#    "salam" -> reply from Ollama, label under it says "Ollama • llama3.1:8b • greeting"
#    "find the video I taught you about business" -> intent find_video, tool video_search
#    Stop Ollama, ask again -> labelled "[fallback — Ollama not reachable...]" reply, app does not crash
```

## What was tested (this VM, 2026-12-10)

- `python3 -m py_compile` all backend + test files: **PASS**
- `pytest tests -v`: **73 passed, 0 failed** (Phase 1: 6 tests incl. updated
  chat/status contract; Phase 2: 67 tests — 56 intent phrasings, intent
  tools/empty, mocked-Ollama chat, history truncation to 2 turns, fallback
  for greeting/time/memory/video/reminder, empty-message 422, models
  endpoint unreachable, status Phase 2). Two failures appeared on the
  first run (a Roman Urdu pattern missed "kya" mid-sentence; memory search
  did not strip punctuation) — both were fixed in the code and the suite
  re-run green.
- Live `uvicorn` + curl (Ollama down): `/health` ok, `/api/status`
  `ollama_reachable:false`, `/api/models` `reachable:false, models:[]`,
  `/api/chat` greeting + time returned labelled fallback replies with
  correct intent/confidence, empty message → 422, `/api/memory` add/list
  still works. No crash anywhere.

## What was NOT tested

- **No live Ollama model run.** Ollama is not installed on this Linux VM,
  so no real `llama3.1:8b` reply was ever produced here. The Ollama path
  was exercised only with a mocked client in tests. A live-model test
  needs loly's PC with Ollama installed and a model pulled (commands above).
- **No Flutter build.** Flutter/Dart are not installed on this VM, so
  `flutter analyze` / `flutter run` / widget test were not run. The Dart
  changes are small and were reviewed by hand, but they need loly's PC
  with the Flutter SDK to confirm.
- Voice, video learning, personality, pgvector memory, integrations and
  the responder are Phases 3–8 — not built yet.
