# Backend performance — timing report

Profile script: `scripts/profile_backend.py` (throwaway DB, mocked
research network, synthetic corpus). Re-run any time:

```bash
python scripts/profile_backend.py --corpus 2000
python scripts/profile_backend.py --corpus 20000
```

Measured 2026-12-16 on the shared dev VM (1.5 CPU — numbers move
run to run; treat as order-of-magnitude, median of the runs shown).
The synthetic corpus rows all share the same words, so memory search
candidates are worst-case; a real mixed corpus scores fewer rows.

## Median ms per action

| Action | 2,000 corpus rows | 20,000 corpus rows |
|---|---:|---:|
| Startup import (`main`, incl. FastAPI) | ~970–1,650 ms | ~910–2,000 ms |
| Memory index warm (background thread) | ~27–66 ms | ~320–720 ms |
| Chat corpus answer (varied question) | ~16–23 ms | ~45–105 ms |
| Dictionary curated/cached | ~0.5 ms | ~0.5 ms |
| Dictionary seed Urdu | ~0.4–0.6 ms | ~0.4–0.8 ms |
| Research cache hit | ~0.00 ms | ~0.00 ms |
| Integrations list | ~4–6 ms | ~3.5–4.7 ms |
| Memory search | ~3.3–4.9 ms | ~23–33 ms |
| Health | ~1.1–1.4 ms | ~1.1–2.0 ms |

Before the inverted-index fix, memory search at 20,000 rows was
~90 ms median and chat corpus ~193 ms; after: ~23–33 ms / ~45–105 ms
(same synthetic worst case).

## Slow spots found and fixed

- **`init_db()` ran on almost every action** (~30 CREATE/PRAGMA
  statements per call). Now once per process per DB file
  (`database/db.py`), with hot-path indexes added there:
  memories(user_id, id), memories(user_id, category, id),
  sessions(user_id), documents/videos/expenses(user_id, id),
  reminders(user_id, status, remind_at), integration_audit(id).
  Research papers got `research_papers(user_id, id)`; dictionary
  cache and user integrations already had primary keys.
- **SQLite pragmas**: WAL, `synchronous=NORMAL`, `busy_timeout`,
  larger page cache on every connection — reads no longer block the
  writer and commits are faster on a small disk.
- **Memory search scanned every row.** Added an inverted index
  (embedding bucket → rows) built with the existing index cache;
  search and duplicate-check now score only rows sharing a query
  bucket. This is what keeps the 100k corpus chat fast.
- **Keep-alive HTTP clients** instead of a fresh TLS handshake per
  call: linked apps/AI providers (`services/linked.py`), Phase 7
  connectors (`connectors/base.py`), Ollama (`services/ollama_client.py`,
  still `trust_env=False`), research + dictionary online calls
  (shared `requests.Session`).
- **Preload at startup** (background threads, already existed for
  memory index/voice/Ollama): dictionary seed + curated words and
  linked-app tables now warm too, so first dictionary/integrations
  tap has no cold start. Linked-app table creation is also once-only.
- **Caches already in place and verified by the profile**: research
  result cache (1 h), dictionary DB cache (now versioned), chat reply
  cache, Ollama reachability cache (5 s), memory index cache.

## Notes

- Startup is mostly FastAPI/framework import (~0.76 s cumulative in
  `-X importtime`); app code is the smaller part. The server is
  long-running, so this is paid once per restart, and index/voice/
  Ollama warm-up happens in background threads after boot.
- Real internet research (Wikipedia + web fetch) and Ollama
  generation are network/model bound and are not in this table;
  the research cache hit is what repeat questions pay.
