# PROJECT-PLAN — Digital You (Phases 0–11)

Standalone, self-hosted, free/open-source only. No paid AI APIs, no external API keys
for the core system. Sequential: test each phase before starting the next.

- [x] **Phase 0 — Prepare environment** (Windows: VS Code, Flutter, Python, Ollama, Git, Android Studio)
- [x] **Phase 1 — Application foundation** (Flutter app + FastAPI backend + SQLite memory stub; see `docs/PHASE-0-1.md` for test evidence and the one honest gap: Flutter build not run on this Linux VM)
- [x] **Phase 2 — Local AI brain** (Ollama / llama.cpp: Llama / Qwen / Gemma, intent, context, tools) — done 2026-12-10; see `docs/PHASE-2.md`. Tests 73 PASS, 0 FAIL. Honest gap: no live Ollama model run and no Flutter build on this Linux VM — both need loly's PC.
- [x] **Phase 3 — Voice control** (Whisper / whisper.cpp, Piper, openWakeWord, Silero VAD, FFmpeg) — done 2026-12-10; see `docs/PHASE-3.md`. Tests 88 PASS, 0 FAIL. Honest gap: no real Whisper/Piper run and no Flutter build on this Linux VM — both need loly's PC + phone. Wake word (openWakeWord) is optional and NOT bundled.
- [x] **Phase 4 — Personality & voice** (style learning from your own samples; F5-TTS voice cloning is research/optional only — NOT bundled, no voice model stored; never pretends to be literally you, no commitments/transactions without authorisation) — done 2026-12-10; see `docs/PHASE-4.md`. Tests 106 PASS, 0 FAIL. Honest gap: no live Ollama styled reply and no Flutter build on this Linux VM — both need loly's PC + phone. The 100-real-message style check still needs loly's own samples.
- [x] **Phase 5 — Permanent memory** (SQLite + local hashing embeddings, semantic search, categories, duplicate merge, source references, chat memory_used) — done 2026-12-10; see `docs/PHASE-5.md`. Tests 127 PASS, 0 FAIL. Honest gap: hashing embeddings are not a real embedding model, no Postgres/pgvector yet, no live Ollama reply using a memory and no Flutter build on this Linux VM — all need loly's PC + phone.
- [x] **Phase 6 — Video learning** (FFmpeg + Whisper + vision-language model, transcript/summary indexed in memory) — done 2026-12-10; see `docs/PHASE-6.md`. Tests 151 PASS, 0 FAIL. Honest gap: no real Whisper transcription / live Ollama summary and no Flutter build on this Linux VM — both need loly's PC + phone. No vision model yet (transcript-only summaries); processing is synchronous-but-bounded (no Celery yet).
- [ ] **Phase 7 — Communication integrations** (official APIs only: WhatsApp Business Cloud, Messenger, Instagram Messaging, Telegram Bot, Gmail OAuth; Snapchat only via approved developer integrations — personal-account automation is restricted)
- [ ] **Phase 8 — Personal AI responder** (Available / Busy / Unavailable / Manual modes, approval for sensitive messages, never invents your schedule)
- [ ] **Phase 9 — Advanced intelligence** (multi-step tasks, follow-ups, multilingual, documents, scheduling)
- [ ] **Phase 10 — Security & optimisation** (encryption, biometrics, token storage, backup/restore, offline operation, battery/network tests)
- [ ] **Phase 11 — Final deployment** (Android + iOS, self-hosted backend, local models/voice/memory, connectors, backup)
