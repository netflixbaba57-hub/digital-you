# Digital You — Phase 7: Communication Integrations

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where loly sees integration status, drafts replies and checks the audit
log. The FastAPI backend only runs on loly's PC / home server so the
phone can reach it over the LAN. There is **no Windows desktop app, no
desktop GUI, no installer, no exe, and no tkinter/console PC app** for
Digital You, and none will be built in any future phase. All user-facing
work stays in the Flutter mobile app.

## What Phase 7 built

- **Connectors package** (`backend/connectors/`) — one module per
  platform, all sharing the base interface in `connectors/base.py`:
  `whatsapp.py`, `telegram.py`, `gmail.py`, `messenger.py`,
  `instagram.py`, plus `audit.py` (SQLite audit log) and a registry in
  `connectors/__init__.py` (`PLATFORM_IDS`, `get_connector()`,
  `list_statuses()`).
- **API** — `GET /api/integrations` (all 5 platforms: configured or
  not, what each API can/cannot do, what to set in `.env` — never a
  secret), `POST /api/integrations/{platform}/test` (dry-run check,
  never sends; unconfigured platforms answer `not_configured` with a
  setup hint instead of failing), `POST
  /api/integrations/{platform}/draft` (suggested reply from the local
  brain — Ollama when reachable, labelled fallback otherwise; `sent:
  false`, always), `POST /api/integrations/{platform}/send` (see
  double gate below), `GET /api/integrations/audit` (newest first).
  `GET /api/status` now also reports `integrations_count`,
  `integrations_configured`, `integrations_sending_enabled`.
- **Sending is double-gated, on purpose.** A message is only sent when
  BOTH are true: the request carries `"approved": true` AND the
  platform's `*_ENABLED` flag is on in `backend/.env`. Missing
  approval → 403, sending disabled → 403, unconfigured → 409, provider
  refusal → 502 with the honest reason. Every attempt — including
  rejections — is audit-logged. The connector itself refuses too
  (`send_message` checks configured + enabled before any HTTP call),
  so the gate holds even if a future caller skips the route.
- **Audit log** (`integration_audit` table, created by migration in
  `database/db.py`) — platform, action (`test` / `draft` / `send`),
  status, a short detail, timestamp. **Message bodies are never
  stored by default** (`INTEGRATIONS_AUDIT_LOG_BODIES=false`); the
  draft detail only says which intent/source produced it.
- **Config** — every credential in `backend/.env.example` (empty by
  default, `*_ENABLED=false` everywhere). No token or secret exists
  anywhere in code or in the repo.
- **Mobile** — Integrations screen is real now: per-platform card with
  status chip, expandable can-do / cannot-do / setup guide, "Test
  connection (sends nothing)" button, a draft-a-reply box (pick a
  platform, paste the incoming message, get a suggested reply clearly
  labelled "DRAFT ONLY, nothing was sent"), and the audit log (latest
  20). Snapchat is shown as a separate "investigated — not available"
  note, not a connector. `ApiService` gained `IntegrationStatus`,
  `IntegrationDraft`, `IntegrationAuditEntry` +
  `listIntegrations()` / `testIntegration()` / `draftIntegrationReply()`
  / `listIntegrationAudit()`. No send button exists in the app in this
  phase — sending belongs to the Phase 8 responder.
- **Version** — app `0.7.0`, phase `"7"`. Older tests that hardcoded
  phase `"6"` / version `0.6.0` were updated to `"7"` / `0.7.0`.

## What each platform can and cannot do — the honest version

No architecture can give unrestricted access to these platforms. Each
one below works only through its official API, with the user's own
developer registration, permissions and approval. Anything else is
either impossible or against the platform's rules, and this app does
not do it.

| Platform | Official API | Needs | Can do | Cannot do |
|---|---|---|---|---|
| WhatsApp | WhatsApp Business Cloud API (Meta Graph API) | Meta developer app, WhatsApp Business account, verified business number, access token + phone number ID | Reply to customers who messaged your business number first (24-hour window); templates outside it | Automate a **personal** WhatsApp account — no supported API exists. No personal chats, no bulk unsolicited marketing. |
| Telegram | Telegram Bot API | A bot from @BotFather (token only — no review) | Reply to users who started a chat with the bot | Read/send from your personal Telegram account; message strangers. |
| Gmail | Gmail API (OAuth 2.0) | Google Cloud project, Gmail API enabled, OAuth client + consent | Read/search/send in **your own** mailbox, scopes permitting | Read anyone else's mail; send without your OAuth consent. |
| Facebook | Messenger Platform (Meta Graph API) | Facebook Page + Page access token | Reply to people who message your Page | Automate a personal Facebook/Messenger account; read personal chats. |
| Instagram | Instagram Messaging API (Meta Graph API) | Professional Instagram account linked to a Facebook Page | Reply to DMs sent to that account | Automate a personal Instagram account; post/like/comment for you. |
| Snapchat | — | — | **Nothing.** Investigated: there is no approved API for personal Snapchat chats, so there is no connector. | Personal-chat automation. |

## Setup on loly's PC (per platform)

All of these are done in `backend/.env` (copy `backend/.env.example`
first) and then restart the backend. Tokens go in `.env` only — never
in chat, never in the repo.

### Telegram — easiest first live test (start here)

1. On your phone, open Telegram and chat with **@BotFather**.
2. Send `/newbot`, follow the prompts (pick a name + username).
3. BotFather replies with a token like `123456:ABC-DEF...` — that is
   your `TELEGRAM_BOT_TOKEN`.
4. In `backend/.env`: `TELEGRAM_BOT_TOKEN=<token>` (leave
   `TELEGRAM_ENABLED=false` for now — testing does not need sending).
