"""Configuration — Phase 1. Local-only settings, read from env / .env. No secrets."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    database_url: str = "sqlite:///./storage/digital_you.db"
    storage_dir: str = "./storage"
    host: str = "0.0.0.0"
    port: int = 8000


settings = Settings()
