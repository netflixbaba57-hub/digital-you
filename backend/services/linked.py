"""Per-user app linking + AI providers (v1.3.0).

Credentials user khud app me dalta hai, backend par Fernet-encrypted
store hote hain (services/security.py), API me kabhi full secret wapas
nahi jata — sirf masked (****1234). Muse/Meta account login ya tokens
third-party app me embed/share nahi ho sakte (koi API nahi, terms ke
khilaf hai) — is liye AI providers me user apni API key dalta hai.
"""
from __future__ import annotations

import json

import httpx

from services.answer_format import FORMAT_INSTRUCTIONS

from database.db import get_connection, init_db
from services.auth_users import current_user_id
from services.security import decrypt_text, encrypt_text

APPS: dict[str, dict] = {
    "whatsapp": {
        "display_name": "WhatsApp Business",
        "fields": [
            {"key": "phone_number_id", "label": "Phone Number ID", "secret": False, "optional": False},
            {"key": "access_token", "label": "Access Token", "secret": True, "optional": False},
            {"key": "business_id", "label": "Business Account ID (optional)", "secret": False, "optional": True},
        ],
        "required": ["phone_number_id", "access_token"],
        "guide": [
            "Go to developers.facebook.com. Make a Meta developer account. Tap Create App, choose Business.",
            "Add WhatsApp to your app. Add and verify your business phone number.",
            "Open WhatsApp, then API Setup. Copy the Phone Number ID and Access Token.",
            "For a long-life token: Business Settings, then System Users, then make a token.",
            "Paste here. Tap Save, then Test. Note: this is a business number. A personal WhatsApp account cannot be linked.",
        ],
        "setup_url": "https://developers.facebook.com/docs/whatsapp/cloud-api/get-started",
    },
    "telegram": {
        "display_name": "Telegram Bot",
        "fields": [{"key": "bot_token", "label": "Bot Token", "secret": True, "optional": False}],
        "required": ["bot_token"],
        "guide": [
            "Open Telegram. Open @BotFather. Send /newbot. Give your bot a name.",
            "BotFather will give you a token. Paste it here.",
            "Tap Save, then Test. If you see the bot name, it is linked.",
        ],
        "setup_url": "https://core.telegram.org/bots#how-do-i-create-a-bot",
    },
    "gmail": {
        "display_name": "Gmail",
        "fields": [
            {"key": "client_id", "label": "OAuth Client ID", "secret": False, "optional": False},
            {"key": "client_secret", "label": "OAuth Client Secret", "secret": True, "optional": False},
            {"key": "refresh_token", "label": "Refresh Token", "secret": True, "optional": False},
            {"key": "email", "label": "Gmail address (optional)", "secret": False, "optional": True},
        ],
        "required": ["client_id", "client_secret", "refresh_token"],
        "guide": [
            "Go to console.cloud.google.com. Make a project. Turn on the Gmail API.",
            "Open APIs and Services, then Credentials. Make an OAuth Client ID (Desktop app). You will get an ID and a secret.",
            "Open developers.google.com/oauthplayground. Add your ID and secret. Allow Gmail. Copy the refresh token.",
            "Paste all three here. Tap Save, then Test. Never type your password here.",
        ],
        "setup_url": "https://developers.google.com/gmail/api/quickstart/python",
    },
    "messenger": {
        "display_name": "Messenger (Facebook Page)",
        "fields": [
            {"key": "page_id", "label": "Page ID", "secret": False, "optional": False},
            {"key": "page_access_token", "label": "Page Access Token", "secret": True, "optional": False},
        ],
        "required": ["page_id", "page_access_token"],
        "guide": [
            "Go to developers.facebook.com. Make an app. Add Messenger.",
            "Connect your Facebook Page. Make a Page Access Token.",
            "Paste the Page ID and token here. Tap Save, then Test. Only a Page can link, not a personal account.",
        ],
        "setup_url": "https://developers.facebook.com/docs/messenger-platform/getting-started",
    },
    "instagram": {
        "display_name": "Instagram (Business/Creator)",
        "fields": [
            {"key": "account_id", "label": "Instagram Account ID", "secret": False, "optional": False},
            {"key": "access_token", "label": "Access Token", "secret": True, "optional": False},
        ],
        "required": ["account_id", "access_token"],
        "guide": [
            "Make your Instagram a Business or Creator account. Link it to your Facebook Page.",
            "In your Meta app, add Instagram and make a token.",
            "Paste the Account ID and token here. Tap Save, then Test.",
        ],
        "setup_url": "https://developers.facebook.com/docs/instagram-platform",
    },
    "snapchat": {
        "display_name": "Snapchat",
        "fields": [], "required": [],
        "guide": [
            "Snapchat does not allow other apps to link to personal chats. So it cannot be linked.",
            "You can write a draft here and send it yourself in Snapchat.",
        ],
        "setup_url": "https://developers.snap.com/",
        "unavailable": True,
    },
}

