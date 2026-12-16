"""Configuration — Phase 1. Local-only settings, read from env / .env. No secrets."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Multi-user login. When true, every /api/* data endpoint needs a
    # Bearer session token (register/login stay open). Set AUTH_REQUIRED=true
    # on the deployed backend; tests/local default keeps legacy access.
    auth_required: bool = False
    # Registration lock: open | invite | closed. Empty = invite when
    # AUTH_REQUIRED is on (production), open for local tests/dev.
    # First account ever = owner, always approved. Invite mode: valid
    # INVITE_CODE approves instantly, otherwise account waits for
    # owner approval in the app (Settings -> Pending accounts).
    registration_mode: str = ""
    invite_code: str = ""
    owner_username: str = "yasir"
    # HTTPS: set when Caddy/reverse proxy serves the app, e.g.
    # PUBLIC_BASE_URL=https://digitalyou.example.com (docs/HTTPS.md)
    public_base_url: str = ""
    # Auto-update check (app compares with its own version).
    app_latest_version: str = "1.4.2"
    app_download_url: str = "https://github.com/netflixbaba57-hub/digital-you/actions"
    app_update_notes: str = "Fast chat, call mode, vault, expenses, admin, Ollama owner-only."
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    owner_name: str = "Yasir"  # app owner (nickname loly)
    owner_nickname: str = "loly"
    brain_max_history: int = 10
    chat_timeout_seconds: float = 60.0
    # Voice (Phase 3). faster-whisper model name ("tiny"/"base"/"small") and
    # Piper voice model (.onnx filename under storage/voices/, or full path).
    voice_stt_model: str = "tiny"
    voice_tts_model: str = "en_US-lessac-medium.onnx"
    # Urdu Piper voice (ur_PK-fasih-medium, MIT, rhasspy/piper-voices).
    # Download: python scripts/download_urdu_voice.py
    voice_tts_model_ur: str = "ur_PK-fasih-medium.onnx"
    voice_language: str = "auto"  # auto | en | ur
    # Relative to storage_dir, or an absolute path.
    voice_upload_dir: str = "uploads"
    voice_max_upload_mb: int = 25
    # Video (Phase 6). Uploads: relative to storage_dir, or absolute.
    video_upload_dir: str = "videos"
    video_max_upload_mb: int = 100
    # Advanced intelligence (Phase 9). Documents: .txt/.md only, text
    # extraction only — PDFs are refused honestly, never parsed.
    document_upload_dir: str = "documents"
    document_max_upload_mb: int = 10
    task_max_steps: int = 6
    # Communication integrations (Phase 7) — official APIs only, all
    # credentials from .env, never committed. Sending is OFF by default
    # on every platform (``*_enabled``); see docs/PHASE-7.md.
    # Audit log stores no message bodies unless this is explicitly true.
    integrations_audit_log_bodies: bool = False
    # WhatsApp Business Cloud API (Meta Graph API).
    whatsapp_enabled: bool = False
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_api_version: str = "v21.0"
    # Telegram Bot API (@BotFather token).
    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    # Gmail API (OAuth 2.0). Access token is optional — when absent the
    # refresh token is exchanged for one at call time.
    gmail_enabled: bool = False
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_refresh_token: str = ""
    gmail_access_token: str = ""
    # Facebook Messenger Platform + Instagram Messaging API (Graph API).
    messenger_enabled: bool = False
    facebook_page_access_token: str = ""
    facebook_page_id: str = ""
    facebook_api_version: str = "v21.0"
    instagram_enabled: bool = False
    instagram_access_token: str = ""
    instagram_account_id: str = ""
    database_url: str = "sqlite:///./storage/digital_you.db"
    # Memory (Phase 5). Local hashing embeddings: duplicate threshold
    # (cosine >= this merges instead of storing twice) and search
    # threshold (below this a memory is not returned for a query).
    memory_duplicate_threshold: float = 0.85
    memory_search_threshold: float = 0.20
    memory_embedding_dim: int = 256
    # Security (Phase 10). Fernet key for encryption at rest: either set
    # DIGITAL_YOU_KEY in .env (generate one — see docs/PHASE-10.md) or
    # leave empty and the backend generates storage/.digital-you.key
    # (0600) on first use. Never commit the key or the key file.
    digital_you_key: str = ""
    # Rate limiting for the sensitive endpoints (security / chat /
    # backup / erase): max requests per IP per window.
    rate_limit_max_requests: int = 300
    rate_limit_window_seconds: int = 60
    # TTL (seconds) for the in-memory caches of /api/status and memory
    # search. Writes invalidate the memory cache; a few seconds of
    # staleness on status is harmless (it is the user's own local data).
    security_cache_ttl_seconds: int = 5
    # Largest request body the backend accepts (video uploads are up to
    # VIDEO_MAX_UPLOAD_MB, so this must stay above that).
    max_request_bytes: int = 110 * 1024 * 1024
    storage_dir: str = "./storage"
    host: str = "0.0.0.0"
    port: int = 1123


settings = Settings()
