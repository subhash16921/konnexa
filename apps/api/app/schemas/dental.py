from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped


class AppointmentCreate(BaseModel):
    contact_id: uuid.UUID
    appointment_type: str = "consultation"
    starts_at: datetime
    ends_at: datetime | None = None
    provider_name: str | None = Field(default=None, max_length=140)
    location: str | None = Field(default=None, max_length=140)


class AppointmentStatusUpdate(BaseModel):
    status: str


class AppointmentRead(Timestamped):
    organization_id: uuid.UUID
    contact_id: uuid.UUID
    external_appointment_id: str | None = None
    appointment_type: str
    status: str
    starts_at: datetime
    ends_at: datetime | None = None
    provider_name: str | None = None
    location: str | None = None