PROVIDERS: dict[str, dict] = {
    "anthropic": {"display_name": "Anthropic Claude", "default_model": "claude-sonnet-4-5",
                  "key_url": "https://console.anthropic.com/settings/keys",
                  "guide": "Go to console.anthropic.com, then API Keys, then Create Key. Paste your key here. You pay Anthropic for use."},
    "openai": {"display_name": "OpenAI (ChatGPT API)", "default_model": "gpt-4o-mini",
               "key_url": "https://platform.openai.com/api-keys",
               "guide": "Go to platform.openai.com, then API Keys, then Create. Note: ChatGPT plan and API billing are not the same."},
    "gemini": {"display_name": "Google Gemini", "default_model": "gemini-2.0-flash",
               "key_url": "https://aistudio.google.com/apikey",
               "guide": "Go to aistudio.google.com, then Get API Key. A free plan is also there."},
}


_tables_ready = False

def _ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS user_integrations (
            user_id INTEGER NOT NULL, app TEXT NOT NULL, data_enc TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, app))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS user_ai_providers (
            user_id INTEGER NOT NULL, provider TEXT NOT NULL, key_enc TEXT NOT NULL,
            model TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, provider))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS user_ai_settings (
            user_id INTEGER PRIMARY KEY, selected_provider TEXT NOT NULL DEFAULT 'ollama')""")
        conn.commit()
    _tables_ready = True


def _mask(v: str) -> str:
    return ("****" + v[-4:]) if len(v) > 4 else "****"


# Shared keep-alive client: save/test/provider calls reuse connections
# instead of a fresh TLS handshake per call.
_http_client: httpx.Client | None = None

def _http() -> httpx.Client:
    global _http_client
    if _http_client is None:
        _http_client = httpx.Client(
            limits=httpx.Limits(max_keepalive_connections=10,
                                keepalive_expiry=60))
    return _http_client

def _http_get(url, **kwargs):
    return _http().get(url, **kwargs)

def _http_post(url, **kwargs):
    return _http().post(url, **kwargs)

def _friendly_http(name: str, r) -> str:
    """Simple-English error with the provider detail kept short."""
    detail = ""
    try:
        data = r.json()
        if isinstance(data, dict):
            err = data.get("error") or data.get("description") or ""
            if isinstance(err, dict):
                detail = str(err.get("message") or err.get("error_description") or "")
            else:
                detail = str(err)
            detail = detail or str(data.get("error_description") or "")
    except Exception:
        pass
    detail = (detail or (r.text or "")[:160]).strip()
    if r.status_code in (401, 403):
        base = (f"{name} did not accept this key/token. Check you pasted "
                f"the right one, with no extra spaces, then Save and Test again.")
    elif r.status_code == 404:
        base = f"{name} could not find that ID. Check the ID you pasted."
    elif r.status_code == 429:
        base = f"{name} is busy (too many requests). Wait a minute and Test again."
    elif r.status_code >= 500:
        base = f"{name} has a server problem right now. Try again later."
    else:
        base = f"{name} said no (HTTP {r.status_code}). Check the values and try again."
    return f"{base} Detail: {detail}" if detail else base


# --- apps -------------------------------------------------------------------

def save_app(app: str, fields: dict) -> dict:
    if app not in APPS or APPS[app].get("unavailable"):
        raise ValueError(f"unknown app {app!r}")
    # Partial update: a blank box keeps the value already saved, so a
    # saved secret never has to be pasted again just to change one field.
    existing = get_app_creds(app) or {}
    clean = {}
    for f in APPS[app]["fields"]:
        value = str(fields.get(f["key"], "") or "").strip()[:2000]
        clean[f["key"]] = value or str(existing.get(f["key"], "") or "")
    labels = {f["key"]: f["label"] for f in APPS[app]["fields"]}
    missing = [labels[k] for k in APPS[app]["required"] if not clean.get(k)]
    if missing:
        raise ValueError("Please fill in: " + ", ".join(missing) +
                         ". Then tap Save.")
    _ensure_tables()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO user_integrations (user_id, app, data_enc) VALUES (?,?,?) "
            "ON CONFLICT(user_id, app) DO UPDATE SET data_enc=excluded.data_enc, updated_at=CURRENT_TIMESTAMP",
            (current_user_id.get(), app, encrypt_text(json.dumps(clean))))
    return app_status(app)


def get_app_creds(app: str) -> dict | None:
    _ensure_tables()
    with get_connection() as conn:
        row = conn.execute("SELECT data_enc FROM user_integrations WHERE user_id=? AND app=?",
                           (current_user_id.get(), app)).fetchone()
    if not row:
        return None
    try:
        return json.loads(decrypt_text(row[0]))
    except Exception:
        return None


def delete_app(app: str) -> bool:
    _ensure_tables()
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM user_integrations WHERE user_id=? AND app=?",
                           (current_user_id.get(), app))
    return cur.rowcount > 0


def app_status(app: str) -> dict:
    meta = APPS[app]
    creds = get_app_creds(app) if not meta.get("unavailable") else None
    masked = {}
    if creds:
        for f in meta["fields"]:
            v = creds.get(f["key"], "")
            masked[f["key"]] = _mask(v) if (v and f["secret"]) else v
    return {"platform": app, "display_name": meta["display_name"],
            "configured": bool(creds), "own_configured": bool(creds),
            "source": "your saved key" if creds else "none",
            "source_label": ("Connected with your saved key" if creds
                             else "Not connected"),
            "unavailable": bool(meta.get("unavailable")),
            "fields": meta["fields"], "required": meta["required"],
            "values": masked,
            "guide": meta["guide"], "setup_url": meta["setup_url"]}


def list_apps() -> list[dict]:
    return [app_status(a) for a in APPS]


def test_app(app: str) -> dict:
    creds = get_app_creds(app)
    if not creds:
        return {"platform": app, "configured": False, "reachable": False,
                "status": "not_configured",
                "message": ("Save first: fill the boxes and tap Save, then "
                            "tap Test. Test only checks the saved key — "
                            "it does not use values you typed but did not save.")}
    labels = {f["key"]: f["label"] for f in APPS[app]["fields"]}
    missing = [labels[k] for k in APPS[app]["required"] if not creds.get(k)]
    if missing:
        return {"platform": app, "configured": False, "reachable": False,
                "status": "not_configured",
                "message": "Please fill in: " + ", ".join(missing) +
                           ". Tap Save, then Test."}
    try:
        if app == "whatsapp":
            r = _http_get(f"https://graph.facebook.com/v21.0/{creds['phone_number_id']}",
                          params={"fields": "display_phone_number,verified_name"},
                          headers={"Authorization": f"Bearer {creds['access_token']}"}, timeout=15)
            ok = r.status_code == 200
            msg = (f"WhatsApp is linked: {r.json().get('display_phone_number','')} "
                   f"({r.json().get('verified_name','')})") if ok else _friendly_http("WhatsApp (Meta)", r)
        elif app == "telegram":
            r = _http_get(f"https://api.telegram.org/bot{creds['bot_token']}/getMe", timeout=15)
            ok = r.status_code == 200 and r.json().get("ok")
            msg = f"Telegram bot is linked: @{r.json()['result'].get('username','')}" if ok else _friendly_http("Telegram", r)
        elif app == "gmail":
            r = _http_post("https://oauth2.googleapis.com/token", timeout=15, data={
                "client_id": creds["client_id"], "client_secret": creds["client_secret"],
                "refresh_token": creds["refresh_token"], "grant_type": "refresh_token"})
            ok = r.status_code == 200 and bool(r.json().get("access_token"))
            msg = "Gmail is linked. The token works." if ok else _friendly_http("Gmail (Google)", r)
        elif app in ("messenger", "instagram"):
            token = creds.get("page_access_token") or creds.get("access_token")
            r = _http_get("https://graph.facebook.com/v21.0/me",
                          params={"fields": "id,name", "access_token": token}, timeout=15)
            ok = r.status_code == 200
            msg = f"{APPS[app]['display_name']} is linked: {r.json().get('name','')}" if ok else _friendly_http(APPS[app]['display_name'], r)
        else:
            return {"platform": app, "configured": True, "reachable": False,
                    "status": "unavailable", "message": "This app cannot be linked."}
    except Exception as exc:
        detail = str(exc)
        for v in creds.values():
            if v and len(str(v)) > 6:
                detail = detail.replace(str(v), "***")
        return {"platform": app, "configured": True, "reachable": False,
                "status": "unreachable",
                "message": f"Could not connect to {APPS[app]['display_name']}. "
                           f"Check the server internet and try again. Detail: {detail[:200]}"}
    return {"platform": app, "configured": True, "reachable": bool(ok),
            "status": "reachable" if ok else "unreachable", "message": msg}


def whatsapp_send_test(to: str, message: str) -> dict:
    creds = get_app_creds("whatsapp")
    if not creds:
        raise ValueError("Link WhatsApp first.")
    r = _http_post(f"https://graph.facebook.com/v21.0/{creds['phone_number_id']}/messages",
                   headers={"Authorization": f"Bearer {creds['access_token']}"}, timeout=20,
                   json={"messaging_product": "whatsapp", "to": to,
                         "type": "text", "text": {"body": message}})
    return {"sent": r.status_code == 200, "status_code": r.status_code,
            "message": "Test message sent." if r.status_code == 200 else _friendly_http("WhatsApp (Meta)", r)}


# --- AI providers -------------------------------------------------------------

def save_provider(provider: str, api_key: str, model: str | None = None) -> dict:
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}")
    if not api_key.strip():
        if _provider_row(provider):
            return provider_status(provider)  # blank = keep saved key
        raise ValueError("Please paste your API key first, then tap Save.")
    model_clean = (model or PROVIDERS[provider]["default_model"]).strip()
    import re as _re
    if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", model_clean):
        raise ValueError("Model name looks wrong. Use the exact model name from the provider, e.g. gemini-2.0-flash.")
    _ensure_tables()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO user_ai_providers (user_id, provider, key_enc, model) VALUES (?,?,?,?) "
            "ON CONFLICT(user_id, provider) DO UPDATE SET key_enc=excluded.key_enc, model=excluded.model, updated_at=CURRENT_TIMESTAMP",
            (current_user_id.get(), provider, encrypt_text(api_key.strip()),
             model_clean))
    return provider_status(provider)


def _provider_row(provider: str):
    _ensure_tables()
    with get_connection() as conn:
        return conn.execute("SELECT key_enc, model FROM user_ai_providers WHERE user_id=? AND provider=?",
                            (current_user_id.get(), provider)).fetchone()


def delete_provider(provider: str) -> bool:
    _ensure_tables()
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM user_ai_providers WHERE user_id=? AND provider=?",
                           (current_user_id.get(), provider))
    if selected_provider() == provider:
        # Direct reset: select_provider("ollama") raises for non-owner
        # users, which crashed delete after the key was already gone.
        _ensure_tables()
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO user_ai_settings (user_id, selected_provider)"
                " VALUES (?, 'ollama') ON CONFLICT(user_id) DO UPDATE"
                " SET selected_provider='ollama'", (current_user_id.get(),))
    return cur.rowcount > 0


def provider_status(provider: str) -> dict:
    row = _provider_row(provider)
    meta = PROVIDERS[provider]
    return {"provider": provider, "display_name": meta["display_name"],
            "configured": bool(row),
            "key_masked": _mask(decrypt_text(row[0])) if row else "",
            "model": row[1] if row else meta["default_model"],
            "default_model": meta["default_model"],
            "key_url": meta["key_url"], "guide": meta["guide"]}


def list_providers() -> dict:
    return {"providers": [provider_status(p) for p in PROVIDERS],
            "selected": selected_provider(),
            "muse_note": ("You cannot log in to Muse inside this app. Muse has no login for other apps, "
                          "and sharing tokens is not allowed. Tap Open Muse (muse.ai) to use Muse. "
                          "Or add your own AI key here and chat will use it.")}


def selected_provider() -> str:
    _ensure_tables()
    with get_connection() as conn:
        row = conn.execute("SELECT selected_provider FROM user_ai_settings WHERE user_id=?",
                           (current_user_id.get(),)).fetchone()
    return row[0] if row else "ollama"


def select_provider(provider: str) -> str:
    if provider == "ollama":
        from services.brain import ollama_allowed
        if not ollama_allowed():
            raise ValueError(
                "Ollama is only for the owner, Yasir. Add your own "
                "Gemini, Claude or OpenAI API key instead.")
    if provider != "ollama" and provider not in PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}")
    _ensure_tables()
    with get_connection() as conn:
        conn.execute("INSERT INTO user_ai_settings (user_id, selected_provider) VALUES (?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET selected_provider=excluded.selected_provider",
                     (current_user_id.get(), provider))
    return provider


def test_provider(provider: str) -> dict:
    row = _provider_row(provider)
    if not row:
        return {"provider": provider, "configured": False, "reachable": False,
                "message": "First save your API key."}
    key = decrypt_text(row[0])
    try:
        if provider == "anthropic":
            r = _http_get("https://api.anthropic.com/v1/models", timeout=15,
                          headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
        elif provider == "openai":
            r = _http_get("https://api.openai.com/v1/models", timeout=15,
                          headers={"Authorization": f"Bearer {key}"})
        else:
            r = _http_get("https://generativelanguage.googleapis.com/v1beta/models",
                          params={"key": key}, timeout=15)
        ok = r.status_code == 200
        return {"provider": provider, "configured": True, "reachable": ok,
                "message": "Your API key works." if ok else _friendly_http(PROVIDERS[provider]['display_name'], r)}
    except Exception as exc:
        return {"provider": provider, "configured": True, "reachable": False,
                "message": f"Could not connect: {exc}"}


def provider_chat(message: str, history: list[dict] | None = None) -> dict | None:
    """Selected provider se jawab, warna None (caller Ollama fallback karega)."""
    from services.brain_profile import safety_refusal
    refusal = safety_refusal(message)
    if refusal:
        return {"reply": refusal, "source": "safety", "model": "guardrail",
                "intent": "refusal", "tool": None, "confidence": 1.0,
                "memory_used": False, "memory_ids": []}
    provider = selected_provider()
    if provider == "ollama":
        return None
    row = _provider_row(provider)
    if not row:
        return None
    key, model = decrypt_text(row[0]), row[1]
    from services.brain import _current_user_note, _kids_note
    system = ("You are Digital You, owned by Yasir (loly). Simple words. "
              + _current_user_note() + _kids_note() + " "
              + FORMAT_INSTRUCTIONS)
    turns = [{"role": t["role"], "content": str(t["content"])}
             for t in (history or []) if t.get("role") in ("user", "assistant")][-10:]
    try:
        if provider == "anthropic":
            r = _http_post("https://api.anthropic.com/v1/messages", timeout=120,
                           headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                           json={"model": model, "max_tokens": 1024, "system": system,
                                 "messages": turns + [{"role": "user", "content": message}]})
            data = r.json()
            reply = "".join(b.get("text", "") for b in data.get("content", []))
            usage = data.get("usage", {})
        elif provider == "openai":
            r = _http_post("https://api.openai.com/v1/chat/completions", timeout=120,
                           headers={"Authorization": f"Bearer {key}"},
                           json={"model": model,
                                 "messages": [{"role": "system", "content": system}] + turns + [{"role": "user", "content": message}]})
            data = r.json()
            reply = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
        else:
            contents = [{"role": "model" if t["role"] == "assistant" else "user",
                         "parts": [{"text": t["content"]}]} for t in turns]
            contents.append({"role": "user", "parts": [{"text": message}]})
            r = _http_post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                           params={"key": key}, timeout=120, json={"contents": contents, "systemInstruction": {"parts": [{"text": system}]}})
            data = r.json()
            reply = data["candidates"][0]["content"]["parts"][0]["text"]
            usage = data.get("usageMetadata", {})
        if r.status_code != 200 or not reply:
            return {"error": _friendly_http(PROVIDERS[provider]['display_name'], r)}
        return {"reply": reply, "source": provider, "model": model,
                "intent": "general_chat", "tool": None, "confidence": 1.0,
                "memory_used": False, "memory_ids": [], "usage": usage}
    except Exception as exc:
        detail = str(exc).replace(key, "***") if key else str(exc)
        return {"error": f"{PROVIDERS[provider]['display_name']} fail: {detail[:200]}"}
