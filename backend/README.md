# Backend — Digital You (Phase 2)

> This backend is **only the local server the phone connects to over LAN**.
> Digital You is a mobile app — there is no desktop app, exe, or installer.

Python 3.11+ / FastAPI. Local only — no paid APIs, no external keys.

## Run (Windows PowerShell)

```powershell
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Run (Linux / macOS)

```bash
cp .env.example .env
python3 -m venv /tmp/digital-you-venv
source /tmp/digital-you-venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Endpoints

| Method | Path | Description |
| ------ | ---- | ----------- |
| GET | `/health` | Liveness check |
| GET | `/api/status` | Version, phase, Ollama reachability |
| POST | `/api/chat` | `{"message": "...", "history": [...]}` → `{reply, source, model, intent, tool, confidence}`; Ollama reply, or labelled fallback if Ollama is down |
| GET | `/api/models` | `{reachable, models, model}` — models pulled in local Ollama |
| GET | `/api/memory?category=personal` | List memories |
| POST | `/api/memory` | `{"category": "...", "content": "...", "source": "..."}` |
| DELETE | `/api/memory/{id}` | Delete one memory |

## Tests

```bash
python -m pytest ../tests -v
```

Phase 2 adds the local AI brain (Ollama + intent classifier + history); see `docs/PHASE-2.md`.

Memory is SQLite (`storage/digital_you.db`, created on first run, git-ignored).
Phase 5 moves this to PostgreSQL + pgvector with local embeddings.
