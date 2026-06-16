from __future__ import annotations

import uuid
from datetime import UTC, datetime

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.core.cache import cache_bust, cache_get, cache_set
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.crm import Contact
from app.models.messaging import Conversation, Message
from app.schemas.conversations import (
    ConversationCreate,
    ConversationRead,
    MessageCreate,
    MessageRead,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])

_CACHE_KEY = "cache:convos:{}"


@router.get("/{conversation_id}", response_model=ConversationRead)
def get_conversation(
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return conversation


@router.get("/{conversation_id}/messages", response_model=list[MessageRead])
def list_messages(
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Message]:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.sent_at.asc().nullsfirst(), Message.created_at.asc())
        .limit(200)
    )
    return list(db.scalars(stmt))


@router.get("", response_model=list[ConversationRead])
def list_conversations(
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
):
    cached = cache_get(r, _CACHE_KEY.format(organization_id))
    if cached is not None:
        return cached

    rows = db.execute(
        select(Conversation, Contact.display_name)
        .join(Contact, Contact.id == Conversation.contact_id, isouter=True)
        .where(Conversation.organization_id == organization_id)
        .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.updated_at.desc())
        .limit(100)
    ).all()

    convos = [
        ConversationRead(
            id=conv.id,
            organization_id=conv.organization_id,
            contact_id=conv.contact_id,
            contact_display_name=name,
            channel_type=conv.channel_type,
            subject=conv.subject,
            status=conv.status,
            priority=conv.priority,
            last_message_at=conv.last_message_at,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv, name in rows
    ]
    cache_set(r, _CACHE_KEY.format(organization_id), [c.model_dump(mode="json") for c in convos])
    return convos


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Conversation:
    conversation = Conversation(
        organization_id=organization_id,
        contact_id=payload.contact_id,
        subject=payload.subject,
        priority=payload.priority,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return conversation


@router.post("/messages", response_model=MessageRead, status_code=201)
def create_message(
    payload: MessageCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Message:
    conversation = db.get(Conversation, payload.conversation_id)
    now = datetime.now(UTC)
    message = Message(
        organization_id=organization_id,
        conversation_id=payload.conversation_id,
        contact_id=conversation.contact_id if conversation else None,
        direction=payload.direction,
        message_type=payload.message_type,
        body=payload.body,
        status="queued" if payload.direction == "outbound" else "received",
        sent_at=now if payload.direction == "outbound" else None,
    )
    if conversation:
        conversation.last_message_at = now
    db.add(message)
    db.commit()
    db.refresh(message)
    # Bust conversations cache — last_message_at just changed
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return message
