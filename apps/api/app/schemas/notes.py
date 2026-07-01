from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped


class NoteCreate(BaseModel):
    body: str = Field(min_length=1)
    contact_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None


class NoteRead(Timestamped):
    organization_id: uuid.UUID
    contact_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    author_user_id: uuid.UUID | None = None
    body: str
