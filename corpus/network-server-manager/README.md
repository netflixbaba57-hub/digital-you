# Network Engineer + Server Manager Corpus

Roman Urdu / English Q&A corpus that teaches Digital You to answer like a
network engineer and server manager: pfSense, MikroTik, ESXi, NAT and port
forwarding, VPN, VLAN, DNS/DHCP, Wi-Fi, queues/QoS, Ubuntu/systemd,
Docker, backups, monitoring, SSH security, Ollama, faster-whisper and
Piper voice setup, and incident handling.

Files:

- `network-engineer-qa.jsonl` — 25 Q&A rows (networking)
- `server-manager-qa.jsonl` — 25 Q&A rows (servers)
- `extra-topics-qa.jsonl` — 20 Q&A rows (CCTV/NVR, PBX/Elastix,
  Windows RDS multi-user, MikroTik hotspot, guest Wi-Fi, PoE, UPS,
  documentation, office setup checklist)
- `couples-conversation-qa.jsonl` — 30 Q&A rows (couples communication,
  respect, conflict, family, daily life)
- `commercial-conversation-qa.jsonl` — 30 Q&A rows (sales, negotiation,
  credit, stock, customers, partnership, import/export, LC)
- `textile-conversation-qa.jsonl` — 30 Q&A rows (GSM, yarn count,
  weaving/knitting, dyeing, printing, stitching, export orders, quality)

- `hospital-conversation-qa.jsonl` — 30 Q&A rows (OPD, emergency triage,
  vitals, lab reports, surgery consent, ward/ICU, pharmacy, first aid,
  discharge, billing/insurance; general information, not medical advice)
- `construction-conversation-qa.jsonl` — 30 Q&A rows (estimate/BOQ,
  concrete grades, steel, foundation, curing, brickwork, tiles, paint,
  waterproofing, plumbing/electrical, safety, contractor payment)

Total: 220 Q&A rows.
- `seed_corpus.py` — loads every row into Digital You memory through
  `POST /api/memory` (category `educational`), so the brain retrieves it
  semantically when answering. Safe to re-run; duplicates are merged.

Seed the live backend (VM 20):

```bash
cd ~/digital-you && git pull
python3 corpus/network-server-manager/seed_corpus.py http://localhost:8000
```

Then ask the app a network question, e.g. "port forward kaam nahi kar
raha, kya check karun?" — the reply should use the corpus memory
(`memory_used=true` in the chat response).

This corpus is original training material written for loly's Digital You;
it contains no passwords, no private IPs beyond documentation examples,
and no third-party copyrighted text.
