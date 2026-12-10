# CHANGELOG — Digital You

## v0.6.0 — Phase 6: Video learning system (2026-12-10)
- New video service (`backend/services/video.py`): upload intake (MP4/MOV/MKV/WebM, `VIDEO_MAX_UPLOAD_MB=100`, files under `storage/videos/`, never committed), ffprobe probe, ffmpeg audio extraction, local Whisper transcription via the Phase 3 voice service, summary via Ollama when reachable else honestly-labelled extractive summary (top sentences/key points/topics), indexing into Phase 5 memory (category `educational`, source `video: <title>`). Every failure is a `failed` status with an honest reason, never a crash or fake transcript.
- New API: `POST /api/videos/upload` (201 + record, 400 unsupported/empty/oversize, 422 no file), `GET /api/videos` (list, no full transcript), `GET /api/videos/{id}` (transcript + summary + notes), `DELETE /api/videos/{id}` (file + row + its memory), `POST /api/videos/{id}/ask` (Ollama when reachable, extractive quotes with greedy maximum-coverage sentence selection otherwise; `unavailable` for a not-ready video, 404 unknown). `/api/status` gains `video_count`, `video_ffmpeg_available`, `video_stt_available`. Version 0.6.0, phase "6".
- Brain: `find_video` now searches learned videos instead of the old Phase 2 stub message. Config: `VIDEO_UPLOAD_DIR`, `VIDEO_MAX_UPLOAD_MB` in `backend/.env.example`. No new dependencies.
- Mobile: Videos screen is real now — gallery upload (`image_picker` dependency), title dialog, status chips, duration/size, delete, detail page (summary, key points, topics, transcript, ask box). `ApiService` gained `VideoItem` + video calls. `pubspec.yaml` 0.6.0+1.
- Tests: pytest suite now **151 passed, 0 failed** (Phase 1–5: 127, Phase 6: 24 new). Fixes during testing: (1) extractive ask ranking missed a named topic — replaced with greedy coverage; (2) notes test expected unstemmed "marketing" — stemmed "market" is correct; (3) a Phase 2 test asserted the old video stub text — updated to the new honest reply. Live test: fake upload fails honestly, real ffmpeg-generated MP4 fails honestly on missing faster-whisper, ingest/ask/chat/memory all work, restart persistence proven; servers killed afterwards.
- NOT tested here: real Whisper transcription (no faster-whisper on this VM), live Ollama video summary/answer (no Ollama here), Flutter build (no Flutter here) — all need loly's PC + phone. ffmpeg WAS available here, so ffprobe + audio extraction of a real MP4 were genuinely exercised. Authorised-content only: no online-video download, ever.

## v0.5.0 — Phase 5: Permanent AI memory (2026-12-10)
- New local embeddings (`backend/services/memory_service.py`): hashing TF vectors (synonym normalisation, light stemming, stopword removal, 256 buckets, L2-normalised) stored as JSON in a new `embedding` column; cosine similarity is the semantic search. No external model, no paid API, no new dependencies.
- New API: `GET /api/memory?q=...` (semantic search, ranked, each with a `score`; empty for unrelated queries), `GET /api/memory/categories` (all six categories with counts), `PUT /api/memory/{id}` (update text/category/source, re-embeds on text change; 404 missing, 422 invalid/empty), `POST /api/memory` now merges near-duplicates (200 + `duplicate: true`, same id) instead of storing a second row and returns 201 + `duplicate: false` for new memories; invalid category is now 422 everywhere. `POST /api/chat` now returns `memory_used` + `memory_ids`, and the brain retrieves memories semantically (replacing the Phase 2 keyword search) for ask_memory / general questions.
- Migration in `database/db.py`: `embedding` + `updated_at` columns added by ALTER TABLE, old Phase 1–4 rows kept; pre-embedding rows are backfilled lazily on first search. Config: `MEMORY_DUPLICATE_THRESHOLD=0.85`, `MEMORY_SEARCH_THRESHOLD=0.20`, `MEMORY_EMBEDDING_DIM=256`.
- Mobile: Memory screen with semantic search box, category filter chips with counts, add with category dropdown + source, edit dialog, delete; cards show category • source • match % • date. `ApiService` gained `listMemories(category, query)`, `updateMemory()`, `getMemoryCategories()`; `ChatReply` gained `memoryUsed` / `memoryIds`.
- Tests: pytest suite now **127 passed, 0 failed** (Phase 1–4: 106, Phase 5: 21 new). Two fixes during testing: (1) an edit had merged `SpeakRequest` into `MemoryUpdateRequest` (PUT 422 + voice/speak broken) — classes restored; (2) /tmp filled up from old phase venvs — cleaned, reused the existing venv. Live test: add, duplicate merge (similarity 1.0), paraphrase search (0.707), chat `memory_used: true`, then server stopped + restarted and the memory was still found (restart persistence proven); update re-searchable immediately.
- NOT tested here: Flutter build (no Flutter on this VM), real Postgres/pgvector (SQLite only — documented upgrade path, not built), live Ollama reply using a memory (no Ollama on this VM — mocked + fallback paths only).

