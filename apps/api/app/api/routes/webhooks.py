from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.ops import WebhookEvent
from app.schemas.webhooks import WebhookAccepted

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/{provider}", response_model=WebhookAccepted, status_code=202)
async def receive_webhook(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
) -> WebhookAccepted:
    payload = await request.json()
    provider_event_id = str(
        payload.get("id") or payload.get("event_id") or payload.get("message_id") or uuid4()
    )
    event_type = str(payload.get("type") or payload.get("event") or "unknown")

    event = WebhookEvent(
        provider=provider,
        provider_event_id=provider_event_id,
        event_type=event_type,
        received_at=datetime.now(UTC),
        raw_payload=payload,
    )
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Duplicate delivery — return the existing event ID so the caller gets 202
        existing = db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.provider == provider,
                WebhookEvent.provider_event_id == provider_event_id,
            )
        )
        return WebhookAccepted(id=str(existing.id) if existing else provider_event_id)
    db.refresh(event)
    return WebhookAccepted(id=str(event.id))
