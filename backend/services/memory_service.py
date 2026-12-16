"""Memory service — Phase 5: permanent AI memory.

SQLite + local embeddings, no external model, no paid API, nothing leaves
the PC. Each memory has a category, content, a source reference, and a
local embedding (stored as JSON in the ``embedding`` column).

Embeddings are hashing TF embeddings: tokens are normalised (synonym map
+ light stemming), stopwords are dropped, each token is hashed into one of
``MEMORY_EMBEDDING_DIM`` buckets, counts are L2-normalised. Cosine
similarity over those vectors is the semantic search: a paraphrase that
shares content words scores high even when the wording differs, while
unrelated text scores near zero. This is deliberately a *local* stand-in
for a real embedding model — it is honest about that in docs/PHASE-5.md,
and PostgreSQL + pgvector with a real local embedding model is the
documented scale-up path (Phase 5 keeps the same API, so the upgrade
does not change the mobile app).

Duplicate detection: a new memory whose embedding is at least
``MEMORY_DUPLICATE_THRESHOLD`` similar to an existing one is merged into
that existing row (source updated, ``updated_at`` bumped) instead of
creating a second row — the same fact is never stored twice.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import re
import time
from collections import Counter

from core.config import settings
from services.auth_users import current_user_id


def _visible() -> tuple[str, tuple]:
    uid = current_user_id.get()
    if uid == 0:
        return "1=1", ()
    return "(user_id = ? OR (user_id = 0 AND source LIKE 'corpus:%'))", (uid,)
from database.db import get_connection, init_db

CATEGORIES = ("personal", "conversational", "preferences", "educational", "instructions", "decisions")
VALID_CATEGORIES = frozenset(CATEGORIES)

# Words that carry no meaning for search (dropped from embeddings).
_STOPWORDS = frozenset(
    """
    a an the is are was were be been being am do does did done have has had
    i you he she it we they me him her us them my your his its our their
    this that these those there here what when where who whom which why how
    can could will would shall should may might must of to in on at for with
    by from as and or but if then so not no yes please just very really
    about into over under after before between through during
    kya hai hain ho ga gi kar karo mujhe tumhe mera tera apna kab kahan
    kyun kaise kitne bhi bhi hai hain
    """.split()
)

# Spelling / synonym normalisation so paraphrases still match:
# "favourite colour" and "favorite color" become the same tokens.
_SYNONYMS = {
    "colour": "color",
    "favourite": "favorite",
    "favourites": "favorite",
    "organise": "organize",
    "organised": "organized",
    "behaviour": "behavior",
    "centre": "center",
    "travelled": "traveled",
    "travelling": "traveling",
    "automobile": "car",
    "bike": "bicycle",
    "telly": "television",
    "film": "movie",
    "flat": "apartment",
    "mum": "mother",
    "dad": "father",
    "bro": "brother",
    "sis": "sister",
}


def tokenize(text: str) -> list[str]:
    """Lowercase, synonym-normalise, stem lightly, drop stopwords."""
    tokens: list[str] = []
    for raw in re.findall(r"[a-z]+", text.lower()):
        word = _SYNONYMS.get(raw, raw)
        # Light stemming: plurals / -ing / -ed, only on longer words so
        # short words ("bus", "this") are never mangled.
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


def embed(text: str, dim: int | None = None) -> list[float]:
    """Hashing TF embedding, L2-normalised. []-vector for empty text."""
    dim = dim or settings.memory_embedding_dim
    counts = Counter(tokenize(text))
    vec = [0.0] * dim
    for token, count in counts.items():
        idx = int(hashlib.md5(token.encode()).hexdigest(), 16) % dim
        vec[idx] += float(count)
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return vec
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two (already normalised) vectors."""
    return sum(x * y for x, y in zip(a, b))


def embed_sparse(text: str, dim: int | None = None) -> dict[int, float]:
    """Sparse form of embed(): only non-zero buckets. 100k rows of dense
    256-float JSON would be ~200MB; sparse is ~10x smaller and scoring
    only touches the query's buckets."""
    return {i: v for i, v in enumerate(embed(text, dim)) if v}

def encode_embedding(vec) -> str:
    if isinstance(vec, dict):
        sparse = vec
    else:
        sparse = {i: v for i, v in enumerate(vec) if v}
    return json.dumps({"s": {str(i): round(v, 6) for i, v in sparse.items()}})

def decode_embedding(raw) -> dict[int, float] | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if isinstance(data, dict) and "s" in data:
        return {int(i): float(v) for i, v in data["s"].items()}
    if isinstance(data, list):  # legacy dense format
        return {i: float(v) for i, v in enumerate(data) if v}
    return None

def _score(qsparse: dict[int, float], sparse: dict[int, float]) -> float:
    return sum(v * sparse.get(i, 0.0) for i, v in qsparse.items())

