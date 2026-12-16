# Model Training — simple guide

## Short answer

Real training (fine-tuning) needs a GPU. The current VM has
4 CPU / 4 GB RAM and no GPU. Training Qwen2.5-1.5B on 100,000
examples there would take weeks and likely run out of memory.
So training is prepared and ready, but it must run on a GPU machine.

What works today on the VM, without a GPU:
1. The 100k corpus as retrieval memory (chat searches it, ~0.2s).
2. The Ollama `digital-you` Modelfile (system prompt + examples).
   This is NOT weight training — same model, better instructions.

## Option A — use now (no GPU)

```bash
# on the VM
cd ~/digital-you
ollama create digital-you -f training/Modelfile
# backend/.env me ye line set karo:
# OLLAMA_MODEL=digital-you
# phir backend restart karo
```

## Option B — real LoRA training (GPU)

You need: NVIDIA GPU, 16 GB VRAM recommended (12 GB can work with
smaller batch), about 30 GB disk. Time estimate for 100k examples,
2 epochs, Qwen2.5-1.5B, 4-bit LoRA:
- RTX 4090 (24 GB): about 3-6 hours
- RTX 3060 (12 GB): about 10-18 hours
- Cloud GPU (RunPod/Colab Pro type): same speeds, pay per hour

Commands on the GPU machine:

```bash
git clone https://github.com/netflixbaba57-hub/digital-you
cd digital-you
pip install torch transformers peft trl datasets accelerate bitsandbytes
python training/train_lora.py --epochs 2
```

Dataset: `corpus/train-100k.jsonl.gz` (instruction format, ready).

## After training — put it in Ollama

1. Merge the LoRA adapter into the base model (peft `merge_and_unload`).
2. Convert to GGUF with llama.cpp `convert_hf_to_gguf.py`, quantize Q4_K_M.
3. Create `training/Modelfile.trained` with `FROM ./digital-you.gguf`
   plus the same SYSTEM prompt as `training/Modelfile`.
4. `ollama create digital-you -f training/Modelfile.trained`
5. Set `OLLAMA_MODEL=digital-you` in `backend/.env`, restart backend.

## Honest limits

- Fine-tuning on generated Q&A teaches style and domain answers;
  it does not make a 1.5B model equal to a big cloud model.
- Keep the retrieval corpus even after training — it gives exact
  steps/values and can be updated without retraining.
