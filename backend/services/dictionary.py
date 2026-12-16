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

from database.db import get_connection, init_db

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

def _cache_get(word: str, lang: str):
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS dictionary_cache (
            word TEXT, lang TEXT, payload TEXT, PRIMARY KEY(word, lang))""")
        row = conn.execute("SELECT payload FROM dictionary_cache WHERE word=? AND lang=?",
                           (word, lang)).fetchone()
    return json.loads(row[0]) if row else None

def _cache_put(word: str, lang: str, payload: dict):
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS dictionary_cache (
            word TEXT, lang TEXT, payload TEXT, PRIMARY KEY(word, lang))""")
        conn.execute("INSERT OR REPLACE INTO dictionary_cache VALUES (?,?,?)",
                     (word, lang, json.dumps(payload)))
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
    for s in synsets[:5]:
        meanings.append({"part_of_speech": s.pos(), "definition": s.definition()})
        synonyms += [l.name().replace("_", " ") for l in s.lemmas()]
        antonyms += [a.name().replace("_", " ") for l in s.lemmas() for a in l.antonyms()]
        examples += s.examples()
    return {"meanings": meanings, "synonyms": sorted(set(synonyms))[:10],
            "antonyms": sorted(set(antonyms))[:10], "examples": examples[:3],
            "source": "WordNet (offline)"}

def _online(word: str) -> dict | None:
    import requests
    headers = {"User-Agent": "DigitalYou/1.3.1 dictionary"}
    try:
        r = requests.get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{word}",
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
                return {"meanings": meanings, "synonyms": sorted(set(synonyms))[:10],
                        "antonyms": sorted(set(antonyms))[:10],
                        "examples": examples[:3], "source": "dictionaryapi.dev (online)"}
    except Exception:
        pass
    try:
        r = requests.get(
            f"https://en.wiktionary.org/api/rest_v1/page/definition/{word}",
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
                return {"meanings": meanings, "synonyms": [], "antonyms": [],
                        "examples": [], "source": "Wiktionary (online, CC BY-SA)"}
    except Exception:
        pass
    return None

def lookup(word: str, lang: str = "en") -> dict:
    word = word.strip().lower().strip("?.!")
    if not word:
        raise ValueError("Please write a word.")
    cached = _cache_get(word, lang)
    if cached:
        return {**cached, "cached": True}
    seed, rev = _seed()
    urdu = seed.get(word)
    english = rev.get(word)
    result = _wordnet(word) or _online(word)
    if result is None and (urdu or english):
        result = {"meanings": [], "synonyms": [], "antonyms": [],
                  "examples": [], "source": "Offline Urdu-English list"}
    if result is None:
        result = {"meanings": [], "synonyms": [], "antonyms": [], "examples": [],
                  "source": "not found",
                  "note": "Word not found offline or online. Check spelling or internet."}
    out = {"word": word, "urdu_meaning": urdu, "english_meaning": english, **result}
    if result.get("meanings") or urdu or english:
        _cache_put(word, lang, out)
    return out

def format_answer(entry: dict) -> str:
    lines = [f"## {entry['word']}"]
    summary = entry.get("urdu_meaning") or entry.get("english_meaning") or (
        entry["meanings"][0]["definition"] if entry.get("meanings") else "")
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
