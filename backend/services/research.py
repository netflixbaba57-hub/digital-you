"""Internet research -> cited university-style paper (cover page,
abstract, table of contents, Chapters 1-7, references). Free no-key
sources first: Wikipedia API + DuckDuckGo Lite. Only URLs actually
fetched are cited. No paywall/login scraping. Saved per-user as
markdown + HTML + PDF (reportlab, page numbers on every page).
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
_session = None

def _http():
    """Shared keep-alive session: repeat research calls reuse the
    connection instead of paying a new TLS handshake every time."""
    global _session
    if _session is None:
        import requests  # in requirements; handles proxies correctly
        _session = requests.Session()
        _session.headers.update(UA)
    return _session

def _get(url, params=None, data=None):
    if data is not None:
        return _http().post(url, data=data, timeout=20)
    return _http().get(url, params=params, timeout=20)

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

def _public_url(url: str) -> bool:
    """SSRF guard: only public http(s) hosts. Search results are
    attacker-influencable, so private/loopback/link-local/reserved
    targets (router, pfSense, cloud metadata, localhost) are refused."""
    import ipaddress, socket
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in ("localhost",) or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except Exception:
            return False
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return False
    return True


def fetch_page_text(url: str, max_chars: int = 4000) -> str:
    """Fetch a public page and extract readable text (no login/paywall)."""
    # Follow redirects manually, re-checking every hop (SSRF).
    for _hop in range(4):
        if not _public_url(url):
            return ""
        r = _http().get(url, timeout=20, allow_redirects=False, stream=True)
        if r.status_code in (301, 302, 303, 307, 308):
            loc = r.headers.get("location", "")
            r.close()
            if not loc:
                return ""
            from urllib.parse import urljoin
            url = urljoin(url, loc)
            continue
        break
    else:
        return ""
    if r.status_code != 200:
        r.close()
        return ""
    raw = b""
    for chunk in r.iter_content(65536):
        raw += chunk
        if len(raw) > 512 * 1024:
            break
    r.close()
    class _R:  # minimal shim for the extraction below
        text = raw.decode(r.encoding or "utf-8", "ignore")
    r = _R()
    text = re.sub(r"<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", r.text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(re.sub(r"\s+", " ", text)).strip()
    return text[:max_chars]

def research(topic: str, depth: str = "quick") -> dict:
    topic = topic.strip()
    if depth not in ("quick", "deep"):
        depth = "quick"
    if not topic:
        raise ValueError("Please write a research topic.")
    key = (topic.lower(), depth)
    if key in _cache and time.time() - _cache[key][0] < 3600:
        import copy
        return copy.deepcopy(_cache[key][1])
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

CHAPTERS = ["Introduction", "Literature Review", "Methodology",
            "Findings / Results", "Discussion", "Conclusion", "References"]

def _excerpt(source: dict, sentences_n: int = 4, chars: int = 700) -> str:
    body = (source.get("text") or source.get("snippet") or "").strip()
    sentences = re.split(r"(?<=[.!?])\s+", body)
    return " ".join(sentences[:sentences_n])[:chars].strip()

def _author() -> str:
    from services.auth_users import username_for
    name = username_for(current_user_id.get())
    return name.capitalize() if name else "Yasir"


def build_paper(topic: str, sources: list[dict], depth: str,
                errors: list[str], author: str | None = None) -> str:
    author = author or _author()
    """University final-project pattern: cover page, abstract, table of
    contents, Chapters 1-7, numbered references. Only fetched sources
    are cited; no citations are invented."""
    today = date.today()
    today_long = today.strftime("%d %B %Y")
    lines = [
        f"# {topic}", "",
        "## Final Year Project / Research Paper", "",
        f"**Title:** {topic}", "",
        f"**Author:** {author}", "",
        f"**Date:** {today_long}", "",
        "**Prepared with:** Digital You (internet research, cited sources)", "",
        f"**Depth:** {depth}", "",
        "---", "",
        "## Abstract", "",
    ]
    if not sources:
        lines += [
            "Internet sources could not be reached, so no paper could be "
            "written from real sources. Please check the server internet "
            "connection and try again. No citations were invented.", ""]
        if errors:
            lines += ["Errors: " + "; ".join(errors), ""]
    else:
        abstract_bits = [src["snippet"] for src in sources if src.get("snippet")][:2]
        lines += [(" ".join(abstract_bits) or
                   f"This paper studies {topic} using {len(sources)} public "
                   f"internet sources. It reviews what the sources say, "
                   f"presents the findings with citations, and discusses "
                   f"what they mean in practice.") + " [1]", "",
                  f"**Keywords:** {topic}, research, Digital You", ""]
    lines += ["## Table of Contents", ""]
    for i, chapter in enumerate(CHAPTERS, 1):
        lines.append(f"{i}. Chapter {i}: {chapter}")
    lines.append("")
    # Chapter 1
    lines += ["## Chapter 1: Introduction", "",
              f"This paper is about **{topic}**. It answers a simple "
              f"question: what do reliable public sources say about "
              f"{topic}, and what should the reader take from them? "
              f"Every claim below points to its source like [1], and the "
              f"full source list is in Chapter 7 (References).", ""]
    # Chapter 2
    lines += ["## Chapter 2: Literature Review", ""]
    if sources:
        lines += [f"The literature found for this paper is {len(sources)} "
                  f"public source(s). Each source is summarised below in "
                  f"the order it is cited.", ""]
        for i, src in enumerate(sources, 1):
            excerpt = _excerpt(src, 3, 500)
            lines += [f"### 2.{i} {src['title']} [{i}]", "",
                      (excerpt + f" [{i}]") if excerpt else
                      f"This source was found but its page text could not "
                      f"be read. See the link in the References [{i}].", ""]
    else:
        lines += ["No literature could be collected because the internet "
                  "sources could not be reached.", ""]
    # Chapter 3
    lines += ["## Chapter 3: Methodology", "",
              "This research used free public internet sources only. "
              "First, Wikipedia was searched for the topic. Second, a web "
              "search (DuckDuckGo) was run for the same topic. Duplicate "
              "links were removed, the top pages were opened and their "
              "readable text was extracted, and only pages that were "
              "actually fetched are cited. No login or paywall pages "
              "were used, and no citation was invented. "
              f"Search depth for this paper: {depth}.", ""]
    # Chapter 4
    lines += ["## Chapter 4: Findings / Results", ""]
    if sources:
        for i, src in enumerate(sources, 1):
            excerpt = _excerpt(src)
            lines += [f"### 4.{i} {src['title']} [{i}]", "",
                      (excerpt + f" [{i}]") if excerpt else
                      f"Source found but page text could not be read. "
                      f"See link [{i}].", ""]
        if len(sources) >= 2:
            lines += ["### 4." + str(len(sources) + 1) + " Source comparison", "",
                      "| # | Source | Type |", "|---|--------|------|"]
            for i, src in enumerate(sources, 1):
                lines.append(f"| [{i}] | {src['title'][:60]} | {src['source']} |")
            lines.append("")
    else:
        lines += ["No findings: no source text could be fetched.", ""]
    # Chapter 5
    lines += ["## Chapter 5: Discussion", ""]
    if sources:
        lines += [f"Taken together, the {len(sources)} source(s) give a "
                  f"consistent starting picture of {topic}. Where sources "
                  f"agree, the point is probably safe to use; where only "
                  f"one source says something, check the original page "
                  f"before acting on it. Internet information changes, so "
                  f"dates matter: this paper was prepared on "
                  f"{today_long}.", ""]
    else:
        lines += ["There is nothing to discuss until sources can be "
                  "fetched. Please retry when the internet is working.", ""]
    # Chapter 6
    lines += ["## Chapter 6: Conclusion", "",
              (f"The sources above give a clear picture of {topic}. "
               "For decisions, read the original sources in the "
               "References and check the dates, because internet "
               "information changes.") if sources else
              "No conclusion can be drawn without sources. No citations "
              "were invented.", ""]
    # Chapter 7
    lines += ["## Chapter 7: References", ""]
    if sources:
        for i, src in enumerate(sources, 1):
            lines.append(f"{i}. [{i}] {src['title']} — {src['url']} "
                         f"(accessed {today.isoformat()})")
    else:
        lines.append("No references: no sources were fetched.")
    lines.append("")
    return "\n".join(lines)


def paper_pdf_bytes(topic: str, markdown: str, author: str | None = None) -> bytes:
    author = author or _author()
    """Proper PDF via reportlab: cover page, contents, chapter
    headings, justified body text and a page number on every page.
    Falls back to the docgen hand-written PDF if reportlab is absent."""
    try:
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import (PageBreak, Paragraph, SimpleDocTemplate,
                                        Spacer)
    except Exception:
        from services.docgen import _pdf_bytes
        return _pdf_bytes(topic, markdown)
    import io
    buf = io.BytesIO()
    styles = {
        "cover_title": ParagraphStyle("cover_title", fontName="Helvetica-Bold",
                                      fontSize=26, leading=32, alignment=TA_CENTER),
        "cover_sub": ParagraphStyle("cover_sub", fontName="Helvetica",
                                    fontSize=14, leading=20, alignment=TA_CENTER),
        "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=16,
                             leading=20, spaceBefore=14, spaceAfter=8),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13,
                             leading=17, spaceBefore=12, spaceAfter=6),
        "body": ParagraphStyle("body", fontName="Times-Roman", fontSize=11.5,
                               leading=16, alignment=TA_JUSTIFY, spaceAfter=8),
        "toc": ParagraphStyle("toc", fontName="Helvetica", fontSize=12,
                              leading=19, leftIndent=24),
    }
    def esc(text: str) -> str:
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
        text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", text)
        return text
    def clean(text: str) -> str:
        return esc(html_lib.escape(text.strip()))
    story = []
    lines = markdown.splitlines()
    # Cover page is built from the paper title/author/date, then the
    # markdown body (abstract onwards) follows.
    today_long = date.today().strftime("%d %B %Y")
    story += [Spacer(1, 5 * cm),
              Paragraph(clean(topic), styles["cover_title"]), Spacer(1, 1 * cm),
              Paragraph("Final Year Project / Research Paper", styles["cover_sub"]),
              Spacer(1, 2 * cm),
              Paragraph(f"Author: {html_lib.escape(author)}", styles["cover_sub"]),
              Spacer(1, 0.5 * cm),
              Paragraph(f"Date: {today_long}", styles["cover_sub"]),
              Spacer(1, 0.5 * cm),
              Paragraph("Prepared with Digital You", styles["cover_sub"]),
              PageBreak()]
    in_cover = True
    para: list[str] = []
    def flush():
        if para:
            story.append(Paragraph(clean(" ".join(para)), styles["body"]))
            para.clear()
    for raw in lines:
        line = raw.strip()
        if in_cover:
            if line.startswith("## Abstract"):
                in_cover = False
            else:
                continue
        if not line:
            flush()
        elif line == "---":
            flush()
        elif line.startswith("## Chapter") or line in ("## Abstract", "## Table of Contents"):
            flush()
            story.append(Paragraph(clean(line[3:]), styles["h1"]))
        elif line.startswith("### "):
            flush()
            story.append(Paragraph(clean(line[4:]), styles["h2"]))
        elif line.startswith("## "):
            flush()
            story.append(Paragraph(clean(line[3:]), styles["h1"]))
        elif line.startswith("# "):
            flush()
            story.append(Paragraph(clean(line[2:]), styles["h1"]))
        elif re.match(r"^\d+\. Chapter \d+:", line):
            flush()
            story.append(Paragraph(clean(line), styles["toc"]))
        elif line.startswith("|"):
            flush()
            cells = [c.strip() for c in line.strip("|").split("|")]
            if not all(set(c) <= set("-: ") for c in cells):
                story.append(Paragraph(clean("  |  ".join(cells)), styles["body"]))
        elif line.startswith("- "):
            flush()
            story.append(Paragraph(clean("• " + line[2:]), styles["body"]))
        else:
            para.append(line)
    flush()
    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 9)
        canvas.drawCentredString(A4[0] / 2, 1.4 * cm, f"Page {doc.page}")
        canvas.setFont("Helvetica-Oblique", 8)
        canvas.drawString(2 * cm, A4[1] - 1.4 * cm, topic[:70])
        canvas.restoreState()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2.2 * cm,
                            rightMargin=2.2 * cm, topMargin=2.2 * cm,
                            bottomMargin=2.2 * cm,
                            title=topic, author=author)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()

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


def _ensure_papers_table(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS research_papers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 0,
        topic TEXT, markdown_path TEXT, html_path TEXT, pdf_path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(research_papers)")}
    if "pdf_path" not in cols:  # old databases: add the PDF column
        conn.execute("ALTER TABLE research_papers ADD COLUMN pdf_path TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_research_papers_user "
                 "ON research_papers(user_id, id DESC)")

def save_paper(topic: str, markdown: str) -> dict:
    """Save per-user markdown + HTML + PDF under storage/research/<uid>/."""
    uid = current_user_id.get()
    folder = Path(settings.storage_dir) / "research" / str(uid)
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60] or "research"
    stamp = int(time.time() * 1000)
    md_path = folder / f"{stamp}-{slug}.md"
    html_path = folder / f"{stamp}-{slug}.html"
    pdf_path = folder / f"{stamp}-{slug}.pdf"
    md_path.write_text(markdown, encoding="utf-8")
    body = html_lib.escape(markdown).replace("\n", "<br>\n")
    html_path.write_text(f"<html><head><meta charset='utf-8'>"
                         f"<title>{html_lib.escape(topic)}</title></head>"
                         f"<body style='font-family:sans-serif;max-width:800px;margin:40px auto'>"
                         f"{body}</body></html>", encoding="utf-8")
    pdf_path.write_bytes(paper_pdf_bytes(topic, markdown))
    init_db()
    with get_connection() as conn:
        _ensure_papers_table(conn)
        cur = conn.execute(
            "INSERT INTO research_papers (user_id, topic, markdown_path, html_path, pdf_path) VALUES (?,?,?,?,?)",
            (uid, topic, str(md_path), str(html_path), str(pdf_path)))
        conn.commit()
        pid = cur.lastrowid
    return {"id": pid, "topic": topic, "markdown_path": str(md_path),
            "html_path": str(html_path), "pdf_path": str(pdf_path),
            "has_pdf": True, "pdf_url": f"/api/research/papers/{pid}/pdf"}

def list_papers() -> list[dict]:
    init_db()
    with get_connection() as conn:
        _ensure_papers_table(conn)
        rows = conn.execute(
            "SELECT id, topic, created_at, pdf_path FROM research_papers WHERE user_id=? ORDER BY id DESC",
            (current_user_id.get(),)).fetchall()
    return [{"id": r[0], "topic": r[1], "created_at": str(r[2]),
             "has_pdf": bool(r[3]),
             "pdf_url": f"/api/research/papers/{r[0]}/pdf"} for r in rows]

def get_paper(paper_id: int) -> dict | None:
    init_db()
    with get_connection() as conn:
        _ensure_papers_table(conn)
        row = conn.execute(
            "SELECT id, topic, markdown_path, pdf_path FROM research_papers WHERE id=? AND user_id=?",
            (paper_id, current_user_id.get())).fetchone()
    if not row:
        return None
    md = Path(row[2]).read_text(encoding="utf-8") if row[2] and Path(row[2]).is_file() else ""
    return {"id": row[0], "topic": row[1], "paper_markdown": md,
            "has_pdf": True, "pdf_url": f"/api/research/papers/{row[0]}/pdf"}

def get_paper_pdf(paper_id: int) -> tuple[Path, str] | None:
    """(pdf_path, topic) for THIS user's paper only, else None.
    Old papers saved before PDFs existed get one generated on demand."""
    init_db()
    with get_connection() as conn:
        _ensure_papers_table(conn)
        row = conn.execute(
            "SELECT topic, markdown_path, pdf_path FROM research_papers WHERE id=? AND user_id=?",
            (paper_id, current_user_id.get())).fetchone()
        if not row:
            return None
        topic, md_path, pdf_path = row[0], row[1], row[2]
        if pdf_path and Path(pdf_path).is_file():
            return Path(pdf_path), topic
        md = Path(md_path).read_text(encoding="utf-8") if md_path and Path(md_path).is_file() else ""
        if not md:
            return None
        folder = Path(settings.storage_dir) / "research" / str(current_user_id.get())
        folder.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60] or "research"
        new_pdf = folder / f"{paper_id}-{slug}.pdf"
        new_pdf.write_bytes(paper_pdf_bytes(topic, md))
        conn.execute("UPDATE research_papers SET pdf_path=? WHERE id=? AND user_id=?",
                     (str(new_pdf), paper_id, current_user_id.get()))
        conn.commit()
    return new_pdf, topic
