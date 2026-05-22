from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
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
) -> list[ConversationRead]:
    rows = db.execute(
        select(Conversation, Contact.display_name)
        .join(Contact, Contact.id == Conversation.contact_id, isouter=True)
        .where(Conversation.organization_id == organization_id)
        .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.updated_at.desc())
        .limit(100)
    ).all()
    return [
        ConversationRead(
            id=conv.id,
            organization_id=conv.organization_id,
            contact_id=conv.contact_id,
            contact_display_name=name,
            subject=conv.subject,
            status=conv.status,
            priority=conv.priority,
            last_message_at=conv.last_message_at,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv, name in rows
    ]


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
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
    return conversation


@router.post("/messages", response_model=MessageRead, status_code=201)
def create_message(
    payload: MessageCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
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
    return message

