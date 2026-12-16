# Digital You 100,000 Q&A Corpus

Practical questions and answers for loly's real work — not trivia.
Every answer is actionable: steps, values, checklists, and for problems
the order is **problem -> cause -> check -> fix -> prevention**.

## Contents (100,000 unique questions)

| Domain | Rows (approx) |
|---|---:|
| Network (NAT, VLAN, DHCP, DNS, VPN, Wi-Fi, QoS...) | 34,500 |
| Server (Windows Server, AD, RDS, Linux, ESXi, Docker...) | 18,800 |
| MikroTik | 12,500 |
| pfSense | 9,400 |
| CCTV / NVR | 5,000 |
| PBX / Elastix | 3,500 |
| Textile | 3,400 |
| Commercial / customer / money | 2,900 |
| Office IT support | 2,500 |
| Construction | 2,100 |
| Hospital | 2,100 |
| Family / couples / daily life | 1,400 |
| Useful math (percent, bandwidth, subnet, GSM, concrete) | 1,100 |
| English communication | 280 |
| Original hand-written corpus (included) | 220 |

Answer length: average ~350 characters, median ~344.
Unique questions: 100,000 / 100,000 (100%, hash-deduped). Empty rows: 0.

## Files

- `corpus-100k.jsonl.gz` (6.9 MB) — the corpus, one JSON per line:
  `{"question", "answer", "topic", "role"}`
- `train-100k.jsonl.gz` (7.8 MB) — same data in instruction format
  (`messages`: system/user/assistant) for model training. See `training/`.
- `generate_100k.py` — reproducible generator (seed 42). Knowledge-base
  entities x templates x contexts x scenarios; computed answers for
  math/subnet/GSM/concrete. Regenerate: `python3 corpus/generate_100k.py`
- `seed_100k.py` — bulk seed direct into the backend SQLite DB.

## Seed it on the VM (one command)

```bash
cd ~/digital-you && backend/.venv/bin/python corpus/seed_100k.py
```

DB path is auto-discovered (`--db` to override, else `DATABASE_URL`
from `backend/.env`, else `backend/storage/digital_you.db`).
Local test: 100,000 rows inserted in ~18s, DB ~137 MB.
Restart the backend after seeding. Search then runs on a cached sparse
index: first load ~5s (warmed at startup in a thread), then ~0.2s/query.

Safe to re-run: exact-content-hash dedupe skips already-seeded rows.
Rows are `category=educational, user_id=0, source=corpus:100k` —
shared read-only knowledge for every login.

## Honest note

This is **generated combinatorial Q&A** from a curated knowledge base,
used as **retrieval memory** for the chat brain. It is **not** model
fine-tuning and does not change the model's weights. For real training
see `training/README.md` (GPU required).
