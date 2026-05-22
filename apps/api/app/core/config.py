from __future__ import annotations

from functools import lru_cache

from pydantic import AnyHttpUrl, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Konnexa API"
    environment: str = "local"
    api_cors_origins: list[AnyHttpUrl] = Field(default_factory=list)

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/konnexa"
    redis_url: str = "redis://localhost:6379/0"

    azure_service_bus_connection_string: str | None = None
    azure_service_bus_workflow_queue: str = "konnexa-workflows"
    azure_key_vault_url: str | None = None
    applicationinsights_connection_string: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

