# CHANGELOG — Digital You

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
