# Digital You — Phase 10: Security & optimisation

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product. The
FastAPI backend only runs on loly's PC / home server so the phone can
reach it over the LAN. There is **no Windows desktop app, no desktop GUI,
no installer, no exe, and no tkinter/console PC app** for Digital You,
and none will be built in any future phase. Phase 11 is deployment /
packaging of the mobile app + backend, not a PC app.

## What Phase 10 built

### Encryption at rest (`backend/services/security.py`)
- Sensitive fields are stored encrypted with Fernet (AES-128-CBC +
  HMAC-SHA256, random IV per value — the same text encrypts differently
  every time). Key from `DIGITAL_YOU_KEY` in `backend/.env`, else a key
  file generated on first use at `storage/.digital-you.key` with mode
  0600. The key file is git-ignored; never commit, email, or cloud-backup
  it. Generate a key with:
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- First encrypted field: personality samples (Phase 4). `add_sample`
  encrypts, `get_profile` / `list_samples` decrypt — the API is
  unchanged and old plaintext rows (Phases 1–9) still read fine
  (`enc1:` prefix marks encrypted values; anything else passes through).
- Memory *content* is deliberately NOT encrypted at rest: semantic
  search (Phase 5) needs plaintext to embed it. The SQLite file lives
  on the user's own PC and is never synced anywhere. If you need
  whole-disk protection, use your OS disk encryption.
