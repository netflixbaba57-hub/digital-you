"""Configuration — Phase 1. Local-only settings, read from env / .env. No secrets."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    brain_max_history: int = 10
    chat_timeout_seconds: float = 60.0
    # Voice (Phase 3). faster-whisper model name ("tiny"/"base"/"small") and
    # Piper voice model (.onnx filename under storage/voices/, or full path).
    voice_stt_model: str = "tiny"
    voice_tts_model: str = "en_US-lessac-medium.onnx"
    # Relative to storage_dir, or an absolute path.
    voice_upload_dir: str = "uploads"
    voice_max_upload_mb: int = 25
    # Video (Phase 6). Uploads: relative to storage_dir, or absolute.
    video_upload_dir: str = "videos"
    video_max_upload_mb: int = 100
    database_url: str = "sqlite:///./storage/digital_you.db"
    # Memory (Phase 5). Local hashing embeddings: duplicate threshold
    # (cosine >= this merges instead of storing twice) and search
    # threshold (below this a memory is not returned for a query).
    memory_duplicate_threshold: float = 0.85
    memory_search_threshold: float = 0.20
    memory_embedding_dim: int = 256
    storage_dir: str = "./storage"
    host: str = "0.0.0.0"
    port: int = 8000


settings = Settings()
