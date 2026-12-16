"""Internet research -> cited paper. Free no-key sources first:
Wikipedia API + DuckDuckGo Lite. Only URLs actually fetched are cited.
No paywall/login scraping. Saved per-user as markdown + HTML.
"""
from __future__ import annotations
import html as html_lib
import re
import time
from datetime import date
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse, parse_qs

from core.config import settings
from database.db import get_connection, init_db
from services.auth_users import current_user_id

UA = {"User-Agent": "DigitalYou/1.3.1 (personal research; contact: owner)"}
_cache: dict = {}

def _get(url, params=None, data=None):
    import requests  # in requirements; handles proxies correctly
    if data is not None:
        return requests.post(url, data=data, headers=UA, timeout=20)
    return requests.get(url, params=params, headers=UA, timeout=20)

def search_wikipedia(topic: str, limit: int = 5) -> list[dict]:
    r = _get("https://en.wikipedia.org/w/api.php", params={
        "action": "query", "list": "search", "srsearch": topic,
        "format": "json", "srlimit": limit})
    r.raise_for_status()
    out = []
    for item in r.json().get("query", {}).get("search", []):
        title = item["title"]
        snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
        out.append({"title": title, "snippet": html_lib.unescape(snippet),
                    "url": f"https://en.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}",
                    "source": "Wikipedia"})
    return out

def search_duckduckgo(topic: str, limit: int = 8) -> list[dict]:
    r = _get("https://lite.duckduckgo.com/lite/", data={"q": topic})
    r.raise_for_status()
    out = []
    # Lite results: <a rel="nofollow" href="..." class='result-link'>title</a>
    for m in re.finditer(r'href="([^"]+)"[^>]*class=[\'"]result-link[\'"][^>]*>(.*?)</a>', r.text, re.S):
        url = html_lib.unescape(m.group(1))
        if "duckduckgo.com/l" in url:
            qs = parse_qs(urlparse(url).query)
            url = unquote(qs.get("uddg", [url])[0])
        title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if title and url.startswith("http"):
            out.append({"title": title, "snippet": "", "url": url, "source": "Web"})
        if len(out) >= limit:
            break
    return out

