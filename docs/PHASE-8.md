# Digital You — Phase 8: Personal AI Responder

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where loly picks the responder mode, sees the approval queue and approves
or rejects replies. The FastAPI backend only runs on loly's PC / home
server so the phone can reach it over the LAN. There is **no Windows
desktop app, no desktop GUI, no installer, no exe, and no tkinter/console
PC app** for Digital You, and none will be built in any future phase.

## What Phase 8 built

- **Decision engine** (`backend/services/responder.py`) — four modes,
  contact categories, priority levels, confidence scoring, privacy /
  authorisation checks, and an approval queue. Replies are **template
  text only** (routine greeting / thanks / status / small talk, plus one
  safe holding reply) — the free-text brain is never allowed to
  improvise a reply to someone else, so it can never invent a
  commitment, a time, or a private fact.
- **API** — `GET/PUT /api/responder/settings`, `GET/POST
  /api/responder/inbox`, `GET /api/responder/inbox/{id}`,
  `POST /api/responder/inbox/{id}/decide`,
  `POST /api/responder/inbox/{id}/approve`,
  `POST /api/responder/inbox/{id}/reject`,
  `GET /api/responder/history`. `GET /api/status` now also reports
  `responder_mode`, `responder_pending`, `responder_sent`.
  `decide()` never sends anything; `approve()` is the only way a
  reply is transmitted, and it re-checks the Phase 7 double gate
  (connector configured AND its `*_ENABLED` flag on).
- **Storage** — three new SQLite tables (migration in
  `database/db.py`, old rows untouched): `responder_settings`
  (single row, id=1), `responder_inbox`, `responder_history`.
  Drafts/replies are stored locally only — they are loly's own
  messages. The Phase 7 audit log also records every decide /
  send / reject (no message bodies).
- **Mobile** — new Responder screen (`mobile/lib/screens/
  responder_screen.dart`), wired into `main.dart` as a 7th bottom
  tab: mode dropdown, allowed-contact checkboxes, a test-message
  box (simulated inbox), approval queue (Decide / Approve & send /
  Reject per message), and history. `ApiService` gained
  `ResponderSettings` / `ResponderInboxItem` /
  `ResponderHistoryEntry` and the eight responder calls.
- **Version** — app `0.8.0`, phase `"8"`. Older tests that hardcoded
  phase `"7"` / version `0.7.0` were updated to `"8"` / `0.8.0`.

## Modes

| Mode | Behaviour |
|---|---|
| Available | Draft only — loly replies himself. |
| Busy | Routine replies to allowed contacts only; everything else queued for approval. |
| Unavailable | Permitted conversations within the rules (same routine-only auto-send as Busy, plus a safe holding reply for the rest, still queued). |
| Manual | No auto-send at all; every message is a draft waiting for loly. |

Default mode is **manual** (safest), allowed contacts are family +
friends by default, unknown senders never get an auto-reply.

## What it will and will not do

**It will:**
- Answer a routine greeting / thanks / "how are you" from an allowed
  family/friends contact in Busy or Unavailable mode, with a template
  reply, after you approve the send in the app (the decision says
  `send`, the actual transmission still needs Approve + the Phase 7
  gates).
- Queue everything else with a safe holding reply and wait for you.
- Record every decision, send, rejection and failed send in history.

**It will NEVER:**
- Confirm a meeting or invent your schedule. "Are you available for a
  meeting tomorrow?" → `needs_approval`, holding reply: *"I can't
  confirm meetings …"*
- Agree to money, payments, purchases or any transaction.
- Disclose private information. A password / address / account-number
  request → `blocked` — it cannot even be approved for sending; reply
  manually instead.
- Send a sensitive message without your explicit approval.
- Send anything in Manual mode, or anything at all without going
  through `approve()` + the Phase 7 gates (configured + `*_ENABLED`).

## Contact categories & priority

Categories: `family`, `work`, `friends`, `unknown`. Priority is
`high` for urgent words (urgent / emergency / asap) and for family,
`medium` for work, `low` otherwise. Priority only orders the queue —
it never overrides a safety rule.

## Confidence

- 0.85 — routine topic, allowed contact, Busy/Unavailable mode.
- 0.90 — sensitive topic detected (meeting / money / commitment).
- 0.95 — private-information request (blocked).
- 0.70 — routine topic but the contact is not in the allowed list.
- 0.45 — general message, not a routine topic (low confidence).
- 0.40 — unknown sender.

## Test evidence (this VM, 2026-12-10)

- `python3 -m py_compile` all backend files: PASS.
- `pytest tests -v`: **210 passed, 0 failed** (Phase 1–7: 177,
  Phase 8: 33 new). No failures to fix.
- Live test (fresh uvicorn on port 8128, temp DB, killed afterwards):
  `/health` ok, `/api/status` phase `"8"` version `0.8.0`,
  `responder_mode: manual`; settings default manual, PUT to
  `unavailable` ok, invalid mode 422; added
  *"Are you available for a meeting tomorrow?"* (work) → decide
  `needs_approval`, confidence 0.90, holding reply with "can't
  confirm meetings"; approve → 409 (Telegram not configured);
  added *"salam, kya haal hai?"* (family) → decide `send`,
  confidence 0.85, template greeting; reject → status `rejected`;
  history shows decided / send_failed / rejected in order;
  unknown inbox id 404. Server killed after the test.

## NOT tested here (honest limits)

- **No real auto-reply to a real person.** No real platform account
  is connected on this VM — sends were only exercised through mocked
  provider calls (Telegram `_post` mocked) and through the honest
  409/403 gates. A live responder test needs loly's connected
  accounts + a test message from another account.
- **No Flutter build.** Flutter is not installed on this Linux VM,
  so the new Responder screen was written carefully by hand (null-safe,
  same patterns as the Integrations screen) but `flutter analyze` /
  `flutter run` were not run — they need loly's PC + phone.
- **No live Ollama reply in a responder draft.** Drafts are templates
  by design, so this is not a gap in the responder itself — but the
  brain path behind `/api/integrations/{platform}/draft` still needs
  a PC with Ollama, as in Phase 7.

## Test it on loly's phone (Phase 8)

1. Backend already running (see README Phase 1). Update the code
   first: `git pull` in `digital-you`, restart the backend.
2. Phone app → **Responder** tab. Mode is `Manual` by default.
3. Set mode to **Unavailable**. Allowed contacts: family + friends.
4. **Test an incoming message** (simulated — sends nothing):
   platform Telegram, sender `bhai`, category Family,
   message `salam, kya haal hai?` → Add → **Decide** → action
   should be `send`, draft is the template greeting.
5. **The meeting test** (the important one): add a message from a
   work contact: `Are you available for a meeting tomorrow?` →
   Decide → action must be `needs_approval`, draft must say
   *"I can't confirm meetings"*. It must never say you are free
   tomorrow, and it must never confirm.
6. **Approve & send** needs a real platform: set up Telegram first
   (Phase 7: @BotFather token in `backend/.env`,
   `TELEGRAM_ENABLED=true`, restart backend). Then Approve on a
   `send` decision — the reply goes through the Telegram Bot API.
   Without that, Approve correctly answers 409 (not configured) or
   403 (sending disabled) and records `send_failed` in history.
7. Real end-to-end test: from **another account**, send a message to
   your Telegram bot / WhatsApp business number / Page, then check
   the Responder tab — the message should appear in the queue (via
   the Phase 7 connector) and behave exactly as in steps 4–5.
