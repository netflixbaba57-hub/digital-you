"""Local image + flowchart generation for chat.

Honest scope: this draws real PNG images locally with Pillow — flowcharts,
diagrams and poster/infographic style images from the user's words. It is
NOT a photorealistic diffusion model (that needs a GPU / large model and
is not bundled). No cloud API, no key, works offline on the backend PC.

Chat triggers (Roman Urdu + English):
  "flowchart banao: Start -> Check -> Done"
  "image banao: hospital ka poster"
  "diagram bana do: pfSense -> MikroTik -> Users"
"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import textwrap

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover - Pillow is in requirements.txt
    Image = ImageDraw = ImageFont = None

FLOW_WORDS = ("flowchart", "flow chart", "diagram", "chart banao", "chart bana")
IMAGE_WORDS = (
    "image banao", "image bana", "tasveer banao", "tasveer bana",
    "poster banao", "poster bana", "photo banao", "picture banao",
    "generate image", "make an image", "draw ",
)


def image_available() -> bool:
    return Image is not None


def detect_image_request(message: str) -> str | None:
    """Return 'flowchart', 'image', or None for a chat message."""
    low = message.lower()
    if any(w in low for w in FLOW_WORDS):
        return "flowchart"
    if any(w in low for w in IMAGE_WORDS):
        return "image"
    return None


def _clean_prompt(message: str) -> str:
    text = message.strip()
    # Drop the command part before ':' when present.
    if ":" in text:
        head, tail = text.split(":", 1)
        if any(w in head.lower() for w in FLOW_WORDS + IMAGE_WORDS + ("banao", "bana")):
            text = tail.strip()
    for phrase in (
        "flowchart banao", "flow chart banao", "diagram banao", "diagram bana do",
        "image banao", "image bana do", "tasveer banao", "poster banao",
        "poster bana do", "photo banao", "picture banao", "generate image",
        "make an image", "bana do", "banao",
    ):
        text = re.sub(re.escape(phrase), "", text, flags=re.IGNORECASE).strip(" :-")
    return text or message.strip()


def parse_steps(prompt: str) -> list[str]:
    parts = re.split(r"->|→|\n|;|\bphir\b|\bthen\b", prompt, flags=re.IGNORECASE)
    steps = [re.sub(r"^\s*\d+[\).\s]*", "", p).strip(" .") for p in parts]
    steps = [s for s in steps if s]
    if len(steps) < 2:
        # Fall back to comma / 'aur' separated pieces, else one box.
        parts = re.split(r",|\baur\b", prompt, flags=re.IGNORECASE)
        steps = [p.strip(" .") for p in parts if p.strip(" .")]
    return steps[:12] or [prompt]


def _font(size: int):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _wrap(draw, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        words, cur = para.split(), ""
        for word in words:
            trial = f"{cur} {word}".strip()
            if draw.textlength(trial, font=font) <= max_width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
    return lines or [text]


def generate_flowchart_png(prompt: str, title: str = "Flowchart") -> bytes:
    steps = parse_steps(prompt)
    width, box_w = 900, 640
    font, title_font = _font(30), _font(40)
    probe = Image.new("RGB", (width, 100), "white")
    d = ImageDraw.Draw(probe)
    wrapped = [_wrap(d, s, font, box_w - 60) for s in steps]
    box_h = [max(84, 44 + 38 * len(w)) for w in wrapped]
    height = 130 + sum(box_h) + 74 * (len(steps) - 1) + 60
    img = Image.new("RGB", (width, height), (248, 250, 252))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, width, 104], fill=(30, 64, 175))
    draw.text((width // 2, 52), title, font=title_font, fill="white", anchor="mm")
    colors = [(219, 234, 254), (220, 252, 231), (254, 249, 195),
              (252, 231, 243), (237, 233, 254), (255, 237, 213)]
    x0 = (width - box_w) // 2
    y = 130
    for i, (lines, h) in enumerate(zip(wrapped, box_h)):
        draw.rounded_rectangle([x0, y, x0 + box_w, y + h], radius=22,
                               fill=colors[i % len(colors)], outline=(30, 64, 175), width=3)
        ty = y + h // 2 - (len(lines) - 1) * 19
        for line in lines:
            draw.text((width // 2, ty), line, font=font, fill=(17, 24, 39), anchor="mm")
            ty += 38
        if i < len(steps) - 1:
            ay = y + h
            draw.line([width // 2, ay, width // 2, ay + 58], fill=(30, 64, 175), width=5)
            draw.polygon([(width // 2 - 14, ay + 44), (width // 2 + 14, ay + 44),
                          (width // 2, ay + 70)], fill=(30, 64, 175))
        y += h + 74
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_poster_png(prompt: str) -> bytes:
    width, height = 1080, 1080
    seed = int(hashlib.sha256(prompt.encode()).hexdigest()[:8], 16)
    palettes = [((30, 64, 175), (14, 165, 233)), ((21, 128, 61), (74, 222, 128)),
                ((147, 51, 234), (236, 72, 153)), ((194, 65, 12), (251, 191, 36)),
                ((15, 118, 110), (45, 212, 191))]
    top, bottom = palettes[seed % len(palettes)]
    img = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(img, "RGBA")
    for yy in range(height):
        ratio = yy / height
        draw.line([0, yy, width, yy], fill=tuple(
            int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3)))
    for i in range(14):
        cx = (seed >> (i % 16)) % width
        cy = (seed * (i + 7)) % height
        r = 40 + (seed >> (i % 12)) % 130
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 28))
    title_font, body_font = _font(64), _font(38)
    words = prompt.split()
    title = " ".join(words[:6]) or "Digital You"
    body = prompt
    y = 300
    for line in _wrap(draw, title, title_font, width - 180):
        draw.text((width // 2, y), line, font=title_font, fill="white", anchor="mm")
        y += 78
    y += 40
    for line in _wrap(draw, body, body_font, width - 220)[:8]:
        draw.text((width // 2, y), line, font=body_font, fill=(255, 255, 255), anchor="mm")
        y += 52
    draw.text((width // 2, height - 70), "Digital You • local image",
              font=_font(30), fill=(255, 255, 255), anchor="mm")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_image(message: str, kind: str | None = None) -> dict:
    """Generate an image for a chat message. Returns base64 PNG payload."""
    if not image_available():
        return {"ok": False, "error": "Pillow is not installed on the backend. "
                "Install it with: pip install Pillow and restart the backend."}
    kind = kind or detect_image_request(message) or "image"
    prompt = _clean_prompt(message)
    if kind == "flowchart":
        png = generate_flowchart_png(prompt)
        steps = parse_steps(prompt)
        reply = ("Flowchart bana diya hai: " + " -> ".join(steps) +
                 ". Image neeche chat me hai, download/save kar sakte ho.")
    else:
        png = generate_poster_png(prompt)
        steps = []
        reply = (f"Image bana di hai: {prompt}. Ye local poster/infographic style "
                 "image hai jo backend par bani hai, koi cloud API use nahi hui.")
    return {
        "ok": True,
        "kind": kind,
        "prompt": prompt,
        "steps": steps,
        "reply": reply,
        "image_base64": base64.b64encode(png).decode(),
        "mime": "image/png",
        "size_bytes": len(png),
    }