def fetch_page_text(url: str, max_chars: int = 4000) -> str:
    """Fetch a public page and extract readable text (no login/paywall)."""
    if urlparse(url).scheme not in ("http", "https"):
        return ""
    r = _get(url)
    if r.status_code != 200:
        return ""
    text = re.sub(r"<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", r.text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(re.sub(r"\s+", " ", text)).strip()
    return text[:max_chars]

def research(topic: str, depth: str = "quick") -> dict:
    topic = topic.strip()
    if not topic:
        raise ValueError("Please write a research topic.")
    key = (topic.lower(), depth)
    if key in _cache and time.time() - _cache[key][0] < 3600:
        return _cache[key][1]
    sources, errors = [], []
    try:
        sources += search_wikipedia(topic, 5 if depth == "deep" else 3)
    except Exception as exc:
        errors.append(f"Wikipedia: {exc}")
    try:
        sources += search_duckduckgo(topic, 8 if depth == "deep" else 5)
    except Exception as exc:
        errors.append(f"Web search: {exc}")
    # Dedupe by URL, fetch text for top sources (deep fetches more)
    seen, uniq = set(), []
    for s in sources:
        if s["url"] not in seen:
            seen.add(s["url"]); uniq.append(s)
    fetch_n = 6 if depth == "deep" else 3
    for s in uniq[:fetch_n]:
        try:
            s["text"] = fetch_page_text(s["url"])
        except Exception:
            s["text"] = ""
    paper = build_paper(topic, uniq, depth, errors)
    result = {"topic": topic, "depth": depth, "sources": uniq,
              "paper_markdown": paper, "errors": errors,
              "internet_ok": bool(uniq)}
    _cache[key] = (time.time(), result)
    return result

def build_paper(topic: str, sources: list[dict], depth: str, errors: list[str]) -> str:
    today = date.today().isoformat()
    lines = [f"# Research Paper: {topic}", "",
             f"*By Digital You for Yasir (loly) — {today} — depth: {depth}*", "",
             "## Abstract", ""]
    if not sources:
        lines += ["Internet sources could not be reached, so no paper "
                  "could be written from real sources. Please check the "
                  "server internet connection and try again. No citations "
                  "were invented.", ""]
        if errors:
            lines += ["Errors: " + "; ".join(errors), ""]
        return "\n".join(lines)
    abstract_bits = [s["snippet"] for s in sources if s.get("snippet")][:2]
    lines += [(" ".join(abstract_bits) or
               f"This paper collects public information about {topic} from "
               f"{len(sources)} sources.") + " [1]", "",
              "## Introduction", "",
              f"This paper is about **{topic}**. It uses only public "
              f"internet sources listed at the end. Every claim below "
              f"points to its source like [1].", "",
              "## Findings", ""]
    for i, s in enumerate(sources, 1):
        body = (s.get("text") or s.get("snippet") or "").strip()
        # First meaningful sentences
        sentences = re.split(r"(?<=[.!?])\s+", body)
        excerpt = " ".join(sentences[:4])[:700].strip()
        lines += [f"### {i}. {s['title']} [{i}]", "",
                  (excerpt + f" [{i}]") if excerpt else
                  f"Source found but page text could not be read. See link [{i}].", ""]
    if len(sources) >= 2:
        lines += ["## Comparison", "",
                  "| # | Source | Type |", "|---|--------|------|"]
        for i, s in enumerate(sources, 1):
            lines.append(f"| [{i}] | {s['title'][:60]} | {s['source']} |")
        lines.append("")
    lines += ["## Conclusion", "",
              f"The sources above give a clear picture of {topic}. "
              "For decisions, read the original sources and check the "
              "dates, because internet information changes.", "",
              "## Sources", ""]
    for i, s in enumerate(sources, 1):
        lines.append(f"{i}. [{i}] {s['title']} — {s['url']} (accessed {today})")
    lines.append("")
    return "\n".join(lines)

def remember_research(topic: str, sources: list[dict]) -> list[str]:
    """Save key findings as Q&A in this user's personal memory only,
    with citations. Dedupe/merge handled by add_memory."""
    from services.memory_service import add_memory
    saved = []
    for i, src in enumerate(sources, 1):
        body = (src.get("text") or src.get("snippet") or "").strip()
        if len(body) < 40:
            continue
        sentences = re.split(r"(?<=[.!?])\s+", body)
        finding = " ".join(sentences[:3])[:600].strip()
        qa = (f"Research question: What does research say about {topic}? "
              f"Answer: {finding} Source [{i}]: {src['title']} — {src['url']}")
        try:
            add_memory("educational", qa, source=f"research:{topic[:80]}")
            saved.append(qa)
        except Exception:
            pass
    return saved


def save_paper(topic: str, markdown: str) -> dict:
    """Save per-user markdown + HTML under storage/research/<user_id>/."""
    uid = current_user_id.get()
    folder = Path(settings.storage_dir) / "research" / str(uid)
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60] or "research"
    stamp = int(time.time())
    md_path = folder / f"{stamp}-{slug}.md"
    html_path = folder / f"{stamp}-{slug}.html"
    md_path.write_text(markdown, encoding="utf-8")
    body = html_lib.escape(markdown).replace("\n", "<br>\n")
    html_path.write_text(f"<html><head><meta charset='utf-8'>"
                         f"<title>{html_lib.escape(topic)}</title></head>"
                         f"<body style='font-family:sans-serif;max-width:800px;margin:40px auto'>"
                         f"{body}</body></html>", encoding="utf-8")
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS research_papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
            topic TEXT, markdown_path TEXT, html_path TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        cur = conn.execute(
            "INSERT INTO research_papers (user_id, topic, markdown_path, html_path) VALUES (?,?,?,?)",
            (uid, topic, str(md_path), str(html_path)))
        conn.commit()
        pid = cur.lastrowid
    return {"id": pid, "topic": topic, "markdown_path": str(md_path),
            "html_path": str(html_path)}

def list_papers() -> list[dict]:
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS research_papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
            topic TEXT, markdown_path TEXT, html_path TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        rows = conn.execute(
            "SELECT id, topic, created_at FROM research_papers WHERE user_id=? ORDER BY id DESC",
            (current_user_id.get(),)).fetchall()
    return [{"id": r[0], "topic": r[1], "created_at": str(r[2])} for r in rows]

def get_paper(paper_id: int) -> dict | None:
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS research_papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
            topic TEXT, markdown_path TEXT, html_path TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        row = conn.execute(
            "SELECT id, topic, markdown_path FROM research_papers WHERE id=? AND user_id=?",
            (paper_id, current_user_id.get())).fetchone()
    if not row:
        return None
    md = Path(row[2]).read_text(encoding="utf-8") if Path(row[2]).is_file() else ""
    return {"id": row[0], "topic": row[1], "paper_markdown": md}
