from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import Timestamped


class TemplateCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: str = Field(min_length=1, max_length=60)
    body: str = Field(min_length=1)
    language: str = "en"
    provider_template_name: str | None = None
    variables: dict = Field(default_factory=dict)
    dlt_template_id: str | None = Field(default=None, max_length=40)
    dlt_header: str | None = Field(default=None, max_length=40)


class TemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    body: str | None = Field(default=None, min_length=1)
    language: str | None = None
    provider_template_name: str | None = None
    variables: dict | None = None
    dlt_template_id: str | None = Field(default=None, max_length=40)
    dlt_header: str | None = Field(default=None, max_length=40)


class TemplateRead(Timestamped):
    organization_id: uuid.UUID
    name: str
    kind: str
    channel_type: str
    language: str
    provider_template_name: str | None = None
    body: str
    variables: dict
    dlt_template_id: str | None = None
    dlt_header: str | None = None
    status: str


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    template_id: uuid.UUID | None = None
    channel_account_id: uuid.UUID | None = None
    audience_filter: dict = Field(default_factory=dict)
    scheduled_at: datetime | None = None
    campaign_type: str = "whatsapp"
    calling_hours_start: time | None = None
    calling_hours_end: time | None = None
    campaign_timezone: str | None = None
    max_daily_attempts: int = 3
    acw_timeout_seconds: int = 30
    amd_enabled: bool = False
    voicemail_recording_url: str | None = None

    @model_validator(mode="after")
    def calling_hours_order(self) -> Self:
        if self.calling_hours_start and self.calling_hours_end:
            if self.calling_hours_start >= self.calling_hours_end:
                raise ValueError("calling_hours_start must be before calling_hours_end")
        return self


class CampaignUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    channel_account_id: uuid.UUID | None = None
    calling_hours_start: time | None = None
    calling_hours_end: time | None = None
    campaign_timezone: str | None = None
    max_daily_attempts: int | None = None
    acw_timeout_seconds: int | None = None
    amd_enabled: bool | None = None
    voicemail_recording_url: str | None = None

    @model_validator(mode="after")
    def calling_hours_order(self) -> Self:
        if self.calling_hours_start and self.calling_hours_end:
            if self.calling_hours_start >= self.calling_hours_end:
                raise ValueError("calling_hours_start must be before calling_hours_end")
        return self


class CampaignStatusUpdate(BaseModel):
    status: str = Field(min_length=1, max_length=40)


class CampaignRead(Timestamped):
    organization_id: uuid.UUID
    template_id: uuid.UUID | None = None
    channel_account_id: uuid.UUID | None = None
    name: str
    campaign_type: str
    audience_filter: dict
    status: str
    scheduled_at: datetime | None = None
    sent_at: datetime | None = None
    calling_hours_start: time | None = None
    calling_hours_end: time | None = None
    campaign_timezone: str | None = None
    max_daily_attempts: int
    acw_timeout_seconds: int
    amd_enabled: bool
    voicemail_recording_url: str | None = None


class CampaignRecipientRead(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    display_name: str | None
    phone: str | None
    status: str
    attempt_count: int
    daily_attempt_count: int
    is_dnc: bool
    last_attempt_at: datetime | None
    disposition_code: str | None = None
