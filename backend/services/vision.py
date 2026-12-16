"""Photo question: vision via the user's own AI provider key when
selected (OpenAI/Gemini), else honest local info: image size/format
+ OCR text when tesseract is installed. Never pretends to see."""
from __future__ import annotations

import base64
import io
import shutil
import subprocess
import tempfile
from pathlib import Path


def image_info(data: bytes) -> dict:
    info = {"bytes": len(data)}
    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 40_000_000
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        img.verify()
        img = Image.open(io.BytesIO(data))
        info.update({"format": fmt, "width": img.width,
                     "height": img.height, "mode": img.mode})
    except Exception:
        info["format"] = "unknown"
    return info


def ocr_text(data: bytes) -> str:
    if not shutil.which("tesseract"):
        return ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(data)
            path = f.name
        try:
            proc = subprocess.run(["tesseract", path, "stdout", "-l", "eng+urd"],
                                  capture_output=True, text=True, timeout=60)
            return proc.stdout.strip()
        finally:
            Path(path).unlink(missing_ok=True)
    except Exception:
        return ""


def ask_photo(data: bytes, question: str, mime: str = "image/jpeg") -> dict:
    if mime not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
        mime = "image/jpeg"
    question = (question or "What is in this photo?")[:1000]
    info = image_info(data)
    if info.get("format") in (None, "unknown"):
        return {"reply": "That file is not a readable photo. Please send a JPG or PNG photo.",
                "source": "local-info", "info": info, "ocr_text": ""}
    # Vision via user's own provider key, when selected.
    try:
        from services import linked as linked_svc
        provider = linked_svc.selected_provider()
        if provider in ("openai", "gemini"):
            row = linked_svc._provider_row(provider)
            if row:
                from services.security import decrypt_text
                import httpx
                key, model = decrypt_text(row[0]), row[1]
                b64 = base64.b64encode(data).decode()
                if provider == "openai":
                    r = httpx.post(
                        "https://api.openai.com/v1/chat/completions", timeout=120,
                        headers={"Authorization": f"Bearer {key}"},
                        json={"model": model, "messages": [{"role": "user", "content": [
                            {"type": "text", "text": question},
                            {"type": "image_url", "image_url": {
                                "url": f"data:{mime};base64,{b64}"}}]}]})
                    reply = r.json()["choices"][0]["message"]["content"]
                else:
                    r = httpx.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                        params={"key": key}, timeout=120,
                        json={"contents": [{"parts": [
                            {"text": question},
                            {"inline_data": {"mime_type": mime, "data": b64}}]}]})
                    reply = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                if reply:
                    return {"reply": reply, "source": provider, "info": info}
    except Exception:
        pass
    text = ocr_text(data)
    lines = ["## Photo", "",
             f"**Summary:** Image {info.get('width', '?')}x{info.get('height', '?')} "
             f"({info.get('format', 'unknown')}, {info['bytes']} bytes).", ""]
    if text:
        lines += ["## Text in the photo (OCR)", "", text, ""]
    lines.append(
        "**Note:** No vision AI key is selected, so I cannot truly see "
        "the photo yet. Add your OpenAI or Gemini key in Choose your AI, "
        "then ask again — or describe the photo and I will help.")
    return {"reply": "\n".join(lines), "source": "local-ocr" if text else "local-info",
            "info": info, "ocr_text": text}
