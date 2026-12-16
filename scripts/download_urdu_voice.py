"""Download the Urdu Piper voice (ur_PK-fasih-medium, MIT license,
rhasspy/piper-voices on Hugging Face) into backend/storage/voices/.
Then set VOICE_TTS_MODEL_UR=ur_PK-fasih-medium.onnx (already default)
and restart the backend. Female voice also exists:
ur_PK-aegis_female-medium (pass --female)."""
import sys
import urllib.request
from pathlib import Path

voice = "aegis_female" if "--female" in sys.argv else "fasih"
name = f"ur_PK-{voice}-medium"
base = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/ur/ur_PK/{voice}/medium"
out = Path(__file__).resolve().parents[1] / "backend" / "storage" / "voices"
out.mkdir(parents=True, exist_ok=True)
for ext in (".onnx", ".onnx.json"):
    url = f"{base}/{name}{ext}"
    dest = out / f"{name}{ext}"
    print("Downloading", url)
    urllib.request.urlretrieve(url, dest)
    print("Saved", dest, dest.stat().st_size, "bytes")
print(f"Done. Set VOICE_TTS_MODEL_UR={name}.onnx in backend/.env and restart.")
