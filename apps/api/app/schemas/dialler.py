from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# ── DNC ───────────────────────────────────────────────────────────────────────


class DNCEntryCreate(BaseModel):
    phone: str
    reason: str | None = None


class DNCEntryRead(BaseModel):
    id: uuid.UUID
    phone: str
    source: str
    reason: str | None
    added_by_user_id: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Disposition codes ─────────────────────────────────────────────────────────


class DispositionCodeCreate(BaseModel):
    code: str = Field(max_length=40)
    label: str = Field(max_length=100)
    is_default: bool = False
    triggers_dnc: bool = False
    retry_after_min: int | None = None
    max_retries: int = 0
    sort_order: int = 0


class DispositionCodeUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=100)
    is_default: bool | None = None
    triggers_dnc: bool | None = None
    retry_after_min: int | None = None
    max_retries: int | None = None
    sort_order: int | None = None


class DispositionCodeRead(BaseModel):
    id: uuid.UUID
    code: str
    label: str
    is_default: bool
    triggers_dnc: bool
    retry_after_min: int | None
    max_retries: int
    sort_order: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Campaign sessions ─────────────────────────────────────────────────────────


class SessionCreate(BaseModel):
    campaign_id: uuid.UUID


class SessionAction(BaseModel):
    action: Literal["pause", "resume", "end"]


class SessionRead(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    agent_user_id: uuid.UUID
    status: str
    started_at: datetime
    ended_at: datetime | None
    last_active_at: datetime

    model_config = {"from_attributes": True}


class AgentStateRead(BaseModel):
    session_id: str | None = None
    campaign_id: str | None = None
    status: str | None = None
    current_campaign_call_id: str | None = None
    current_contact_name: str | None = None
    current_contact_phone: str | None = None
    # Redis hash merge semantics store "" for not-yet-known — coerce it to None
    # so the API contract is real, not a convention consumers must remember.
    # call_id keys the ACW ai-notes poll (AD-4, Story 2.3).
    current_call_id: str | None = None
    current_contact_id: str | None = None

    @field_validator("current_call_id", "current_contact_id", mode="before")
    @classmethod
    def _empty_to_none(cls, v: str | None) -> str | None:
        return v or None


# ── Disposition submission ────────────────────────────────────────────────────


class DispositionSubmit(BaseModel):
    code: str = Field(max_length=40)
    note: str | None = Field(default=None, max_length=500)
    scheduled_callback_at: datetime | None = None  # required when code == 'callback_requested'


# ── Supervisor monitoring ─────────────────────────────────────────────────────


class MonitorCreate(BaseModel):
    mode: Literal["listen", "whisper", "barge"]


class MonitorUpdate(BaseModel):
    mode: Literal["listen", "whisper", "barge"]


# ── Dashboard snapshot ────────────────────────────────────────────────────────


class AgentSessionSnapshot(BaseModel):
    session_id: str
    agent_user_id: str
    campaign_id: str
    session_status: str
    agent_status: str | None
    current_campaign_call_id: str | None
    campaign_stats: dict


# ── Import results ────────────────────────────────────────────────────────────


class ContactUploadResult(BaseModel):
    total_rows: int
    imported: int
    updated: int = 0
    unchanged: int = 0
    skipped_invalid_phone: int
    skipped_dnc: int
    skipped_duplicate: int
    errors: list[str]
