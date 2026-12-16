"""Bulk-seed the 100k corpus directly into the backend SQLite DB.

Why direct-to-DB: POST /api/memory does a duplicate check per insert;
100k API calls would take hours. This script batch-inserts with
exact-content-hash dedupe and precomputed sparse embeddings, in
minutes on a small VM. Safe to re-run (already-seeded rows skipped).

VM usage (one command, from repo root):
    cd ~/digital-you && backend/.venv/bin/python corpus/seed_100k.py

DB path discovery: --db <path> if given, else DATABASE_URL from
backend/.env, else backend/storage/digital_you.db (the default in
backend/core/config.py). Restart the backend after seeding so the
search index cache reloads (it also auto-detects count changes).

Rows are category=educational, user_id=0, source=corpus:100k — shared
read-only knowledge visible to every login, like the original 220.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# --- embedding: identical hashing to backend/services/memory_service.py
_STOPWORDS = frozenset("""
a an the is are was were be been being am do does did done have has had
i you he she it we they me him her us them my your his its our their
this that these those there here what when where who whom which why how
can could will would shall should may might must of to in on at for with
by from as and or but if then so not no yes please just very really
about into over under after before between through during
kya hai hain ho ga gi kar karo mujhe tumhe mera tera apna kab kahan
kyun kaise kitne bhi
""".split())
_SYNONYMS = {"colour": "color", "favourite": "favorite", "favourites": "favorite",
             "organise": "organize", "organised": "organized", "behaviour": "behavior",
             "centre": "center", "travelled": "traveled", "travelling": "traveling",
             "automobile": "car", "bike": "bicycle", "telly": "television",
             "film": "movie", "flat": "apartment", "mum": "mother", "dad": "father",
             "bro": "brother", "sis": "sister"}

def tokenize(text: str) -> list[str]:
    tokens = []
    for raw in re.findall(r"[a-z]+", text.lower()):
        word = _SYNONYMS.get(raw, raw)
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 4 and word.endswith("ing"):
            word = word[:-3]
        elif len(word) > 4 and word.endswith("ed"):
            word = word[:-2]
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if word and word not in _STOPWORDS:
            tokens.append(word)
    return tokens

def embed_sparse_json(text: str, dim: int = 256) -> str:
    counts = Counter(tokenize(text))
    vec: dict[int, float] = {}
    for token, count in counts.items():
        idx = int(hashlib.md5(token.encode()).hexdigest(), 16) % dim
        vec[idx] = vec.get(idx, 0.0) + float(count)
    norm = math.sqrt(sum(v * v for v in vec.values()))
    if norm == 0:
        return json.dumps({"s": {}})
    return json.dumps({"s": {str(i): round(v / norm, 6) for i, v in vec.items()}})

def discover_db(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    env = ROOT / "backend" / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().upper().startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip().strip('"').strip("'")
                path = url.removeprefix("sqlite:///")
                p = Path(path)
                return p if p.is_absolute() else (ROOT / "backend" / p)
    return ROOT / "backend" / "storage" / "digital_you.db"

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None, help="SQLite DB path (default: auto-discover)")
    ap.add_argument("--corpus", default=str(HERE / "corpus-100k.jsonl.gz"))
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    db_path = discover_db(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"db={db_path} corpus={args.corpus}")
    conn = sqlite3.connect(db_path)
    conn.execute("""CREATE TABLE IF NOT EXISTS memories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT NOT NULL DEFAULT 'personal', content TEXT NOT NULL,
        source TEXT, embedding TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        user_id INTEGER NOT NULL DEFAULT 0)""")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(memories)")}
    if "user_id" not in cols:
        conn.execute("ALTER TABLE memories ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0")
    if "embedding" not in cols:
        conn.execute("ALTER TABLE memories ADD COLUMN embedding TEXT")
    existing = {hashlib.sha256(c.encode()).hexdigest()
                for (c,) in conn.execute("SELECT content FROM memories WHERE source LIKE 'corpus:%'")}
    print(f"existing corpus rows={len(existing)}")
    t0 = time.time()
    total = inserted = skipped = 0
    batch: list[tuple] = []
    if not Path(args.corpus).exists():
        # Binary .gz cannot travel through the GitHub connector; the
        # generator is deterministic (seed 42) and rebuilds it in ~5s.
        print("corpus file missing, generating it first...")
        import subprocess, sys
        subprocess.run([sys.executable, str(HERE / "generate_100k.py"),
                        "--out", args.corpus], check=True)
    opener = gzip.open if args.corpus.endswith(".gz") else open
    with opener(args.corpus, "rt", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            content = f"{row['question']} {row['answer']}"
            total += 1
            h = hashlib.sha256(content.encode()).hexdigest()
            if h in existing:
                skipped += 1
                continue
            existing.add(h)
            batch.append(("educational", content, "corpus:100k",
                          embed_sparse_json(content), 0))
            if len(batch) >= 5000:
                conn.executemany(
                    "INSERT INTO memories (category, content, source, embedding, user_id)"
                    " VALUES (?, ?, ?, ?, ?)", batch)
                conn.commit()
                inserted += len(batch)
                batch = []
                print(f"  inserted={inserted} elapsed={time.time()-t0:.0f}s")
            if args.limit and total >= args.limit:
                break
    if batch:
        conn.executemany(
            "INSERT INTO memories (category, content, source, embedding, user_id)"
            " VALUES (?, ?, ?, ?, ?)", batch)
        conn.commit()
        inserted += len(batch)
    count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    corpus_count = conn.execute(
        "SELECT COUNT(*) FROM memories WHERE source LIKE 'corpus:%'").fetchone()[0]
    conn.close()
    print(f"seed done: total={total} inserted={inserted} skipped_existing={skipped} "
          f"memories_total={count} corpus_rows={corpus_count} "
          f"time={time.time()-t0:.1f}s db_size_mb={db_path.stat().st_size/1e6:.0f}")
    print("Restart backend now so search index reloads.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