- Wrong key / corrupt value raises a clear `ValueError` ("cannot decrypt
  stored value — the encryption key is wrong…"), never a silent empty
  string. If the key is lost, encrypted fields cannot be recovered —
  that is the point.

### Token storage
- `store_token` / `load_token` / `delete_token` / `list_token_names`:
  tokens live as Fernet-encrypted files under `storage/tokens/<name>.enc`
  (0600). Only *names* are ever listed or returned; values are never
  logged and never leave the backend. `.env` remains the normal home
  for integration tokens (Phase 7); this helper is for anything the app
  itself must persist. API: `GET/POST/DELETE /api/security/tokens`
  (names only; bad names and empty values are 422).

### Security headers, size limits, rate limiting (`backend/main.py`)
- Every response gets `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Content-Security-Policy: default-src 'self'`, and `Cache-Control:
  no-store` on `/api/*` (the phone must not cache personal data).
- Requests over `MAX_REQUEST_BYTES` (default 110 MB, above the 100 MB
  video cap) are refused with 413 before the body is read.
- Per-IP sliding-window rate limiting on the sensitive endpoints only
  (`/api/security/*`, `/api/chat`, `/api/backup/*`, `/api/data/*`):
  default 300 requests / 60 s, configurable via `RATE_LIMIT_MAX_REQUESTS`
  / `RATE_LIMIT_WINDOW_SECONDS`. Ordinary reads (memory list, videos,
  status) are not throttled — the phone polls them often.
- This is a LAN service, not a public server: the headers and limits
  are defence in depth, not a substitute for keeping the backend behind
  the home network. **Still no HTTPS** — plain HTTP on the LAN only.
  Do not expose port 8000 to the internet.

### TTL caching
- In-memory TTL caches (default 5 s, `SECURITY_CACHE_TTL_SECONDS`) for
  `GET /api/status` and memory search (`?q=`). Any memory write
  invalidates the search cache, so a search never misses a just-added
  memory; backup import / erase invalidate both caches. A few seconds
  of staleness on status is harmless — it is the user's own local data.

### Security audit log
- `security_audit` table (migration in `database/db.py`): every
  sensitive action — backup export/import, erase, token store/delete —
  with action + detail only. No values, no message bodies, ever.
  `GET /api/security/audit?limit=` lists it, newest first.

### Backup export / import / erase (`backend/services/backup.py`)
- `POST /api/backup/export` — downloads `digital-you-backup-YYYYMMDD-HHMMSS.json`:
  memories, personality samples, responder settings, reminders,
  documents (full text), video metadata (title/summary/key points —
  video *files* are not in the backup). It never contains tokens or
  secrets: `scrub_secrets` strips any key matching
  token/secret/password/api-key at any depth (asserted in tests and
  verified live). Samples are exported as plaintext — it is the user's
  own data in a file they control; keep the file somewhere safe.
- `POST /api/backup/import` — `{"backup": {...}, "confirm": true}`.
  Validates format (`digital-you-backup`) and version first, then
  *merges*: memories go through the normal duplicate check, so
  re-importing never doubles them. Without `confirm` it is 400 and
  nothing changes. A bad format/version is 400. Bad reminder times are
  skipped and reported, not fatal.
- `DELETE /api/data/erase` — `{"confirm": true}` deletes ALL local user
  data (memories, personality, videos + their files, responder
  inbox/history/settings, task runs, reminders, documents + their
  files, both audit logs) and reports per-table counts. The erase
  itself is then audit-logged as the only remaining row. Without
  confirm it is 400 and nothing is deleted. Tokens and the encryption
  key are kept — delete them explicitly for a full reset.
- `GET /api/security/status` — encryption state, backup availability,
  data counts, rate-limit + cache config, token/audit counts. No
  secrets, no values.

### Performance notes
- Ollama is already lazy: the brain only calls it per chat request;
  no model is loaded at backend startup. Nothing changed here except
  documenting it — model loading optimisation is "don't load what you
  don't use", and the 5 s status/search caches remove the phone's
  repeated polling cost.
- Video processing stays synchronous-but-bounded (Phase 6). **No
  Celery / background jobs in this phase** — a background job system
  is documented as later work, not claimed. The reminder/notification
  system is still ranking-only (Phase 9): no daemon, no push.
- Battery / network: the app polls `/health` + `/api/status` only on
  open / refresh (no background polling loop was added); voice and
  chat are on-demand. No battery test was run on a real phone here —
  see "NOT tested" below.

### Mobile (`mobile/`)
- **Biometric lock** (`local_auth`): Settings → Security → "Lock app
  with biometrics". Turning it on needs one successful unlock first
  (so a stranger cannot lock the owner out); the app then starts on a
  lock screen (fingerprint / face / device PIN, with PIN fallback —
  `biometricOnly: false`). If the device has no biometrics enrolled,
  `AuthService` reports "not available" and the app never crashes and
  never strands the user — the lock screen offers "Continue without
  unlocking". `USE_BIOMETRIC` permission added to AndroidManifest.
- **Backup & data** (Settings → Security): Export backup (saves the
  JSON to the phone's documents folder and shows the path), Restore
  backup (path field, pre-filled from the last export, confirm dialog),
  Erase all my data (confirm dialog, no undo). Security status card
  shows encryption state, stored-item counts, tokens, audit events.
- **Offline indicator** (Home): when the backend is unreachable, an
  orange "Offline — backend not reachable" banner explains what still
  works (saved data already on the phone) and what needs the backend
  (chat, voice, new learning). Core screens still open and show cached
  / local data where available.
- `ApiService` gained `SecurityStatus` + `getSecurityStatus()`,
  `exportBackup()`, `importBackup()`, `eraseAllData()`,
  `getSecurityAudit()`. `pubspec.yaml` 1.0.0+1, `local_auth: ^2.3.0`.

## API (new in Phase 10)

| Endpoint | What it does |
|---|---|
| `GET /api/security/status` | Encryption, backup, rate-limit, counts (no secrets) |
| `GET /api/security/audit?limit=` | Security audit log, newest first |
| `GET /api/security/tokens` | Stored token *names* only |
| `POST /api/security/tokens` | `{"name", "value"}` — stores one token encrypted (201) |
| `DELETE /api/security/tokens/{name}` | Deletes one stored token (404 missing) |
| `POST /api/backup/export` | Downloads the backup JSON (attachment) |
| `POST /api/backup/import` | `{"backup": {...}, "confirm": true}` — merge restore |
| `DELETE /api/data/erase` | `{"confirm": true}` — deletes all local user data |
| `GET /api/status` | Now also `encryption_enabled`, `encryption_key_source`, `rate_limit_*`, `security_cache_ttl_seconds`. Version **1.0.0**, phase **"10"**. |

## Config (new in `backend/.env.example`)

`DIGITAL_YOU_KEY=` (empty = auto-generate `storage/.digital-you.key`),
`RATE_LIMIT_MAX_REQUESTS=300`, `RATE_LIMIT_WINDOW_SECONDS=60`,
`SECURITY_CACHE_TTL_SECONDS=5`, `MAX_REQUEST_BYTES=115343360`.
New dependency: `cryptography==44.0.0` in `backend/requirements.txt`.

## Test evidence (this VM, 2026-12-10)

- `python3 -m py_compile` all backend files: PASS.
- `pytest tests -v`: **249 passed, 0 failed** (Phase 1–9: 234, Phase 10:
  15 new). One failure found and fixed during testing: my cache test
  asserted a search *before* seeding found nothing, but earlier tests
  in the same file had already seeded that memory — the test was wrong,
  not the code (it now uses fresh content).
- Live test (fresh uvicorn on port 8130, temp DB, killed afterwards):
  `/health` ok, `/api/status` phase `"10"` version `1.0.0`,
  `/api/security/status` encryption on (key source `file`,
  `key_file_exists: false` before first encrypt); memory + personality
  sample added (profile learned, greeting Salam, Roman Urdu ratio 0.67);
  token stored (names list shows it, value never returned); raw DB
  sample value is ciphertext (`enc1:gAAAAAB…`, no plaintext);
  `.digital-you.key` and `tokens/*.enc` are both mode 0600; backup
  export downloads as attachment, contains the memory + sample, and
  contains **no** token value and **no** secret-looking keys; import
  without confirm → 400 and nothing changed; delete the memory, import
  with confirm → restored (`memories_added: 1`, searchable again);
  erase without confirm → 400; erase with confirm → deleted
  (memories 1, personality_samples 2, responder_settings 1,
  security_audit 3), `backup_available: false`, audit log holds only
  `data_erased`; security headers present (`nosniff`, `DENY`,
  `no-store`). Server killed after the test (port 8130 closed).
- Rate limiting live: the mechanism is proven by the pytest test
  (limit 5 → 6th request 429, then reset); the live server was only
  hit a few times against the default limit of 300, so no live 429
  was produced — that is expected, not a gap.

## NOT tested here (honest limits)

- **No Flutter build.** Flutter is not installed on this Linux VM, so
  the biometric lock screen, backup buttons, erase dialog and offline
  banner were written carefully by hand (null-safe, same patterns as
  the other screens) but `flutter analyze` / `flutter run` / the widget
  test were not run — all need loly's PC + phone.
- **No biometric auth on a real device.** `local_auth` behaviour on a
  phone with / without enrolled biometrics is by design (graceful
  fallback) but unproven until loly turns the lock on on his phone.
- **No iOS build.** There is no iOS test here at all — no macOS, no
  Xcode, no iPhone. The Flutter code is platform-neutral, but the iOS
  build, permissions and biometric prompt are untested.
- **No battery / network-interruption test on a real phone.** The
  backend survives the backend being down (labelled fallbacks +
  offline banner), but real-world battery drain and flaky-LAN
  behaviour were not measured.
- **No live Ollama / Whisper / Piper run in this phase** (unchanged
  from earlier phases — none runs on this VM).
- **No background jobs / Celery.** Deliberately not built; video
  processing is still synchronous-but-bounded.

## Phone test (loly, on his phone + PC)

1. Backend: `pip install -r requirements.txt` (picks up
   `cryptography`), then `uvicorn main:app --host 0.0.0.0 --port 8000`.
2. `GET /api/security/status` — encryption on, key source `file`.
3. Settings → Security: turn the biometric lock on (one unlock),
   kill the app, reopen — lock screen appears; unlock works; "Continue
   without unlocking" also works.
4. Settings → Security → Export backup — note the file path; check the
   JSON has your memories and no token values.
5. Delete a memory, then Restore backup with the same file — the memory
   comes back, no duplicates on a second restore.
6. Turn the phone's Wi-Fi off (or stop the backend) — Home shows the
   orange Offline banner; saved memories still open.
7. Erase: only when you mean it — it deletes everything on the backend
   with no undo (export a backup first).
