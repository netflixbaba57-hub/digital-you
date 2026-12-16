"""Dictionary: offline Urdu-English seed + WordNet (if installed) +
online free fallback (dictionaryapi.dev, Wiktionary) with DB cache.

Sources/licenses: bundled seed list (own curation), WordNet (open
license, via nltk data), dictionaryapi.dev (free API), Wiktionary
(CC BY-SA). Full commercial dictionaries are copyrighted and huge,
so they are not bundled.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
from urllib.parse import quote

from database.db import get_connection, init_db
from services.dictionary_curated import CURATED

# Bump when ranking/curated data changes: old cached payloads (which may
# hold a wrong first sense) are deleted and never served again.
CACHE_VERSION = 2

_session = None

def _http():
    """Shared keep-alive session for online dictionary calls."""
    global _session
    if _session is None:
        import requests
        _session = requests.Session()
    return _session

# Obscure/technical senses that must never be the first meaning shown
# for an everyday word.
_OBSCURE = ("commodity", "fabric", "mesh", "netting", "group of fish",
            "shoal", "person who computes", "one who computes",
            "archaic", "obsolete", "rare sense", "slang", "heraldry",
            "in law,", "taxonomic", "genus of", "species of")

def rank_meanings(word: str, meanings: list[dict]) -> list[dict]:
    """Rank senses: simple everyday definition first, obscure last."""
    def score(m):
        d = (m.get("definition") or "").lower()
        sc = 0
        if any(k in d for k in _OBSCURE):
            sc -= 100
        if len(d) > 180:
            sc -= 10
        if len(d) < 90:
            sc += 5
        if m.get("part_of_speech") in ("noun", "verb", "adjective"):
            sc += 2
        # Frequency hint from WordNet lemma counts, when present.
        sc += min(int(m.get("frequency") or 0), 20)
        return sc
    return sorted(meanings, key=score, reverse=True)

_SEED: dict | None = None
_SEED_REV: dict | None = None

def _seed():
    global _SEED, _SEED_REV
    if _SEED is None:
        _SEED, _SEED_REV = {}, {}
        for base in (Path(__file__).resolve().parents[2] / "corpus",
                     Path("corpus")):
            f = base / "dictionary-ur-en.jsonl"
            if f.is_file():
                for line in f.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        row = json.loads(line)
                        _SEED[row["english"].lower()] = row["roman_urdu"]
                        _SEED_REV[row["roman_urdu"].lower()] = row["english"]
                break
    return _SEED, _SEED_REV

def _cache_key(lang: str) -> str:
    return f"{lang}:v{CACHE_VERSION}"

def _ensure_cache(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS dictionary_cache (
        word TEXT, lang TEXT, payload TEXT, PRIMARY KEY(word, lang))""")
    # Invalidate pre-v2 rows: they may hold a wrong first sense.
    conn.execute("DELETE FROM dictionary_cache WHERE lang NOT LIKE ?",
                 (f"%:v{CACHE_VERSION}",))

def _cache_get(word: str, lang: str):
    init_db()
    with get_connection() as conn:
        _ensure_cache(conn)
        row = conn.execute("SELECT payload FROM dictionary_cache WHERE word=? AND lang=?",
                           (word, _cache_key(lang))).fetchone()
        conn.commit()
    if not row:
        return None
    payload = json.loads(row[0])
    return payload if payload.get("cache_version") == CACHE_VERSION else None

def _cache_put(word: str, lang: str, payload: dict):
    init_db()
    with get_connection() as conn:
        _ensure_cache(conn)
        conn.execute("INSERT OR REPLACE INTO dictionary_cache VALUES (?,?,?)",
                     (word, _cache_key(lang), json.dumps(payload)))
        conn.commit()

def _wordnet(word: str) -> dict | None:
    try:
        from nltk.corpus import wordnet as wn
        synsets = wn.synsets(word)
    except Exception:
        return None
    if not synsets:
        return None
    meanings, synonyms, antonyms, examples = [], [], [], []
    for s in synsets[:8]:
        freq = sum(l.count() for l in s.lemmas())
        meanings.append({"part_of_speech": s.pos(), "definition": s.definition(),
                         "frequency": freq})
        synonyms += [l.name().replace("_", " ") for l in s.lemmas()]
        antonyms += [a.name().replace("_", " ") for l in s.lemmas() for a in l.antonyms()]
        examples += s.examples()
    meanings = rank_meanings(word, meanings)[:5]
    for m in meanings:
        m.pop("frequency", None)
    return {"meanings": meanings, "synonyms": sorted(set(synonyms))[:10],
            "antonyms": sorted(set(antonyms))[:10], "examples": examples[:3],
            "source": "WordNet (offline)"}

