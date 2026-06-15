"""Configuration for the IntraMind Prompt Registry service."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings loaded from ``PROMPT_REGISTRY_*`` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="PROMPT_REGISTRY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = (
        "postgresql+asyncpg://intramind_prompt_registry:"
        "intramind_prompt_registry@localhost:5433/intramind_prompt_registry"
    )
    admin_api_key: str | None = None
    service_api_key: str | None = None
    auth_dev_mode: bool = False
    cors_allowed_origins: str = ""
    auto_create_schema: bool = False
    ai_agent_src_path: str = "../ai-agent/src"

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_allowed_origins.split(",")]
        return [origin for origin in origins if origin]


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings object for this process."""

    return Settings()
