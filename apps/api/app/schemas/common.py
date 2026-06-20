from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Timestamped(ORMModel):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime


# ── Cursor pagination helpers ─────────────────────────────────────────────────


def encode_cursor(*values: object) -> str:
    """Encode sort-key values into an opaque URL-safe cursor string."""

    def _s(v: object) -> object:
        if isinstance(v, datetime):
            return v.isoformat()
        if isinstance(v, uuid.UUID):
            return str(v)
        return v

    return base64.urlsafe_b64encode(json.dumps([_s(v) for v in values]).encode()).decode()


def decode_cursor(cursor: str) -> list:
    """Decode a cursor string back to a list of raw values."""
    return json.loads(base64.urlsafe_b64decode(cursor.encode()))