# In-memory index cache for 100k-scale search. Keyed by (count, max id,
# max updated_at) so external bulk seeding is picked up automatically;
# local writes also clear it explicitly.
_INDEX_CACHE: dict = {"key": None, "rows": [], "inverted": {}, "checked_at": 0.0}

def _invalidate_index() -> None:
    _INDEX_CACHE["key"] = None
    _INDEX_CACHE["rows"] = []
    _INDEX_CACHE["inverted"] = {}
    _INDEX_CACHE["checked_at"] = 0.0

def warm_index() -> int:
    """Pre-load the search index (call at startup in a thread)."""
    init_db()
    with get_connection() as conn:
        return len(_load_index(conn))

def _load_index(conn) -> list[tuple]:
    now = time.monotonic()
    key_row = conn.execute(
        "SELECT COUNT(*), COALESCE(MAX(id),0), COALESCE(MAX(updated_at),'') FROM memories"
    ).fetchone()
    key = tuple(key_row)
    _INDEX_CACHE["checked_at"] = now
    if _INDEX_CACHE["key"] == key:
        return _INDEX_CACHE["rows"]
    rows = []
    for row in conn.execute(
        "SELECT id, category, user_id, source, embedding FROM memories"
    ).fetchall():
        sparse = decode_embedding(row["embedding"])
        if sparse is None:
            content = conn.execute(
                "SELECT content FROM memories WHERE id = ?", (row["id"],)
            ).fetchone()["content"]
            sparse = embed_sparse(str(content))
            conn.execute("UPDATE memories SET embedding = ? WHERE id = ?",
                         (encode_embedding(sparse), row["id"]))
        rows.append((row["id"], row["category"], row["user_id"], row["source"], sparse))
    conn.commit()
    # Inverted index bucket -> [(row_index, weight)]: search then only
    # scores rows sharing a query bucket instead of scanning all 100k.
    inverted: dict[int, list[tuple[int, float]]] = {}
    for idx, (_rid, _cat, _uid, _src, sparse) in enumerate(rows):
        for bucket, weight in sparse.items():
            inverted.setdefault(bucket, []).append((idx, weight))
    _INDEX_CACHE["key"] = key
    _INDEX_CACHE["rows"] = rows
    _INDEX_CACHE["inverted"] = inverted
    return rows


def _candidate_scores(qsparse: dict[int, float]) -> dict[int, float]:
    """Row-index -> cosine score, via the inverted index only."""
    scores: dict[int, float] = {}
    inverted = _INDEX_CACHE.get("inverted") or {}
    for bucket, qweight in qsparse.items():
        for idx, weight in inverted.get(bucket, ()):  # shared buckets only
            scores[idx] = scores.get(idx, 0.0) + qweight * weight
    return scores


def _row_to_dict(row) -> dict:
    d = dict(row)
    d.pop("embedding", None)  # never expose the raw vector over the API
    return d


def _backfill_embedding(conn, row) -> dict[int, float]:
    """Compute + store the embedding for a row that has none (e.g. a
    Phase 1–4 memory written before embeddings existed)."""
    sparse = decode_embedding(row["embedding"])
    if sparse is not None:
        return sparse
    sparse = embed_sparse(str(row["content"]))
    conn.execute(
        "UPDATE memories SET embedding = ? WHERE id = ?",
        (encode_embedding(sparse), row["id"]),
    )
    return sparse


