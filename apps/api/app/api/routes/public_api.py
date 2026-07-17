"""Public REST API — machine-to-machine, authenticated by X-API-Key and
authorised per-scope. A stable, documented surface over the core resources so
customers can integrate Konnexa with their own systems.

Kept deliberately separate from the UI routes: different auth, explicit scopes,
and a narrow, versioned contract.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.api_key_deps import require_scope
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel
from app.models.messaging import Conversation, Message
from app.models.ops import ApiKey
from app.services.contact_import import normalise_phone
from app.services.entitlements import ensure_entitled
from app.services.webhooks_out import emit as emit_event

router = APIRouter(prefix="/public", tags=["public-api"])


# ── Schemas ──────────────────────────────────────────────────────────────────


class PublicContact(BaseModel):
    id: uuid.UUID
    display_name: str
    lifecycle_stage: str
    consent_status: str
    channels: list[dict]

    model_config = {"from_attributes": True}


class PublicContactCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=180)
    phone_number: str | None = None
    whatsapp_number: str | None = None


class PublicCall(BaseModel):
    id: uuid.UUID
    direction: str
    status: str
    from_number: str | None
    to_number: str | None
    duration_seconds: int | None
    started_at: datetime | None

    model_config = {"from_attributes": True}


class PublicMessageSend(BaseModel):
    conversation_id: uuid.UUID
    body: str = Field(min_length=1)


def _contact_out(db: Session, c: Contact) -> PublicContact:
    chans = db.scalars(select(ContactChannel).where(ContactChannel.contact_id == c.id)).all()
    return PublicContact(
        id=c.id,
        display_name=c.display_name,
        lifecycle_stage=c.lifecycle_stage,
        consent_status=c.consent_status,
        channels=[{"type": ch.channel_type, "value": ch.channel_value} for ch in chans],
    )


# ── Contacts ─────────────────────────────────────────────────────────────────


@router.get("/contacts", response_model=list[PublicContact])
def list_contacts(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    key: ApiKey = Depends(require_scope("contacts:read")),
    db: Session = Depends(get_db),
) -> list[PublicContact]:
    stmt = (
        select(Contact)
        .where(Contact.organization_id == key.organization_id, Contact.deleted_at.is_(None))
        .order_by(Contact.updated_at.desc())
        .limit(limit)
    )
    if q:
        stmt = stmt.where(Contact.display_name.ilike(f"%{q}%"))
    return [_contact_out(db, c) for c in db.scalars(stmt)]


@router.get("/contacts/{contact_id}", response_model=PublicContact)
def get_contact(
    contact_id: uuid.UUID,
    key: ApiKey = Depends(require_scope("contacts:read")),
    db: Session = Depends(get_db),
) -> PublicContact:
    c = db.scalar(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.organization_id == key.organization_id,
            Contact.deleted_at.is_(None),
        )
    )
    if not c:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return _contact_out(db, c)


@router.post("/contacts", response_model=PublicContact, status_code=201)
def create_contact(
    payload: PublicContactCreate,
    background: BackgroundTasks,
    key: ApiKey = Depends(require_scope("contacts:write")),
    db: Session = Depends(get_db),
) -> PublicContact:
    contact = Contact(
        organization_id=key.organization_id,
        display_name=payload.display_name.strip(),
        lifecycle_stage="lead",
        consent_status="unknown",
    )
    db.add(contact)
    db.flush()
    for raw, ch_type in ((payload.phone_number, "voice"), (payload.whatsapp_number, "whatsapp")):
        if not raw:
            continue
        e164 = normalise_phone(raw)
        if not e164:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{raw!r} is not a valid phone number",
            )
        db.add(
            ContactChannel(
                organization_id=key.organization_id,
                contact_id=contact.id,
                channel_type=ch_type,
                channel_value=e164,
                is_primary=ch_type == "voice",
            )
        )
    db.commit()
    db.refresh(contact)
    background.add_task(
        emit_event,
        key.organization_id,
        "contact.created",
        {"id": str(contact.id), "display_name": contact.display_name},
    )
    return _contact_out(db, contact)


# ── Calls ────────────────────────────────────────────────────────────────────


@router.get("/calls", response_model=list[PublicCall])
def list_calls(
    limit: int = Query(default=50, ge=1, le=200),
    key: ApiKey = Depends(require_scope("calls:read")),
    db: Session = Depends(get_db),
) -> list[PublicCall]:
    calls = db.scalars(
        select(Call)
        .where(Call.organization_id == key.organization_id)
        .order_by(Call.started_at.desc().nullslast())
        .limit(limit)
    ).all()
    return [PublicCall.model_validate(c) for c in calls]


# ── Messages ─────────────────────────────────────────────────────────────────


@router.post("/messages", status_code=201)
def send_message(
    payload: PublicMessageSend,
    key: ApiKey = Depends(require_scope("messages:write")),
    db: Session = Depends(get_db),
) -> dict:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == payload.conversation_id,
            Conversation.organization_id == key.organization_id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    # Same entitlement gate as the UI send path — the public API is not a way
    # around channel entitlements.
    ensure_entitled(db, key.organization_id, f"{conversation.channel_type}:outbound")
    now = datetime.now(UTC)
    message = Message(
        organization_id=key.organization_id,
        conversation_id=conversation.id,
        contact_id=conversation.contact_id,
        direction="outbound",
        channel_type=conversation.channel_type,
        message_type="text",
        body=payload.body,
        status="queued",
        sent_at=now,
    )
    conversation.last_message_at = now
    db.add(message)
    db.commit()
    db.refresh(message)
    return {"id": str(message.id), "status": message.status}
