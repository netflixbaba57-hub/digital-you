"""Export corpus-100k.jsonl.gz to instruction format train-100k.jsonl.gz
(messages: system/user/assistant) for LoRA training. See training/README.md."""
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYSTEM = ("You are Digital You, loly's personal assistant. Answer in simple "
          "Roman Urdu/English mix, short and practical: problem, cause, check, "
          "fix, prevention. Domains: MikroTik, pfSense, ESXi, Windows Server, "
          "CCTV, PBX, textile, hospital, construction, business, family, daily life.")

def main() -> int:
    src = HERE / "corpus-100k.jsonl.gz"
    if not src.exists():
        import subprocess, sys
        subprocess.run([sys.executable, str(HERE / "generate_100k.py")], check=True)
    n = 0
    with gzip.open(src, "rt", encoding="utf-8") as fh, \
            gzip.open(HERE / "train-100k.jsonl.gz", "wt", encoding="utf-8",
                      compresslevel=6) as out:
        for line in fh:
            r = json.loads(line)
            out.write(json.dumps({"messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": r["question"]},
                {"role": "assistant", "content": r["answer"]}]},
                ensure_ascii=False) + "\n")
            n += 1
    print(f"train rows={n} -> {HERE / 'train-100k.jsonl.gz'}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