def _online(word: str) -> dict | None:
    headers = {"User-Agent": "DigitalYou/1.3.1 dictionary"}
    try:
        r = _http().get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(word, safe='')}",
                         headers=headers, timeout=15)
        if r.status_code == 200:
            data = r.json()[0]
            meanings, synonyms, antonyms, examples = [], [], [], []
            for m in data.get("meanings", []):
                for d in m.get("definitions", [])[:3]:
                    meanings.append({"part_of_speech": m.get("partOfSpeech", ""),
                                     "definition": d.get("definition", "")})
                    if d.get("example"):
                        examples.append(d["example"])
                synonyms += m.get("synonyms", [])
                antonyms += m.get("antonyms", [])
            if meanings:
                return {"meanings": rank_meanings(word, meanings), "synonyms": sorted(set(synonyms))[:10],
                        "antonyms": sorted(set(antonyms))[:10],
                        "examples": examples[:3], "source": "dictionaryapi.dev (online)"}
    except Exception:
        pass
    try:
        r = _http().get(
            f"https://en.wiktionary.org/api/rest_v1/page/definition/{quote(word, safe='')}",
            headers=headers, timeout=15)
        if r.status_code == 200:
            meanings = []
            for lang_entries in r.json().values():
                for e in lang_entries[:3]:
                    for d in e.get("definitions", [])[:2]:
                        text = re.sub(r"<[^>]+>", "", d.get("definition", ""))
                        if text:
                            meanings.append({"part_of_speech": e.get("partOfSpeech", ""),
                                             "definition": text})
            if meanings:
                return {"meanings": rank_meanings(word, meanings), "synonyms": [], "antonyms": [],
                        "examples": [], "source": "Wiktionary (online, CC BY-SA)"}
    except Exception:
        pass
    return None

def lookup(word: str, lang: str = "en") -> dict:
    """Order: curated common words > offline Urdu seed > online
    (sense-ranked) > WordNet (sense-ranked)."""
    if lang not in ("en", "ur"):
        raise ValueError("lang must be en or ur")
    word = word.strip().lower().strip("?.!")
    if len(word) > 60:
        raise ValueError("Please write one word.")
    if not word:
        raise ValueError("Please write a word.")
    cached = _cache_get(word, lang)
    if cached:
        return {**cached, "cached": True}
    seed, rev = _seed()
    urdu = seed.get(word)
    english = rev.get(word)
    if word in CURATED:
        pos, definition, curated_urdu = CURATED[word]
        result = {"meanings": [{"part_of_speech": pos, "definition": definition}],
                  "synonyms": [], "antonyms": [], "examples": [],
                  "source": "Digital You common-words dictionary"}
        urdu = curated_urdu
    elif urdu or english:
        meaning = urdu or english
        result = {"meanings": [{"part_of_speech": "",
                                 "definition": f"{'Urdu' if urdu else 'English'} meaning: {meaning}"}],
                  "synonyms": [], "antonyms": [], "examples": [],
                  "source": "Offline Urdu-English list"}
    else:
        result = _online(word) or _wordnet(word)
    if result is None:
        result = {"meanings": [], "synonyms": [], "antonyms": [], "examples": [],
                  "source": "not found",
                  "note": "Word not found offline or online. Check spelling or internet."}
    out = {"word": word, "urdu_meaning": urdu, "english_meaning": english,
           "cache_version": CACHE_VERSION, **result}
    if result.get("meanings") or urdu or english:
        _cache_put(word, lang, out)
    return out

def format_answer(entry: dict) -> str:
    lines = [f"## {entry['word']}"]
    summary = (entry["meanings"][0]["definition"] if entry.get("meanings")
               else entry.get("urdu_meaning") or entry.get("english_meaning") or "")
    if summary:
        lines += ["", f"**Summary:** {summary}"]
    if entry.get("urdu_meaning") or entry.get("english_meaning"):
        lines += ["", "## Meaning"]
        if entry.get("urdu_meaning"):
            lines.append(f"- **Urdu:** {entry['urdu_meaning']}")
        if entry.get("english_meaning"):
            lines.append(f"- **English:** {entry['english_meaning']}")
    if entry.get("meanings"):
        lines += ["", "## Definitions"]
        for m in entry["meanings"][:4]:
            lines.append(f"- _({m['part_of_speech']})_ {m['definition']}")
    if entry.get("examples"):
        lines += ["", f"**Example:** {entry['examples'][0]}"]
    if entry.get("synonyms"):
        lines.append(f"**Synonyms:** {', '.join(entry['synonyms'][:6])}")
    if entry.get("antonyms"):
        lines.append(f"**Antonyms:** {', '.join(entry['antonyms'][:6])}")
    lines += ["", f"_Source: {entry.get('source', '')}_"]
    if entry.get("note"):
        lines.append(entry["note"])
    return "\n".join(lines)
