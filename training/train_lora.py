"""LoRA fine-tune Qwen2.5-1.5B-Instruct on the Digital You 100k corpus.

GPU REQUIRED. On CPU (the current VM: 4 CPU / 4GB) this would take
weeks and likely run out of memory — do not run it there. See
training/README.md for VRAM/time estimates and exact commands.

    pip install torch transformers peft trl datasets accelerate bitsandbytes
    python training/train_lora.py --epochs 2 --output training/digital-you-lora

After training: merge adapter, convert to GGUF (llama.cpp), then
`ollama create digital-you -f training/Modelfile.trained`.
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def load_rows(limit: int):
    rows = []
    with gzip.open(ROOT / "corpus" / "train-100k.jsonl.gz", "rt", encoding="utf-8") as fh:
        for line in fh:
            rows.append(json.loads(line))
            if limit and len(rows) >= limit:
                break
    return rows

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-1.5B-Instruct")
    ap.add_argument("--epochs", type=float, default=2.0)
    ap.add_argument("--limit", type=int, default=0, help="0 = all 100k")
    ap.add_argument("--output", default=str(ROOT / "training" / "digital-you-lora"))
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--batch", type=int, default=8)
    args = ap.parse_args()

    import torch
    if not torch.cuda.is_available():
        raise SystemExit(
            "No GPU found. LoRA training needs an NVIDIA GPU "
            "(16GB VRAM recommended for Qwen2.5-1.5B). "
            "Use the Ollama Modelfile + 100k retrieval corpus until then.")
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    rows = load_rows(args.limit)
    print(f"training rows={len(rows)} base={args.base}")
    tokenizer = AutoTokenizer.from_pretrained(args.base)
    dataset = Dataset.from_list([
        {"text": tokenizer.apply_chat_template(r["messages"], tokenize=False)}
        for r in rows])
    model = AutoModelForCausalLM.from_pretrained(
        args.base,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True,
                                               bnb_4bit_compute_dtype=torch.bfloat16),
        device_map="auto")
    trainer = SFTTrainer(
        model=model, train_dataset=dataset,
        peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
                               target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                                               "gate_proj", "up_proj", "down_proj"],
                               task_type="CAUSAL_LM"),
        args=SFTConfig(output_dir=args.output, num_train_epochs=args.epochs,
                       per_device_train_batch_size=args.batch,
                       gradient_accumulation_steps=2, learning_rate=args.lr,
                       logging_steps=50, save_strategy="epoch",
                       bf16=True, report_to=[]))
    trainer.train()
    trainer.save_model(args.output)
    tokenizer.save_pretrained(args.output)
    print(f"adapter saved to {args.output}")
    print("Next: merge + GGUF convert (llama.cpp) + ollama create. See training/README.md")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
