from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped


class CallCreate(BaseModel):
    contact_id: uuid.UUID | None = None
    channel_account_id: uuid.UUID | None = None
    direction: Literal["inbound", "outbound"] = "outbound"
    call_type: str = "pstn"
    to_number: str | None = Field(default=None, max_length=40)
    from_number: str | None = Field(default=None, max_length=40)


class CallRead(Timestamped):
    organization_id: uuid.UUID
    contact_id: uuid.UUID | None = None
    channel_account_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    direction: str
    call_type: str
    status: str
    from_number: str | None = None
    to_number: str | None = None
    twilio_call_sid: str | None = None
    duration_seconds: int | None = None
    recording_url: str | None = None
    started_at: datetime | None = None
    answered_at: datetime | None = None
    ended_at: datetime | None = None
    disposition: str | None = None
    notes: str | None = None
    contact_name: str | None = None
    ai_summary: str | None = None
    agent_user_id: uuid.UUID | None = None


class CallStatusUpdate(BaseModel):
    status: str
    duration_seconds: int | None = None
    recording_url: str | None = None
    recording_sid: str | None = None
    ended_at: datetime | None = None
