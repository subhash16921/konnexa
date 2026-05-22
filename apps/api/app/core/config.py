from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Konnexa API"
    environment: str = "local"
    # Comma-separated list of allowed CORS origins, e.g. "http://localhost:3000,https://app.example.com"
    api_cors_origins: str = Field(default="http://localhost:3000")

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.api_cors_origins.split(",") if o.strip()]

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/konnexa"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = Field(default="change-me-in-production-use-a-long-random-string")
    jwt_algorithm: str = "HS256"
    jwt_expiry_hours: int = 8

    azure_service_bus_connection_string: str | None = None
    azure_service_bus_workflow_queue: str = "konnexa-workflows"
    azure_key_vault_url: str | None = None
    applicationinsights_connection_string: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

