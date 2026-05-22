from __future__ import annotations

from pydantic import BaseModel, Field


class WebhookAccepted(BaseModel):
    id: str
    status: str = Field(default="received")

