from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

# The renderer substitutes exactly these; anything else in braces stays literal.
ALLOWED_TITLE_PLACEHOLDERS = ("{name}", "{phone}", "{source}")
_BRACE_TOKEN_RE = re.compile(r"\{[^{}]*\}")


class LeadAutomationTask(BaseModel):
    # extra="forbid": a typo like {"enable": true} must 422, not silently no-op.
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    # Rendered with {name} {phone} {source}; unknown text stays literal.
    title: str = Field(default="Follow up with {name}", min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def _only_bare_placeholders(cls, v: str) -> str:
        # Reject format specs / positional fields ({name:>999}, {0}, {name!r}):
        # the runtime renderer treats them as literal text, so accepting them
        # here would only ever produce a title the admin didn't intend.
        bad = [t for t in _BRACE_TOKEN_RE.findall(v) if t not in ALLOWED_TITLE_PLACEHOLDERS]
        if bad:
            raise ValueError(
                f"unsupported placeholders {bad}; only "
                f"{', '.join(ALLOWED_TITLE_PLACEHOLDERS)} are substituted"
            )
        return v


class LeadAutomation(BaseModel):
    """Automation contract stored in lead_webhooks.automation (Story 3.2).

    Validated at config create; executed post-ingestion for newly created
    contacts only. 3.1 rows stored `{}`, which parses to all-off.
    """

    model_config = ConfigDict(extra="forbid")

    task: LeadAutomationTask | None = None
    campaign_id: uuid.UUID | None = None

    def to_stored(self) -> dict:
        data = self.model_dump(mode="json", exclude_none=True)
        # Don't persist an all-default disabled task block.
        if data.get("task") == {"enabled": False, "title": LeadAutomationTask().title}:
            data.pop("task")
        return data


class LeadWebhookCreate(BaseModel):
    # ≤72 chars so the derived contact source "webhook:<name>" fits contacts.source (80).
    name: str = Field(min_length=1, max_length=72)
    field_mapping: dict[str, str] = Field(default_factory=dict)
    automation: LeadAutomation = Field(default_factory=LeadAutomation)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        cleaned = "".join(ch for ch in v if ch.isprintable()).strip()
        if not cleaned:
            raise ValueError("name must contain printable characters")
        return cleaned

    @field_validator("field_mapping")
    @classmethod
    def _mapping_must_yield_phone(cls, v: dict[str, str]) -> dict[str, str]:
        if not v:
            return v  # empty mapping uses the built-in default key aliases
        targets = [t.strip() for t in v.values()]
        if any(not t for t in targets):
            # An empty target would write contact.metadata[""] on every delivery.
            raise ValueError("field_mapping targets must be non-empty")
        if "phone" not in targets:
            # Without a phone target every delivery would 422 — a config-time
            # mistake that must fail at create, not brick the webhook silently.
            raise ValueError("field_mapping must map some payload key to 'phone'")
        duplicates = {t for t in targets if targets.count(t) > 1}
        if duplicates:
            raise ValueError(f"field_mapping maps multiple payload keys to: {sorted(duplicates)}")
        return v


class LeadWebhookCreated(BaseModel):
    id: str
    name: str
    url: str
    # Raw bearer token — returned exactly once; only its sha256 hash is stored.
    token: str
    field_mapping: dict[str, str]
    automation: dict
    created_at: datetime


class LeadInboundResult(BaseModel):
    contact_id: str
    created: bool


class LeadWebhookRead(BaseModel):
    """List/read shape — deliberately excludes token material (NFR-1)."""

    id: str
    name: str
    field_mapping: dict[str, str]
    automation: dict
    last_delivery_at: datetime | None
    last_delivery_status: str | None
    created_at: datetime


class LeadDeliveryRead(BaseModel):
    id: str
    received_at: datetime
    status: str
    error: str | None
    raw_payload: dict
