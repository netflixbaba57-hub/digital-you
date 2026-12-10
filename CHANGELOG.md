# CHANGELOG — Digital You

## v0.2.0 — Phase 2: Local AI brain (2026-12-10)
- Real Ollama integration: `OllamaClient` (`/api/tags`, `/api/chat`, `/api/generate`), graceful fallback when Ollama is down.
- New brain (`services/brain.py`): system prompt, last-10-turn history, memory keyword context, honest fallback replies per intent.
- New local rule-based intent classifier (`services/intent.py`): greeting / ask_time / ask_memory / find_video / set_reminder / ask_status / general_chat / unknown; tool selection (memory_search / video_search / reminder).
- API: `POST /api/chat` now returns `{reply, source, model, intent, tool, confidence}`; new `GET /api/models`. Old `/api/chat` echo-stub contract replaced by the labelled fallback.
- Mobile (small): Conversation screen shows source • model • intent under each assistant reply; chat history is sent to the backend.
- Config: `OLLAMA_MODEL` default is now `llama3.1:8b`; new `BRAIN_MAX_HISTORY`, `CHAT_TIMEOUT_SECONDS`.
- Tests: pytest suite now **73 passed, 0 failed** (56 intent phrasings + mocked-Ollama chat + fallback + models/status).
- Correction applied (loly, 2026-12-10): Digital You is a **mobile** application, not a PC application — Flutter mobile app is the main product, backend only serves the phone over LAN. No desktop app / exe / installer will be built. README and `docs/PHASE-2.md` state this clearly.
- NOT tested here: live Ollama model run (no Ollama on this VM) and Flutter build (no Flutter on this VM) — both need loly's PC.

## v0.1.0 — Phase 0 + Phase 1 (2026-12-10)
- Phase 0: Windows setup documented (Git, Python 3.11+, VS Code, Flutter, Android Studio, Ollama).
- Phase 1: Flutter app skeleton `digital_you` — mic-centred home/dashboard, Conversation,
  Memory, Video (placeholder for Phase 6), Integrations (placeholder for Phase 7),
  Settings screens; bottom navigation; configurable backend URL.
- Phase 1: FastAPI backend — `/health`, `/api/status`, `/api/chat` (Ollama when available,
  labelled echo stub otherwise), `/api/memory` list/add (SQLite), `/api/memory/{id}` delete.
- Backend tests: pytest suite in `tests/` — see `docs/PHASE-0-1.md` for exact results.
- NOT in this release: Phases 2–11 (real local LLM brain, voice, personality, pgvector
  memory, video learning, messaging integrations, responder, advanced intelligence,
  security hardening, deployment).
