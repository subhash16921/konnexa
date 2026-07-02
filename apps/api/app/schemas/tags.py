from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped

TAG_COLORS = ("slate", "cyan", "emerald", "rose", "orange")


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: str = "slate"


class TagRead(Timestamped):
    organization_id: uuid.UUID
    name: str
    color: str


class ContactTagAdd(BaseModel):
    tag_id: uuid.UUID
