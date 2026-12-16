"""Chat attachments: any file, stored per-user, text extracted safely.

Har tarah ki file attach ho sakti hai — store sab hoti hain, parse sirf
safe types hote hain, kuch execute kabhi nahi hota. Executables/scripts
bhi sirf inert file ke tor par store hote hain.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
from pathlib import Path
from xml.etree import ElementTree

MAX_BYTES = 25 * 1024 * 1024
TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log", ".xml", ".html", ".htm",
             ".py", ".js", ".ts", ".dart", ".java", ".c", ".cpp", ".sh",
             ".yaml", ".yml", ".toml", ".ini", ".cfg", ".rsc", ".sql"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}


def _safe_name(name: str) -> str:
    base = Path(name or "file").name  # path traversal guard
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in base)
    return safe.strip(".") or "file"


def _dir(storage_dir: str, user_id: int) -> Path:
    d = Path(storage_dir) / "attachments" / str(int(user_id))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _index_path(storage_dir: str, user_id: int) -> Path:
    return _dir(storage_dir, user_id) / "index.json"


def _load(storage_dir: str, user_id: int) -> list[dict]:
    p = _index_path(storage_dir, user_id)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(storage_dir: str, user_id: int, items: list[dict]) -> None:
    _index_path(storage_dir, user_id).write_text(
        json.dumps(items, ensure_ascii=False), encoding="utf-8")


def _xml_text(raw: bytes) -> str:
    try:
        root = ElementTree.fromstring(raw)
        return " ".join(t.strip() for t in root.itertext() if t and t.strip())
    except Exception:
        return re.sub(r"<[^>]+>", " ", raw.decode("utf-8", "ignore"))


def extract_text(filename: str, raw: bytes) -> tuple[str, str]:
    """Return (text, kind). Never executes anything."""
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXTS:
        return "", "image"
    if ext in TEXT_EXTS:
        return raw.decode("utf-8", "replace")[:20000], "text"
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            text = "\n".join((pg.extract_text() or "") for pg in reader.pages[:50])
            return text[:20000], "pdf"
        except Exception:
            return "", "pdf"
    if ext in (".docx", ".xlsx", ".pptx", ".zip"):
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw))
            names = zf.namelist()
            if ext == ".zip":
                listing = "\n".join(names[:200])
                inner = []
                for n in names[:20]:
                    if Path(n).suffix.lower() in TEXT_EXTS and zf.getinfo(n).file_size < 200000 and len(inner) < 20:
                        inner.append(f"--- {n} ---\n" + zf.read(n).decode("utf-8", "replace")[:4000])
                return (f"ZIP me {len(names)} files:\n{listing}\n" + "\n".join(inner))[:20000], "zip"
            parts = []
            targets = [n for n in names if n.endswith(".xml") and
                       any(k in n for k in ("document", "sharedStrings", "slide", "sheet"))]
            total = 0
            for n in targets[:30]:
                # Zip-bomb guard: never decompress a huge entry.
                if zf.getinfo(n).file_size > 2 * 1024 * 1024:
                    continue
                total += zf.getinfo(n).file_size
                if total > 5 * 1024 * 1024:
                    break
                parts.append(_xml_text(zf.read(n)))
            return " ".join(parts)[:20000], ext.strip(".")
        except Exception:
            return "", ext.strip(".")
    return "", "file"


def save_attachment(storage_dir: str, user_id: int, filename: str,
                    content_type: str, raw: bytes) -> dict:
    if not raw:
        raise ValueError("empty file")
    if len(raw) > MAX_BYTES:
        raise ValueError(f"file too large (max {MAX_BYTES // 1024 // 1024} MB)")
    safe = _safe_name(filename)
    att_id = uuid.uuid4().hex[:16]
    stored = f"{att_id}_{safe}"
    path = _dir(storage_dir, user_id) / stored
    path.write_bytes(raw)
    text, kind = extract_text(safe, raw)
    summary = (text[:500].strip() or
               f"{safe} ({kind}, {len(raw)} bytes) — text extract nahi hua, "
               "file save ho gayi hai.")
    item = {"id": att_id, "filename": safe, "stored_name": stored,
            "content_type": content_type or "application/octet-stream",
            "size_bytes": len(raw), "kind": kind,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "summary": summary, "extracted_chars": len(text),
            "text": text}
    items = _load(storage_dir, user_id)
    items.append(item)
    _save(storage_dir, user_id, items)
    return {k: v for k, v in item.items() if k != "text"}


def list_attachments(storage_dir: str, user_id: int) -> list[dict]:
    return [{k: v for k, v in i.items() if k != "text"}
            for i in _load(storage_dir, user_id)]


def get_attachment(storage_dir: str, user_id: int, att_id: str) -> dict | None:
    for i in _load(storage_dir, user_id):
        if i["id"] == att_id:
            return i
    return None


def delete_attachment(storage_dir: str, user_id: int, att_id: str) -> bool:
    items = _load(storage_dir, user_id)
    keep = [i for i in items if i["id"] != att_id]
    if len(keep) == len(items):
        return False
    for i in items:
        if i["id"] == att_id:
            (_dir(storage_dir, user_id) / i["stored_name"]).unlink(missing_ok=True)
    _save(storage_dir, user_id, keep)
    return True


def attachment_context(storage_dir: str, user_id: int,
                       ids: list[str]) -> str:
    parts = []
    for att_id in ids[:5]:
        item = get_attachment(storage_dir, user_id, att_id)
        if item:
            body = item.get("text") or item["summary"]
            parts.append(f"[Attachment: {item['filename']}]\n{body[:8000]}")
    return "\n\n".join(parts)
