"""Configuration — Phase 1. Local-only settings, read from env / .env. No secrets."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    brain_max_history: int = 10
    chat_timeout_seconds: float = 60.0
    database_url: str = "sqlite:///./storage/digital_you.db"
    storage_dir: str = "./storage"
    host: str = "0.0.0.0"
    port: int = 8000


settings = Settings()
