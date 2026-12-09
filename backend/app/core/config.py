"""Configuration management for ARGON AGENT."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.paths import ensure_runtime_directories, get_env_file_path

# Load .env before settings initialization if present
_env_path = get_env_file_path()
if _env_path.exists():
    load_dotenv(_env_path, override=False)


class Settings(BaseSettings):
    """Application settings loaded from environment variables and defaults."""

    model_config = SettingsConfigDict(
        env_file=str(_env_path) if _env_path.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    argon_host: str = Field(default="127.0.0.1", alias="ARGON_HOST")
    argon_port: int = Field(default=8765, alias="ARGON_PORT")
    argon_env: str = Field(default="development", alias="ARGON_ENV")

    # Local AI (Ollama)
    ollama_base_url: str = Field(default="http://127.0.0.1:11434", alias="OLLAMA_BASE_URL")
    default_local_model: str = Field(default="qwen2.5:3b", alias="DEFAULT_LOCAL_MODEL")

    # Cloud AI (OpenAI-compatible)
    cloud_ai_enabled: bool = Field(default=False, alias="CLOUD_AI_ENABLED")
    cloud_api_base_url: str = Field(default="https://api.openai.com/v1", alias="CLOUD_API_BASE_URL")
    cloud_api_key: str = Field(default="", alias="CLOUD_API_KEY")
    default_cloud_model: str = Field(default="gpt-4o-mini", alias="DEFAULT_CLOUD_MODEL")
    cloud_provider_name: str = Field(default="OpenAI", alias="CLOUD_PROVIDER_NAME")

    # Routing
    ai_mode: Literal["auto", "local", "cloud"] = Field(default="auto", alias="AI_MODE")

    # Privacy & Security
    allow_cloud_file_context: bool = Field(default=False, alias="ALLOW_CLOUD_FILE_CONTEXT")
    require_confirmation_for_sensitive: bool = Field(
        default=True, alias="REQUIRE_CONFIRMATION_FOR_SENSITIVE"
    )

    # Telegram
    telegram_enabled: bool = Field(default=False, alias="TELEGRAM_ENABLED")
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", alias="TELEGRAM_CHAT_ID")
    telegram_allowed_user_ids: str = Field(default="", alias="TELEGRAM_ALLOWED_USER_IDS")
    telegram_rate_limit_per_min: int = Field(default=20, alias="TELEGRAM_RATE_LIMIT_PER_MIN")

    # Hidden Web Admin Panel Auth
    admin_username: str = Field(default="admin", alias="ADMIN_USERNAME")
    admin_password: str = Field(default="", alias="ADMIN_PASSWORD")
    admin_session_secret: str = Field(default="", alias="ADMIN_SESSION_SECRET")


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    ensure_runtime_directories()
    return Settings()


def reload_settings() -> Settings:
    """Clear settings cache and reload from environment / .env."""
    env_path = get_env_file_path()
    if env_path.exists():
        load_dotenv(env_path, override=False)
    get_settings.cache_clear()
    return get_settings()


def mask_secret(value: str) -> str:
    """Mask sensitive tokens/keys for safe display in APIs and logs."""
    if not value or value.startswith("YOUR_"):
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def update_env_values(updates: dict[str, str]) -> Path:
    """Safely update or insert key-value pairs in the active .env file."""
    env_path = get_env_file_path()
    env_path.parent.mkdir(parents=True, exist_ok=True)
    existing_lines: list[str] = []
    if env_path.exists():
        existing_lines = env_path.read_text(encoding="utf-8").splitlines()

    remaining = dict(updates)
    new_lines: list[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key, _ = line.split("=", 1)
        key_clean = key.strip()
        if key_clean in remaining:
            val = remaining.pop(key_clean)
            os.environ[key_clean] = val
            new_lines.append(f"{key_clean}={val}")
        else:
            new_lines.append(line)

    for key_clean, val in remaining.items():
        os.environ[key_clean] = val
        new_lines.append(f"{key_clean}={val}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    reload_settings()
    return env_path
