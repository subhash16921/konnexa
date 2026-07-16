from __future__ import annotations

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_JWT_SECRET = "change-me-in-production-use-a-long-random-string"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Konnexa API"
    environment: str = "local"
    api_cors_origins: str = Field(default="http://localhost:3000")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/konnexa"
    # Passwordless Postgres (Azure Flexible Server + Entra). When azure_postgres_host
    # is set, the engine authenticates with a managed-identity token instead of
    # database_url (the password URL is kept as a transition fallback).
    azure_postgres_host: str | None = None
    azure_postgres_user: str | None = None  # the managed identity name = Entra login
    azure_postgres_db: str = "konnexa"
    azure_postgres_port: int = 5432
    redis_url: str = "redis://localhost:6379/0"
    # Passwordless Redis (Azure Managed Redis + Entra). When azure_redis_host is set,
    # the client authenticates with a managed-identity token instead of redis_url.
    azure_redis_host: str | None = None
    azure_redis_port: int = 10000
    azure_redis_object_id: str | None = None  # MI object id — used as the Entra username

    jwt_secret_key: str = Field(default=_DEFAULT_JWT_SECRET)
    jwt_algorithm: str = "HS256"
    jwt_expiry_hours: int = 8

    @model_validator(mode="after")
    def _enforce_secure_config(self) -> Settings:
        """Fail fast in deployed environments rather than run with insecure defaults."""
        if self.environment not in {"local", "test"} and self.jwt_secret_key == _DEFAULT_JWT_SECRET:
            raise ValueError(
                "JWT_SECRET_KEY must be set to a strong secret in non-local environments "
                "(it is still the built-in placeholder)."
            )
        return self

    api_base_url: str = "http://localhost:8000"  # public-facing URL for Twilio webhooks

    azure_service_bus_connection_string: str | None = None
    azure_service_bus_namespace: str | None = None  # FQDN — managed-identity auth (preferred)
    azure_service_bus_workflow_queue: str = "konnexa-workflows"
    azure_service_bus_dialler_queue: str = "konnexa-dialler-retries"
    azure_key_vault_url: str | None = None
    applicationinsights_connection_string: str | None = None

    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_api_key_sid: str | None = None  # API Key SID (SK...) for signing Access Tokens
    twilio_api_key_secret: str | None = None  # API Key Secret
    twilio_twiml_app_sid: str | None = None  # TwiML App SID for browser Voice SDK
    twilio_from_number: str | None = None  # Twilio number used as outbound caller ID
    twilio_validate_webhooks: bool = False  # enable in production

    # Speech-to-text (AI call notes — AD-5). Provider swappable by settings; the
    # default is provisional pending the measured bake-off (story 2.1, MEMLOG).
    stt_provider: str = "sarvam"  # "sarvam" | "deepgram"
    sarvam_api_key: str | None = None  # Key Vault: sarvam-api-key → env SARVAM_API_KEY
    deepgram_api_key: str | None = None  # Key Vault: deepgram-api-key → env DEEPGRAM_API_KEY
    # Per-attempt deadline, incl. Sarvam batch-job polling
    stt_timeout_seconds: int = Field(default=120, ge=1)

    # AI call notes LLM (AD-5). Model default is the PRD-approved cost envelope
    # decision — swappable by settings, not by code.
    anthropic_api_key: str | None = None  # Key Vault: anthropic-api-key → env ANTHROPIC_API_KEY
    ai_notes_model: str = "claude-haiku-4-5"
    # Staff alert when an org's estimated AI spend crosses this in a calendar
    # month (NFR-5); fires once per org per month.
    ai_spend_alert_inr: int = 2000

    # Call recordings on Twilio are deleted after this many days (policy
    # decision 2026-07-15: one year — QA/dispute window, DPDP-defensible).
    recording_retention_days: int = 365

    # Delay between campaign message sends: Twilio long-codes sustain about
    # 1 msg/sec; faster risks carrier filtering. 0 in tests.
    campaign_send_pacing_seconds: float = 1.0

    # SlowAPI toggle — e2e servers disable it (a full suite registers many
    # orgs from one IP in under a minute and trips the 5/min register limit).
    rate_limit_enabled: bool = True

    # Zoho SMTP — org approval email notifications
    smtp_host: str = "smtppro.zoho.in"
    smtp_port: int = 587
    smtp_user: str = "noreply@getkonnexa.com"
    smtp_password: str | None = None  # Key Vault: zoho-smtp-password → env SMTP_PASSWORD
    approval_notification_email: str = "subhash1692@gmail.com"
    platform_admin_url: str = "https://app.getkonnexa.com/platform-admin"
    # Customer web app base URL — used to build links in emails (owner invites).
    web_base_url: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
