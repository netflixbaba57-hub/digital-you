# Digital You — Phase 5: Permanent AI Memory

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where loly teaches the AI things and searches what it remembers. The
FastAPI backend only runs on loly's PC / home server so the phone can
reach it over the LAN. There is **no Windows desktop app, no desktop GUI,
no installer, no exe, and no tkinter/console PC app** for Digital You, and
none will be built in any future phase. All user-facing work stays in the
Flutter mobile app.

## What Phase 5 built

- **Local embeddings — no external model, no paid API.** `backend/services/memory_service.py`
  now computes a *hashing TF embedding* for every memory: text is
  lowercased, synonym-normalised (`favourite colour` → `favorite color`,
  `automobile` → `car`, …), lightly stemmed (`apples` → `apple`), stopwords
  are dropped, and each remaining token is hashed into one of 256 buckets
  (configurable via `MEMORY_EMBEDDING_DIM`). The vector is L2-normalised
  and stored as JSON in a new `embedding` column in SQLite. Cosine
  similarity over those vectors is the semantic search.
- **Semantic search** — `GET /api/memory?q=...`: a paraphrase that shares
  content words scores high even when the wording differs ("what is my
  favorite color" finds "My favourite colour is ultramarine blue",
  score 0.707 in the live test). Results are ranked, each with a `score`,
  and only rows at or above `MEMORY_SEARCH_THRESHOLD` (default 0.20) are
  returned. Unrelated queries return an empty list — the AI says it found
  nothing instead of inventing an answer.
- **Categories** — six, fixed: `personal`, `conversational`, `preferences`,
  `educational`, `instructions`, `decisions`. `GET /api/memory/categories`
  returns all six with their counts (zero included). An invalid category
  is now a 422 (it used to be silently coerced to `personal`).
- **Duplicate detection** — adding a memory whose embedding is at least
  `MEMORY_DUPLICATE_THRESHOLD` (default 0.85) similar to an existing one
  **merges** into that row instead of storing a second copy: the source is
  updated, `updated_at` is bumped, and the API returns `200` +
  `duplicate: true` with the existing id. A genuinely new memory is `201`
  + `duplicate: false`. Similar-but-different facts (mango vs pineapple)
  are *not* merged (cosine 0.667 < 0.85).
- **Update + delete** — `PUT /api/memory/{id}` changes text / category /
  source and re-computes the embedding when the text changes, so search
  stays correct after an edit (404 for a missing id, 422 for an invalid
  category or an empty update). `DELETE /api/memory/{id}` is unchanged
  (200, then 404 on a second delete).