## v0.4.0 — Phase 4: Personality & voice style (2026-12-10)
- New personality module (`backend/services/personality.py`): learns loly's writing style from his own messages, stored locally in SQLite (`personality_samples` table). Profile computed on demand — sample count, avg words/sentence, greeting style, closings, Roman Urdu ratio, preferred language, tone, reply length, top words. Word-boundary greeting detection (live-test catch: "abhi" counted as "Hi" — fixed + regression test).
- Brain integration: Ollama system prompt now carries the learned style + a non-negotiable safety guard — the AI is NOT literally loly, never claims to be him, never agrees to meetings/payments/purchases/commitments, never discloses private info. Fallback greeting uses the learned greeting when one exists.
- New API: `POST /api/personality/samples` (201, 422 if <3 chars), `GET /api/personality/profile`, `POST /api/personality/reset` (needs `{"confirm": true}`, else 400), `GET /api/personality/style-test?prompt=...` (brain reply + `style_applied` + `safety_guard_applied`). Version 0.4.0, phase "4".
- Mobile: Settings → Personality section (profile summary, top words, add-sample field, Test my style, Reset with confirm dialog); `ApiService` gained `PersonalityProfile` + personality calls. No new dependencies, no new config.
- Voice cloning NOT built: F5-TTS is research/optional only — no recordings used, no voice model stored (see `docs/PHASE-4.md`). Piper (Phase 3) still speaks replies in a stock voice.
- Tests: pytest suite now **106 passed, 0 failed** (Phase 1–3: 88, Phase 4: 18 new). One fix during testing: older tests hardcoded phase "3"/version "0.3.0" — updated to "4"/"0.4.0".
- NOT tested here: live Ollama styled reply (no Ollama on this VM — mocked-Ollama + fallback paths only), Flutter build (no Flutter on this VM), voice cloning (not built), and the 100-real-message style check (needs loly's own samples on his phone).

## v0.3.0 — Phase 3: Voice control (2026-12-10)
- New voice pipeline (`backend/services/voice.py`): local faster-whisper STT (lazy model load, ffmpeg normalisation for non-WAV uploads) + Piper TTS (WAV synthesis from a voice model in `storage/voices/`). Both optional and detected, never imported at load — the backend runs fine without them.
- New API: `GET /api/voice/status` (honest availability flags), `POST /api/voice/transcribe` (multipart audio → `{text, language, duration_seconds, segments}`; 503 when Whisper missing, 400 empty/unsupported/oversize, 422 no file; uploads deleted after processing), `POST /api/voice/speak` (text → WAV; 503 when Piper/voice model missing). `/api/status` now also reports voice availability; version 0.3.0, phase "3".
- Config: `VOICE_STT_MODEL=tiny`, `VOICE_TTS_MODEL=en_US-lessac-medium.onnx`, `VOICE_UPLOAD_DIR=uploads`, `VOICE_MAX_UPLOAD_MB=25`. New `backend/requirements-voice.txt` (optional; core `requirements.txt` gains `python-multipart` only, so a failed voice install can never break chat/memory).
- Mobile: new `VoiceService` (`record` + `audioplayers` + `permission_handler` + `path_provider`) — tap-to-talk mic on Home and in Chat (transcript auto-sends), speaker button on assistant replies with interrupt, Cancel while recording, voice-status card on Home. No wake word (openWakeWord optional, not bundled).
- Tests: pytest suite now **88 passed, 0 failed** (Phase 1+2: 73, Phase 3: 15 new — status flags, transcribe validation, honest 503s, no uploads left behind, chat/health regression).
- One live-test catch: a leftover Phase 2 server was still bound to port 8123 and answered version 0.2.0; re-ran the live check on a fresh port and verified the real Phase 3 build.
- NOT tested here: real Whisper transcription / Piper speech (neither installed on this VM) and Flutter build (no Flutter on this VM) — both need loly's PC + phone.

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
