from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Konnexa API"
    environment: str = "local"
    api_cors_origins: str = Field(default="http://localhost:3000")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/konnexa"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = Field(default="change-me-in-production-use-a-long-random-string")
    jwt_algorithm: str = "HS256"
    jwt_expiry_hours: int = 8

    api_base_url: str = "http://localhost:8000"  # public-facing URL for Twilio webhooks

    azure_service_bus_connection_string: str | None = None
    azure_service_bus_workflow_queue: str = "konnexa-workflows"
    azure_service_bus_dialler_queue: str = "konnexa-dialler-retries"
    azure_key_vault_url: str | None = None
    applicationinsights_connection_string: str | None = None

    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_api_key_sid: str | None = None       # API Key SID (SK...) for signing Access Tokens
    twilio_api_key_secret: str | None = None    # API Key Secret
    twilio_twiml_app_sid: str | None = None     # TwiML App SID for browser Voice SDK
    twilio_from_number: str | None = None       # Twilio number used as outbound caller ID
    twilio_validate_webhooks: bool = False      # enable in production


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