5. Restart the backend, open the app → Apps → Telegram → **Test
   connection**. It should say `reachable` with your bot's username.
6. To let the bot receive a message: open the bot in Telegram and tap
   **Start**, then send it a message. (The bot only talks to people
   who start a chat with it.)
7. Only when you want the app to actually send: set
   `TELEGRAM_ENABLED=true` in `.env`, restart, and every send still
   needs an explicit approval (`"approved": true`) — see Phase 8.

### WhatsApp (Business Cloud API)

1. Create a Meta developer app at https://developers.facebook.com —
   add the **WhatsApp** product, create a WhatsApp Business account,
   add/verify a business phone number (a test number works first).
2. From the app dashboard, copy the temporary (or a permanent system
   user) **access token** and the **Phone Number ID**.
3. In `backend/.env`: `WHATSAPP_ACCESS_TOKEN=...`,
   `WHATSAPP_PHONE_NUMBER_ID=...` (leave `WHATSAPP_ENABLED=false`
   until you want sending).
4. Restart the backend, Apps → WhatsApp → **Test connection**.
5. Real replies need a customer to message your business number
   first, and Meta's 24-hour window + template rules apply.

### Gmail (OAuth 2.0)

1. Google Cloud Console (https://console.cloud.google.com) → new
   project → enable the **Gmail API** → OAuth consent screen
   (External, add yourself as a test user) → create OAuth client ID
   (Desktop app).
2. Get a refresh token with the Gmail scopes you want (e.g. via the
   OAuth Playground or a small local script — the refresh token is
   what the backend stores; it never sees your password).
3. In `backend/.env`: `GMAIL_CLIENT_ID=...`,
   `GMAIL_CLIENT_SECRET=...`, `GMAIL_REFRESH_TOKEN=...`.
4. Restart the backend, Apps → Gmail → **Test connection**. The test
   exchanges the refresh token for an access token and reads your
   profile — it sends no email.

### Facebook Messenger (Page)

1. Meta developer app → add **Messenger** → create/use a Facebook
   Page → generate a **Page access token** for that Page.
2. In `backend/.env`: `FACEBOOK_PAGE_ACCESS_TOKEN=...`,
   `FACEBOOK_PAGE_ID=...`.
3. Restart the backend, Apps → Facebook Messenger → **Test
   connection**. The bot can only reply to people who message the
   Page; webhooks for incoming messages come in Phase 8.

### Instagram (Messaging API)

1. Switch the Instagram account to a **professional** account and
   link it to a Facebook Page (Instagram app → Settings → Accounts
   Centre).
2. Meta developer app → Instagram API with Instagram Login → get an
   access token for the linked account and its Instagram account ID.
3. In `backend/.env`: `INSTAGRAM_ACCESS_TOKEN=...`,
   `INSTAGRAM_ACCOUNT_ID=...`.
4. Restart the backend, Apps → Instagram → **Test connection**.

## What was tested (this VM, 2026-12-10)

- `python3 -m py_compile` all backend + test files: **PASS**
- `pytest tests -v`: **177 passed, 0 failed** (Phase 1–6: 151, Phase 7:
  26 new — list returns all 5 platforms in order with honest
  not-configured status and no secret fields; status phase `"7"` /
  version `0.7.0` with integration counts; configured flag follows
  env; unknown platform 404 (test/draft/send); test endpoint honest
  `not_configured` for all 5, `reachable` and `unreachable` with a
  mocked provider; draft generates a reply with `sent: false` and a
  "nothing was sent" note, empty message 422, draft audited without
  the message body; send without approval 403, approved-but-disabled
  403, approved+enabled-but-unconfigured 409, mocked-provider send
  200 with provider id, provider error 502, empty message 422,
  rejections audit-logged; connector-level gates; audit endpoint
  newest-first).
  - One failure found and fixed during testing: my first test
    asserted the substring `access_token` never appears in a status
    response — but the `requires` list legitimately *names* the env
    var `WHATSAPP_ACCESS_TOKEN`. The test was wrong, not the code:
    it now asserts no token/secret *field* exists in the response.
- Live `uvicorn` + curl (port 8128, fresh DB): **all PASS** — `/health`
  0.7.0, `/api/status` phase 7 with `integrations_count: 5`,
  `integrations_configured: 0`, `integrations_sending_enabled: 0`;
  `/api/integrations` lists WhatsApp/Telegram/Gmail/Messenger/
  Instagram; Telegram test → `not_configured` with setup hint; draft
  → labelled fallback reply, `sent: false`; send without approval →
  403, send approved-but-disabled → 403; audit shows test → draft →
  send-rejected rows in order; unknown platform → 404. Server killed
  afterwards; port 8128 confirmed down, no uvicorn process left.
- NOT tested here: a real send on any platform (no real accounts or
  credentials on this VM — sends were only exercised through mocked
  provider calls), a live provider test (no tokens here), the Flutter
  build (no Flutter on this VM), and a real phone over LAN — all need
  loly's PC + phone + his own developer accounts.

## Honest limits of this phase

- **Draft-only in the app.** The mobile app cannot send anything in
  Phase 7. Sending exists only as a double-gated backend endpoint so
  Phase 8 can build the responder on top of it.
- **No incoming messages yet.** There are no webhooks / polling loops
  in this phase — the app cannot receive a WhatsApp/Telegram/Gmail
  message by itself. Receiving + auto-reply rules are Phase 8.
- **No availability modes yet.** Phase 8 adds Available / Busy /
  Unavailable / Manual, contact categories and approval flows.
- **Tokens are the user's responsibility.** The backend reads them
  from `.env`; it never asks for them in the app and never stores
  them anywhere else. If a token leaks or expires, the platform
  answers `unreachable` with the provider's reason — rotate it in
  `.env` and restart.
