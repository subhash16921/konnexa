from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Request

from app.db.session import SessionLocal
from app.models.ops import WebhookEvent
from app.schemas.webhooks import WebhookAccepted

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/{provider}", response_model=WebhookAccepted, status_code=202)
async def receive_webhook(provider: str, request: Request) -> WebhookAccepted:
    payload = await request.json()
    provider_event_id = str(payload.get("id") or payload.get("event_id") or payload.get("message_id") or uuid4())
    event_type = str(payload.get("type") or payload.get("event") or "unknown")

    with SessionLocal() as db:
        event = WebhookEvent(
            provider=provider,
            provider_event_id=provider_event_id,
            event_type=event_type,
            received_at=datetime.now(UTC),
            raw_payload=payload,
        )
        db.add(event)
        db.commit()
        db.refresh(event)
        return WebhookAccepted(id=str(event.id))
