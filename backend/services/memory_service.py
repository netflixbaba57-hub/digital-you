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
import json
import math
import re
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


def _row_to_dict(row) -> dict:
    d = dict(row)
    d.pop("embedding", None)  # never expose the raw vector over the API
    return d


def _backfill_embedding(conn, row) -> list[float]:
    """Compute + store the embedding for a row that has none (e.g. a
    Phase 1–4 memory written before embeddings existed)."""
    if row["embedding"]:
        try:
            return json.loads(row["embedding"])
        except (ValueError, TypeError):
            pass
    vec = embed(str(row["content"]))
    conn.execute(
        "UPDATE memories SET embedding = ? WHERE id = ?",
        (json.dumps([round(v, 6) for v in vec]), row["id"]),
    )
    return vec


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
    vec = embed(content)
    with get_connection() as conn:
        # Duplicate check: most similar existing memory, any category.
        rows = conn.execute("SELECT * FROM memories WHERE user_id = ?", (current_user_id.get(),)).fetchall()
        best: tuple[float, object] | None = None
        for row in rows:
            other = _backfill_embedding(conn, row)
            score = cosine(vec, other)
            if best is None or score > best[0]:
                best = (score, row)
        if best is not None and best[0] >= settings.memory_duplicate_threshold:
            existing = best[1]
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
            return merged
        cur = conn.execute(
            "INSERT INTO memories (category, content, source, embedding, user_id) VALUES (?, ?, ?, ?, ?)",
            (category, content, source, json.dumps([round(v, 6) for v in vec]), current_user_id.get()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
        created = _row_to_dict(row)
        created["duplicate"] = False
        return created


def list_memories(category: str | None = None, limit: int = 100, q: str | None = None) -> list[dict]:
    """List memories, or semantic-search them when ``q`` is given.

    With ``q``, results are ranked by cosine similarity and only rows
    scoring at least ``MEMORY_SEARCH_THRESHOLD`` are returned, each with
    a ``score`` field. Without ``q``, newest first (old behaviour).
    """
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
    """Semantic search: rank memories by cosine similarity to ``query``."""
    init_db()
    qvec = embed(query)
    if not any(qvec):
        return []
    threshold = settings.memory_search_threshold
    scored: list[tuple[float, dict]] = []
    with get_connection() as conn:
        vis, vp = _visible()
        if category:
            rows = conn.execute(
                f"SELECT * FROM memories WHERE category = ? AND {vis}", (category, *vp)
            ).fetchall()
        else:
            rows = conn.execute(f"SELECT * FROM memories WHERE {vis}", vp).fetchall()
        for row in rows:
            vec = _backfill_embedding(conn, row)
            score = cosine(qvec, vec)
            if score >= threshold:
                d = _row_to_dict(row)
                d["score"] = round(score, 3)
                scored.append((score, d))
        conn.commit()  # persist any backfilled embeddings
    scored.sort(key=lambda t: t[0], reverse=True)
    return [d for _, d in scored[:limit]]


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
                (new_category, new_content, new_source, json.dumps([round(v, 6) for v in vec]), memory_id),
            )
        else:
            conn.execute(
                "UPDATE memories SET category = ?, content = ?, source = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_category, new_content, new_source, memory_id),
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    return _row_to_dict(updated)


def delete_memory(memory_id: int) -> bool:
    init_db()
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ? AND user_id = ?", (memory_id, current_user_id.get()))
        conn.commit()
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
