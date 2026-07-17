from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ChannelAccount(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "channel_accounts"
    __table_args__ = (
        Index("ix_channel_accounts_org_channel", "organization_id", "channel_type"),
        CheckConstraint(
            "channel_type IN ('voice', 'sms', 'whatsapp')",
            name="channel_type",
        ),
        CheckConstraint(
            "status IN ('active', 'inactive')",
            name="status",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    channel_type: Mapped[str] = mapped_column(String(40), nullable=False)
    provider: Mapped[str] = mapped_column(String(80), nullable=False, default="twilio")
    provider_account_id: Mapped[str] = mapped_column(String(180), nullable=False)
    twilio_subaccount_sid: Mapped[str | None] = mapped_column(String(80))
    display_name: Mapped[str | None] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_contact_status", "contact_id", "status"),
        Index("ix_conversations_org_last_msg", "organization_id", "last_message_at"),
        Index("ix_conversations_assigned_to", "assigned_to_user_id"),
        CheckConstraint(
            "channel_type IN ('voice', 'sms', 'whatsapp')",
            name="channel_type",
        ),
        CheckConstraint(
            "status IN ('open', 'pending', 'resolved', 'archived')",
            name="status",
        ),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')",
            name="priority",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False
    )
    channel_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channel_accounts.id")
    )
    channel_type: Mapped[str] = mapped_column(String(40), nullable=False, default="whatsapp")
    subject: Mapped[str | None] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String(40), nullable=False, default="normal")
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # SLA timers (see services/sla.py): the first agent reply on a thread that
    # had inbound, and when it was resolved. NULL first_response_at while open =
    # the response clock is still running against the org's SLA policy.
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # CTWA ad attribution and future thread-scoped annotations (Story 3.4).
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    messages: Mapped[list[Message]] = relationship(back_populates="conversation")


class SLAPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-priority SLA targets for an org (minutes). NULL target = no SLA for
    that dimension. The clock starts at conversation creation; breach logic
    lives in services/sla.py."""

    __tablename__ = "sla_policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "priority", name="uq_sla_org_priority"),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')",
            name="ck_sla_priority",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    priority: Mapped[str] = mapped_column(String(40), nullable=False)
    first_response_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resolution_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Message(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_conversation_sent", "conversation_id", "sent_at"),
        Index("ix_messages_provider_message_id", "provider_message_id"),
        Index("ix_messages_org_created", "organization_id", "created_at"),
        CheckConstraint("direction IN ('inbound', 'outbound')", name="direction"),
        CheckConstraint(
            "channel_type IN ('voice', 'sms', 'whatsapp')",
            name="channel_type",
        ),
        CheckConstraint(
            "status IN ('queued', 'sent', 'delivered', 'read', 'failed', 'received',"
            " 'undelivered')",
            name="status",
        ),
        CheckConstraint(
            "message_type IN ('text', 'template', 'image', 'audio', 'video', 'document')",
            name="message_type",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id")
    )
    sender_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    channel_type: Mapped[str] = mapped_column(String(40), nullable=False, default="whatsapp")
    message_type: Mapped[str] = mapped_column(String(40), nullable=False, default="text")
    body: Mapped[str | None] = mapped_column(Text)
    provider_message_id: Mapped[str | None] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="queued")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class MessageEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "message_events"
    __table_args__ = (Index("ix_message_events_message_id", "message_id"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    provider_event_id: Mapped[str | None] = mapped_column(String(180))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
