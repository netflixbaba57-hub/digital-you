"""Document maker: letter / invoice / quotation / report from chat.
Saves markdown + a simple real PDF (hand-written, no extra package),
per user, ready to share/download from the app."""
from __future__ import annotations

import re
import textwrap
from datetime import date
from pathlib import Path

from core.config import settings
from database.db import get_connection, init_db
from services.auth_users import current_user_id

KINDS = ("letter", "invoice", "quotation", "report")


def _sender() -> str:
    try:
        from services.auth_users import username_for
        return (username_for(current_user_id.get()) or "Yasir").capitalize()
    except Exception:
        return "Yasir"


def _doc_dir() -> Path:
    d = Path(settings.storage_dir) / "generated_docs" / str(current_user_id.get())
    d.mkdir(parents=True, exist_ok=True)
    return d


def _items(details: str) -> list[tuple[str, float]]:
    """Parse 'item 1000, item2 2500' style lines from details."""
    out = []
    for part in re.split(r"[;\n]", details):
        m = re.match(r"\s*(.+?)\s*(?:rs\.?|pkr)?\s*([\d,]+(?:\.\d+)?)\s*$",
                     part.strip(), re.I)
        if m and len(m.group(1)) > 1:
            out.append((m.group(1).strip(" -"), float(m.group(2).replace(",", ""))))
    return out


def build_markdown(kind: str, title: str, details: str) -> str:
    today = date.today().strftime("%d %B %Y")
    if kind in ("invoice", "quotation"):
        items = _items(details)
        lines = [f"# {kind.title()}", "", f"**Date:** {today}",
                 f"**For:** {title}", ""]
        if items:
            lines += ["| Item | Amount (PKR) |", "|---|---:|"]
            lines += [f"| {n} | {a:,.0f} |" for n, a in items]
            lines += [f"| **Total** | **{sum(a for _, a in items):,.0f}** |", ""]
        else:
            lines += [details, ""]
        lines += ["Thank you for your business.",
                  "" if kind == "invoice" else "This quotation is valid for 7 days."]
        return "\n".join(lines)
    if kind == "letter":
        return (f"# {title}\n\n**Date:** {today}\n\nDear Sir/Madam,\n\n"
                f"{details}\n\nThank you for your time and support.\n\n"
                f"Yours faithfully,\n{_sender()}")
    return (f"# {title}\n\n**Date:** {today}\n\n## Summary\n\n{details}\n\n"
            "## Details\n\n- See summary above.\n\n"
            f"## Conclusion\n\nPrepared by Digital You for {_sender()}.")


def _pdf_bytes(title: str, markdown: str) -> bytes:
    """Minimal valid PDF with wrapped text lines (Helvetica)."""
    plain = re.sub(r"[#*|>`]", " ", markdown)
    lines: list[str] = []
    for raw in plain.splitlines():
        lines += textwrap.wrap(raw.strip(), 92) or [""]
    pages = [lines[i:i + 46] for i in range(0, max(len(lines), 1), 46)]
    objs: list[bytes] = []
    def obj(body: bytes) -> int:
        objs.append(body)
        return len(objs)
    font = obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []
    content_ids = []
    for page in pages:
        stream = ["BT /F1 11 Tf 48 790 Td 14 TL"]
        for line in page:
            esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            esc = esc.encode("latin-1", "replace").decode("latin-1")
            stream.append(f"({esc}) Tj T*")
        stream.append("ET")
        data = "\n".join(stream).encode("latin-1", "replace")
        content_ids.append(obj(b"<< /Length %d >>\nstream\n%s\nendstream"
                               % (len(data), data)))
    pages_id_placeholder = len(objs) + len(pages) + 1
    for cid in content_ids:
        page_ids.append(obj(
            f"<< /Type /Page /Parent {pages_id_placeholder} 0 R "
            f"/MediaBox [0 0 595 842] /Contents {cid} 0 R "
            f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode()))
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    pages_id = obj(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode())
    catalog = obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF").encode()
    return bytes(out)


def create_document(kind: str, title: str, details: str) -> dict:
    kind = kind.lower() if kind.lower() in KINDS else "report"
    title = (title or kind.title()).strip()[:120]
    md = build_markdown(kind, title, details.strip())
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO documents (title, filename, content, user_id)"
            " VALUES (?, ?, ?, ?)",
            (title, f"{kind}.md", md, current_user_id.get()))
        conn.commit()
        doc_id = cur.lastrowid
    pdf_path = _doc_dir() / f"{doc_id}-{kind}.pdf"
    pdf_path.write_bytes(_pdf_bytes(title, md))
    md_path = _doc_dir() / f"{doc_id}-{kind}.md"
    md_path.write_text(md, encoding="utf-8")
    return {"id": doc_id, "kind": kind, "title": title, "markdown": md,
            "pdf_path": str(pdf_path), "md_path": str(md_path)}


def document_file(doc_id: int, fmt: str = "pdf") -> Path | None:
    for path in _doc_dir().glob(f"{doc_id}-*.{fmt}"):
        return path
    return None