def add_memory(category: str, content: str, source: str | None = None) -> dict:
    """Add a memory, or merge into an existing near-duplicate.

    Returns the row dict plus ``duplicate`` (bool). Raises ValueError
    for an invalid category or empty content.
    """
    init_db()
    if category not in VALID_CATEGORIES:
        raise ValueError(f"invalid category {category!r}; use one of: {', '.join(CATEGORIES)}")
    content = content.strip()
    if not content:
        raise ValueError("content must not be empty")
    vec = embed_sparse(content)
    with get_connection() as conn:
        # Duplicate check via cached sparse index (own rows only) —
        # O(rows x query buckets), fast even with a 100k shared corpus.
        uid = current_user_id.get()
        best: tuple[float, int] | None = None
        rows = _load_index(conn)
        for idx, score in _candidate_scores(vec).items():
            rid, _cat, ruid, _src, _sparse = rows[idx]
            if ruid != uid:
                continue
            if best is None or score > best[0]:
                best = (score, rid)
        if best is not None and best[0] >= settings.memory_duplicate_threshold:
            existing = conn.execute(
                "SELECT * FROM memories WHERE id = ?", (best[1],)).fetchone()
            new_source = source or existing["source"]
            conn.execute(
                "UPDATE memories SET source = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_source, existing["id"]),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (existing["id"],)).fetchone()
            merged = _row_to_dict(row)
            merged["duplicate"] = True
            merged["similarity"] = round(best[0], 3)
            _invalidate_index()
            return merged
        cur = conn.execute(
            "INSERT INTO memories (category, content, source, embedding, user_id) VALUES (?, ?, ?, ?, ?)",
            (category, content, source, encode_embedding(vec), current_user_id.get()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
        created = _row_to_dict(row)
        created["duplicate"] = False
        _invalidate_index()
        return created


def list_memories(category: str | None = None, limit: int = 100, q: str | None = None) -> list[dict]:
    """List memories, or semantic-search them when ``q`` is given.

    With ``q``, results are ranked by cosine similarity and only rows
    scoring at least ``MEMORY_SEARCH_THRESHOLD`` are returned, each with
    a ``score`` field. Without ``q``, newest first (old behaviour).
    """
    limit = max(1, min(int(limit), 10000))
    init_db()
    if q and q.strip():
        return search_memories(q, category=category, limit=limit)
    with get_connection() as conn:
        vis, vp = _visible()
        if category:
            rows = conn.execute(
                f"SELECT * FROM memories WHERE category = ? AND {vis} ORDER BY id DESC LIMIT ?",
                (category, *vp, limit),
            ).fetchall()
        else:
            rows = conn.execute(f"SELECT * FROM memories WHERE {vis} ORDER BY id DESC LIMIT ?", (*vp, limit)).fetchall()
    return [_row_to_dict(r) for r in rows]


def search_memories(query: str, category: str | None = None, limit: int = 10) -> list[dict]:
    """Semantic search over the cached sparse index (100k-ready).

    Scores only the query's non-zero buckets per row, filters by
    visibility/category, and fetches full content only for the top hits.
    """
    init_db()
    qsparse = embed_sparse(query)
    if not qsparse:
        return []
    limit = max(1, min(int(limit), 500))
    threshold = settings.memory_search_threshold
    uid = current_user_id.get()
    with get_connection() as conn:
        rows = _load_index(conn)
        scored: list[tuple[float, int]] = []
        for idx, score in _candidate_scores(qsparse).items():
            if score < threshold:
                continue
            rid, rcat, ruid, rsrc, _sparse = rows[idx]
            if category and rcat != category:
                continue
            if uid != 0 and not (ruid == uid or (ruid == 0 and (rsrc or "").startswith("corpus:"))):
                continue
            scored.append((score, rid))
        top = heapq.nlargest(limit, scored)
        out = []
        for score, rid in top:
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (rid,)).fetchone()
            if row is None:
                continue
            d = _row_to_dict(row)
            d["score"] = round(score, 3)
            out.append(d)
        return out


def get_memory(memory_id: int) -> dict | None:
    init_db()
    with get_connection() as conn:
        vis, vp = _visible()
        row = conn.execute(f"SELECT * FROM memories WHERE id = ? AND {vis}", (memory_id, *vp)).fetchone()
    return _row_to_dict(row) if row else None


def update_memory(
    memory_id: int,
    content: str | None = None,
    category: str | None = None,
    source: str | None = None,
) -> dict | None:
    """Update a memory (re-embedding it when the text changes).

    Returns the updated row, or None when the id does not exist.
    Raises ValueError for an invalid category or empty content.
    """
    init_db()
    if category is not None and category not in VALID_CATEGORIES:
        raise ValueError(f"invalid category {category!r}; use one of: {', '.join(CATEGORIES)}")
    if content is not None and not content.strip():
        raise ValueError("content must not be empty")
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM memories WHERE id = ? AND user_id = ?", (memory_id, current_user_id.get())).fetchone()
        if row is None:
            return None
        new_content = content.strip() if content is not None else row["content"]
        new_category = category if category is not None else row["category"]
        new_source = source if source is not None else row["source"]
        vec = embed(new_content) if content is not None else None
        if vec is not None:
            conn.execute(
                "UPDATE memories SET category = ?, content = ?, source = ?, embedding = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_category, new_content, new_source, encode_embedding(vec), memory_id),
            )
        else:
            conn.execute(
                "UPDATE memories SET category = ?, content = ?, source = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_category, new_content, new_source, memory_id),
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    _invalidate_index()
    return _row_to_dict(updated)


def delete_memory(memory_id: int) -> bool:
    init_db()
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ? AND user_id = ?", (memory_id, current_user_id.get()))
        conn.commit()
        _invalidate_index()
        return cur.rowcount > 0


def list_categories() -> list[dict]:
    """All six categories with their memory counts (zero included)."""
    init_db()
    with get_connection() as conn:
        vis, vp = _visible()
        rows = conn.execute(
            f"SELECT category, COUNT(*) AS n FROM memories WHERE {vis} GROUP BY category", vp
        ).fetchall()
    counts = {r["category"]: r["n"] for r in rows}
    return [{"category": c, "count": counts.get(c, 0)} for c in CATEGORIES]