- **Source references** — every memory carries a `source` (e.g. "you told
  me", "video: marketing 101"), shown on the mobile card and quoted by
  the brain when it answers from a memory.
- **Brain wiring** — `services/brain.py` now retrieves memories
  *semantically* (replacing the Phase 2 keyword search) for `ask_memory`
  and `general_chat` questions. `POST /api/chat` returns `memory_used`
  (bool) and `memory_ids` (the stored memories the reply was based on).
  With Ollama down, the labelled fallback quotes the memory it found
  ("Aapki memory mein ye mila: …"); with Ollama up, the memories are
  passed to the model as context.
- **Migration, no data loss** — `database/db.py` adds the `embedding` and
  `updated_at` columns with `ALTER TABLE` when they are missing, so a
  Phase 1–4 database keeps every row. Old rows with a NULL embedding are
  backfilled lazily the first time they are searched (verified by test).
- **Mobile** — Memory screen now has: a semantic search box ("try a
  paraphrase, not just exact words"), category filter chips with counts,
  add with a category dropdown + optional source field, edit (dialog with
  text + category), delete. Each card shows category • source • match %
  (on search results) • date. `ApiService` gained `listMemories(category,
  query)`, `updateMemory()`, `getMemoryCategories()`; `ChatReply` gained
  `memoryUsed` / `memoryIds` (shown in the reply label as "• memory").
- **Config** — `MEMORY_DUPLICATE_THRESHOLD=0.85`,
  `MEMORY_SEARCH_THRESHOLD=0.20`, `MEMORY_EMBEDDING_DIM=256` in
  `backend/.env.example`. No new dependencies.
- **Version** — app `0.5.0`, phase `"5"`. Older tests that hardcoded phase
  `"4"` / version `0.4.0` were updated to `"5"` / `0.5.0`.

## What the embeddings are — and are not

Hashing TF embeddings are a *local stand-in*, not a real embedding model:
they match on shared content words (after synonym/stemming normalisation),
so they handle paraphrases well, but they do **not** understand true
meaning — "my dog is happy" and "my dog is sad" share most tokens and
would score similarly, and a fact phrased with completely different words
("my go-to drink" vs "chai") will not match. That is an honest limit of
this phase, documented here rather than hidden. The upgrade path is
PostgreSQL + pgvector with a real local embedding model (e.g. a
sentence-transformers model run on loly's PC, or Ollama's `/api/embeddings`
with `nomic-embed-text`): the API contract (`q`, `score`, categories,
duplicate flag) stays the same, so the mobile app does not change — only
`memory_service.py`'s `embed()` swaps its implementation and the storage
moves from SQLite to Postgres. That upgrade is **not** built in this phase.

## Teach it on the phone (Phase 5 test)

```powershell
cd digital-you\mobile
flutter pub get
flutter run --dart-define BACKEND_URL=http://192.168.1.10:8000   # your PC's LAN IP
```

1. Backend first (on the PC, in `digital-you\backend`, venv active):
   `uvicorn main:app --host 0.0.0.0 --port 8000`
2. Phone → Memory: add "My favourite colour is blue" (category
   Preferences, source "you told me").
3. Search "what is my favorite color" — it should find the memory even
   though the spelling/wording differs, with a match %.
4. Add the same fact again in different words — it should merge, not
   create a second card (the count stays the same).
5. Chat: "what is my favourite colour?" — the reply should quote the
   memory (label shows "• memory").
6. **Restart test (the point of this phase):** stop the backend, start it
   again, then ask the same question — the answer must still come from
   memory. Teach something today, ask about it days later: it must still
   be there. If it is ever lost, that is a Phase 5 bug — report it.

Backend-only check (PowerShell, backend running):

```powershell
curl -Method POST http://localhost:8000/api/memory -ContentType "application/json" -Body '{"category":"preferences","content":"My favourite colour is blue","source":"you told me"}'
curl "http://localhost:8000/api/memory?q=what%20is%20my%20favorite%20color"
curl http://localhost:8000/api/memory/categories
curl -Method POST http://localhost:8000/api/chat -ContentType "application/json" -Body '{"message":"what is my favourite colour?"}'
```

## What was tested (this VM, 2026-12-10)

- `python3 -m py_compile` all backend + test files: **PASS**
- `pytest tests -v`: **127 passed, 0 failed** (Phase 1–4: 106, Phase 5:
  21 new — embedding identity/paraphrase/synonym, add in all six
  categories, categories endpoint, paraphrase search ranked first,
  category-filtered search, unrelated search empty, backfill of a
  pre-embedding row, duplicate merge (no second row, source updated),
  similar-but-different not merged, update text + re-search, update
  category/source, update missing id 404, empty update 422, delete +
  re-delete 404, invalid category 422 (POST / PUT / GET), chat uses a
  stored memory (`memory_used: true`, reply quotes it), chat with no
  matching memory (`memory_used: false`), restart persistence via a
  direct DB read, status phase `"5"` / version `0.5.0`).
  - Failures found and fixed during testing: (1) my first edit
    accidentally merged the `SpeakRequest` class into
    `MemoryUpdateRequest`, so PUT returned 422 and voice/speak broke —
    classes restored, all tests green. (2) `/tmp` filled up (512 MB
    tmpfs, old phase venvs) and broke the venv install — old venvs
    removed, reused the existing venv with the same requirements.
- Live `uvicorn` + curl (port 8125, fresh DB): **all PASS** — add (201,
  `duplicate: false`), duplicate add (200, `duplicate: true`,
  `similarity: 1.0`, same id), paraphrase search (score 0.707),
  categories (personal 1, rest 0), chat about the memory
  (`memory_used: true`, reply quotes it) — then the server was **stopped
  and restarted**, and the search + chat still found the same memory
  (restart persistence proven). Update changed the text to "emerald
  green" and the new wording was searchable immediately. Server killed
  afterwards; port 8125 confirmed down.
- NOT tested here: Flutter build (no Flutter on this VM), real
  Postgres/pgvector (SQLite only in this phase — the upgrade path above
  is documented, not built), and a live Ollama reply using a memory
  (no Ollama on this VM — mocked-Ollama + fallback paths only).
