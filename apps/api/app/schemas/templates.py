from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped


class TemplateCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: str = Field(min_length=1, max_length=60)
    body: str = Field(min_length=1)
    language: str = "en"
    provider_template_name: str | None = None
    variables: dict = Field(default_factory=dict)


class TemplateRead(Timestamped):
    organization_id: uuid.UUID
    name: str
    kind: str
    channel_type: str
    language: str
    provider_template_name: str | None = None
    body: str
    variables: dict
    status: str


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    template_id: uuid.UUID | None = None
    audience_filter: dict = Field(default_factory=dict)
    scheduled_at: datetime | None = None


class CampaignRead(Timestamped):
    organization_id: uuid.UUID
    template_id: uuid.UUID | None = None
    name: str
    audience_filter: dict
    status: str
    scheduled_at: datetime | None = None
    sent_at: datetime | None = None
