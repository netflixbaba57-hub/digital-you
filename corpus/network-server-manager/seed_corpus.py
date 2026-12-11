"""Seed the network-engineer / server-manager corpus into Digital You memory.

Usage:
    python seed_corpus.py [backend_url]
    python seed_corpus.py http://192.168.9.198:8000

Each Q&A row becomes one memory (category "educational", source
"corpus:network-server-manager") via POST /api/memory. The brain retrieves
relevant memories semantically when answering, so Digital You can answer
network/server questions from this corpus. Safe to re-run: the backend
merges near-duplicate memories instead of storing them twice.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = (
    "network-engineer-qa.jsonl",
    "server-manager-qa.jsonl",
    "extra-topics-qa.jsonl",
    "couples-conversation-qa.jsonl",
    "commercial-conversation-qa.jsonl",
    "textile-conversation-qa.jsonl",
    "hospital-conversation-qa.jsonl",
    "construction-conversation-qa.jsonl",
)


def post_memory(base: str, content: str) -> dict:
    body = json.dumps(
        {
            "category": "educational",
            "content": content,
            "source": "corpus:network-server-manager",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        base.rstrip("/") + "/api/memory",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
    total = added = merged = failed = 0
    for name in FILES:
        for line in (HERE / name).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            content = f"{row['question']} {row['answer']}"
            total += 1
            try:
                result = post_memory(base, content)
            except Exception as exc:  # keep going, report at the end
                failed += 1
                print(f"FAIL {row.get('topic')}: {exc}")
                continue
            if result.get("duplicate"):
                merged += 1
            else:
                added += 1
    print(
        f"corpus seed done: total={total} added={added} "
        f"merged_duplicates={merged} failed={failed} backend={base}"
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
