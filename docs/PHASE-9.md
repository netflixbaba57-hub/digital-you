# Digital You — Phase 9: Advanced Intelligence

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where loly picks "Multi-step task" in Chat and sees the notification
cards on Home. The FastAPI backend only runs on loly's PC / home
server so the phone can reach it over the LAN. There is **no Windows
desktop app, no desktop GUI, no installer, no exe, and no tkinter/console
PC app** for Digital You, and none will be built in any future phase.

## What Phase 9 built

- **Multi-step task planner** (`backend/services/tasks.py`) — a complex
  instruction is split into ordered steps (video_search → video_explain
  → memory_search → draft_message, …), each step runs using an existing
  service (Phase 5 memory, Phase 6 video, Phase 4 personality, Phase 2
  brain), and the results are combined into one coherent answer with a
  per-step status (`done` / `not_found` / `needs_time`). The plan is
  rule-based and deterministic — no model call is needed to plan.
- **API** — `POST /api/tasks/run` (201 + plan + final answer),
  `GET /api/tasks/plan?instruction=...` (preview a plan without
  running it), `GET /api/tasks/history`, `GET /api/tasks/search-history`,
  `POST /api/tasks/schedule` (reminder, ISO time), `GET /api/tasks/scheduled`,
  `GET /api/notifications` (priority-ranked), `POST /api/documents/upload`
  (.txt/.md only), `GET /api/documents`, `GET /api/documents/{id}`,
  `POST /api/documents/{id}/ask`, `GET /api/tasks/fuzzy-search?q=...`.
  `GET /api/status` now also reports `task_runs`, `reminders_pending`,
  `documents_count`, `notifications_count`. Version 0.9.0, phase `"9"`.
- **Follow-ups** — "us video ke baare me aur batao" / "and what about
  the notes?" is resolved against the conversation history: the video
  (or notes) just discussed is found by matching a learned video's
  title in the history, and the follow-up becomes a single step about
  that video / those notes. A follow-up that names the notes is about
  the notes even when the history also mentions a video (fixed during
  testing — see below).
- **Multilingual** — the instruction's language is detected (English
  vs Roman Urdu, by local word counting) and the final answer is
  written in that same language.
- **Fuzzy search** — typo-tolerant memory/video search (difflib token
  similarity on top of Phase 5 semantic search): `colur` finds a
  memory about `colour` (score 0.8, match `fuzzy`).
- **Documents** — upload a .txt / .md file you own; ask about it and
  get extractive answers quoted from the document (or an Ollama
  answer when Ollama is reachable). A `.pdf` is refused with HTTP
  400 and a clear message — PDF text extraction is NOT supported in
  this phase and is never faked.
- **Scheduling** — a reminder is a stored local note for an ISO time.
  **There is no background daemon and no push notification in this
  phase**: a reminder only shows in `GET /api/notifications` while
  the backend is running. The API reply says this in its `note`
  field. Scheduling from a chat instruction without a full date/time
  is refused honestly (`needs_time`) instead of inventing a time.
- **Notifications** — one priority-ranked list: overdue reminders
  (100) > due within 1 hour (90) > responder queue high-priority
  (85) > due today (70) > future reminders (50) > partial task runs
  (40). Ranking only — nothing is pushed to the phone.
- **Storage** — three new SQLite tables (migration in `database/db.py`,
  old rows untouched): `task_runs`, `scheduled_reminders`, `documents`.
- **Mobile** — Chat gets a "Chat / Multi-step task" switch; a task
  reply shows its plan steps under the answer. Home gets a
  Notifications card (top 5, ranked, refresh button). `ApiService`
  gained `TaskRun` / `NotificationItem` and the task / reminder /
  notification / document calls. `ChatMessage` gained a `steps` field.

## The roadmap example, walked through

Instruction (Chat → Multi-step task):

> "Find that video I showed you about business, explain the main
> strategy, compare it with the notes I saved last month, and prepare
> a message explaining it."

Plan the backend makes:

