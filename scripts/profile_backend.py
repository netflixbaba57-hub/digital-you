#!/usr/bin/env python3
"""Profile major backend actions in milliseconds (no network).

Uses a throwaway DB/storage, seeds a small corpus, mocks research
sources, and reports median ms per action: startup, chat (corpus),
dictionary, research cache hit, integrations list, memory search.

Run: python scripts/profile_backend.py [--corpus 2000]
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}/profile.db"
os.environ["STORAGE_DIR"] = _tmp.name
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def median_ms(fn, runs: int = 20) -> float:
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000)
    return statistics.median(times)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=int, default=2000)
    args = parser.parse_args()

    t0 = time.perf_counter()
    from main import app  # noqa: F401  (import = most of startup)
    import_ms = (time.perf_counter() - t0) * 1000

    from fastapi.testclient import TestClient
    from database.db import get_connection, init_db
    from services import dictionary as ds
    from services import memory_service as ms
    from services import research as rs

    init_db()
    # Seed corpus rows directly (bulk) with real embeddings.
    with get_connection() as conn:
        rows = []
        for i in range(args.corpus):
            content = (f"Question: how to set MikroTik queue speed limit {i}? "
                       f"Answer: use simple queue max-limit for user {i}.")
            rows.append(("educational", content, "corpus:profile",
                         ms.encode_embedding(ms.embed_sparse(content)), 0))
        conn.executemany(
            "INSERT INTO memories (category, content, source, embedding, user_id)"
            " VALUES (?,?,?,?,?)", rows)
        conn.commit()
    ms._invalidate_index()
    t0 = time.perf_counter()
    indexed = ms.warm_index()
    index_ms = (time.perf_counter() - t0) * 1000

    # Mock research network; first call fills the cache.
    rs.search_wikipedia = lambda topic, limit=5: [{
        "title": "Queue", "snippet": "Queues limit speed.",
        "url": "https://example.com/q", "source": "Wikipedia"}]
    rs.search_duckduckgo = lambda topic, limit=8: []
    rs.fetch_page_text = lambda url, max_chars=4000: "Queues limit speed per user."
    rs._cache.clear()
    rs.research("MikroTik queue profile", "quick")
    ds.lookup("basic")  # warm dictionary cache

    import itertools
    _counter = itertools.count(100)
    with TestClient(app) as client:  # lifespan: preload threads start
        results = [
            ("startup import (main)", import_ms, 1),
            (f"memory index warm ({indexed} rows)", index_ms, 1),
            # Vary the question so the chat reply cache cannot answer.
            ("chat corpus answer", median_ms(lambda: client.post(
                "/api/chat", json={"message":
                    f"how to set MikroTik queue speed limit {next(_counter)}?"}), 10), 10),
            ("dictionary curated (cached)", median_ms(lambda: ds.lookup("network")), 20),
            ("dictionary seed urdu (kitab)", median_ms(lambda: ds.lookup("kitab")), 20),
            ("research cache hit", median_ms(
                lambda: rs.research("MikroTik queue profile", "quick")), 20),
            ("integrations list", median_ms(
                lambda: client.get("/api/integrations"), 10), 10),
            ("memory search", median_ms(
                lambda: ms.search_memories("MikroTik queue speed limit", limit=5)), 20),
            ("health", median_ms(lambda: client.get("/health"), 10), 10),
        ]
    print(f"{'action':42s} {'median ms':>10s}  runs")
    for name, ms_value, runs in results:
        print(f"{name:42s} {ms_value:10.2f}  {runs}")


if __name__ == "__main__":
    main()
