from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped


class ConversationCreate(BaseModel):
    contact_id: uuid.UUID
    channel_type: str = "whatsapp"
    # Multi-number orgs: which number to send from. Omitted = the org's
    # first active account for the channel (single-number orgs unaffected).
    channel_account_id: uuid.UUID | None = None
    subject: str | None = Field(default=None, max_length=180)
    priority: str = "normal"


class ConversationUpdate(BaseModel):
    status: str | None = None
    priority: str | None = None
    subject: str | None = Field(default=None, max_length=180)
    assigned_to_user_id: uuid.UUID | None = None


class ConversationRead(Timestamped):
    organization_id: uuid.UUID
    contact_id: uuid.UUID
    contact_display_name: str | None = None
    channel_type: str
    subject: str | None = None
    status: str
    priority: str
    last_message_at: datetime | None = None
    assigned_to_user_id: uuid.UUID | None = None


class MessageCreate(BaseModel):
    conversation_id: uuid.UUID
    body: str = Field(min_length=1)
    direction: Literal["inbound", "outbound"] = "outbound"
    message_type: str = "text"


class MessageRead(Timestamped):
    organization_id: uuid.UUID
    conversation_id: uuid.UUID
    direction: str
    channel_type: str
    message_type: str
    body: str | None
    status: str
    sent_at: datetime | None = None