| # | Step | What it does |
|---|---|---|
| 1 | `video_search` (query: "business") | Searches learned videos (Phase 6) → finds "Business Automation" |
| 2 | `video_explain` | Asks that video "What is the main strategy?" → extractive quote from its transcript (or Ollama when reachable) |
| 3 | `memory_search` (query: "notes") | Fuzzy + semantic search over saved notes → "Business notes from last month: focus on email marketing and SEO, keep prices simple." |
| 4 | `draft_message` | Drafts one message combining the video strategy + the notes, in the user's language and greeting style |

Final answer = all four step results, in order, under "Done — here is
what I did, step by step". The draft is text only and marked
"(Draft only — nothing was sent.)" — it never confirms a meeting,
never agrees to a payment, and never discloses private information.

## Test evidence (this VM, 2026-12-10)

- `python3 -m py_compile` all backend files: PASS.
- `pytest tests -v`: **234 passed, 0 failed** (Phase 1–8: 210,
  Phase 9: 24 new). Three failures were found and fixed during
  testing: (1) a follow-up about the notes resolved to the video
  instead — the resolver now checks for "notes" before the video;
  (2) the explain step's result did not name the video, so a
  follow-up test could not see which video it was about — the
  result now starts with `Video '<title>': …`; (3) my unknown-topic
  test accidentally contained the seeded video's marker word, so
  the video matched — the test was wrong, not the code.
- Live test (fresh uvicorn on port 8129, temp DB, killed afterwards):
  `/health` ok, `/api/status` phase `"9"` version `0.9.0`,
  `ollama_reachable: false`; seeded one memory + one video
  (ingest_transcript, status `done`); the roadmap instruction ran
  live and returned all 4 steps `done`, final answer containing the
  video title, "email marketing", "SEO", and the draft; a Roman Urdu
  follow-up ("us video ke baare me aur batao") resolved to
  `video_explain` and answered in Roman Urdu ("Theek hai, maine ye
  steps kiye:"); a reminder scheduled for 18:00 appeared in
  notifications as "due today", score 70; a document upload +
  ask returned the policy text. Server killed after the test.

## NOT tested here (honest limits)

- **No live Ollama answer in a task.** No Ollama runs on this VM —
  task steps that need the model used the labelled extractive /
  fallback path. A live multi-step run with a real model needs
  loly's PC with Ollama + a pulled model.
- **No Flutter build.** Flutter is not installed on this Linux VM,
  so the Chat task-mode switch and the Home notifications card were
  written carefully by hand (null-safe, same patterns as the other
  screens) but `flutter analyze` / `flutter run` were not run —
  they need loly's PC + phone.
- **No background daemon / push notifications.** Reminders and
  notifications only exist while the backend is running and the app
  is open. That is a Phase 9 limit, not a bug — Phase 10 covers
  background work.
- **No PDF reading, no vision.** Documents are .txt/.md text only;
  videos are transcript-only (no vision model yet, as in Phase 6).

## Test it on loly's phone (Phase 9)

1. Backend already running (see README Phase 1). Update the code
   first: `git pull` in `digital-you`, restart the backend.
2. **Seed something first** (otherwise the task finds nothing):
   Memory tab → add "Business notes from last month: focus on email
   marketing and SEO, keep prices simple." Videos tab → upload a
   video you own about business automation and wait for status `done`.
3. Chat tab → switch to **Multi-step task** and send the roadmap
   instruction above. The reply must show 4 steps, all `done`, and
   a final answer that mentions the video, the strategy, your notes,
   and a draft message marked "Draft only".
4. **Follow-up test:** in the same chat, send "us video ke baare me
   aur batao" — the reply should be about that same video, not a
   new search. Then send "and what about the notes?" — it should
   answer from your notes.
5. **Typo test:** save a memory "My favourite colour is blue",
   then in Chat ask about "colur" — it should still find it.
6. **Document test:** upload a .txt file (e.g. your refund policy),
   then ask about it. Try a .pdf too — it must be refused with a
   clear message, not a fake answer.
7. **Reminder test:** schedule a reminder for tonight (ISO time,
   e.g. `2026-12-10T18:00:00`) — it must appear on the Home
   Notifications card. Remember: it only shows while the backend
   is running; there is no push notification in this phase.
