from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped


class TaskCreate(BaseModel):
    contact_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    assigned_to_user_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=220)
    priority: str = "normal"
    due_at: datetime | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=220)
    priority: str | None = None
    status: str | None = None
    due_at: datetime | None = None
    assigned_to_user_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None


class TaskStatusUpdate(BaseModel):
    status: str


class TaskRead(Timestamped):
    organization_id: uuid.UUID
    contact_id: uuid.UUID | None = None
    contact_display_name: str | None = None
    conversation_id: uuid.UUID | None = None
    assigned_to_user_id: uuid.UUID | None = None
    title: str
    status: str
    priority: str
    due_at: datetime | None = None
    completed_at: datetime | None = None
