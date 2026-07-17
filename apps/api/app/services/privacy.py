"""DPDP / GDPR data-subject tooling: export a contact's full record, and
right-to-erasure that scrubs PII while leaving an auditable tombstone.

Erasure deliberately keeps row skeletons (so aggregate reporting and audit
integrity survive) but removes every piece of personal data: name, phone/
channel identifiers, message + note bodies, call recordings, and metadata.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.calls import Call
from app.models.crm import Contact, ContactChannel, Note
from app.models.messaging import Conversation, Message

_ERASED_NAME = "[erased]"


def export_contact_data(db: Session, contact: Contact) -> dict:
    """Assemble everything held about a data subject — the DPDP access right."""
    channels = db.scalars(
        select(ContactChannel).where(ContactChannel.contact_id == contact.id)
    ).all()
    conversations = db.scalars(
        select(Conversation).where(Conversation.contact_id == contact.id)
    ).all()
    conv_ids = [c.id for c in conversations]
    messages = (
        db.scalars(select(Message).where(Message.conversation_id.in_(conv_ids))).all()
        if conv_ids
        else []
    )
    calls = db.scalars(select(Call).where(Call.contact_id == contact.id)).all()
    notes = db.scalars(select(Note).where(Note.contact_id == contact.id)).all()

    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "contact": {
            "id": str(contact.id),
            "display_name": contact.display_name,
            "given_name": contact.given_name,
            "family_name": contact.family_name,
            "lifecycle_stage": contact.lifecycle_stage,
            "source": contact.source,
            "consent_status": contact.consent_status,
            "metadata": contact.metadata_,
            "created_at": contact.created_at.isoformat() if contact.created_at else None,
        },
        "channels": [
            {"type": c.channel_type, "value": c.channel_value, "is_primary": c.is_primary}
            for c in channels
        ],
        "conversations": [
            {"id": str(c.id), "channel_type": c.channel_type, "status": c.status}
            for c in conversations
        ],
        "messages": [
            {
                "id": str(m.id),
                "conversation_id": str(m.conversation_id),
                "direction": m.direction,
                "channel_type": m.channel_type,
                "body": m.body,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
        "calls": [
            {
                "id": str(c.id),
                "direction": c.direction,
                "status": c.status,
                "from_number": c.from_number,
                "to_number": c.to_number,
                "duration_seconds": c.duration_seconds,
                "started_at": c.started_at.isoformat() if c.started_at else None,
            }
            for c in calls
        ],
        "notes": [
            {"id": str(n.id), "body": n.body, "created_at": n.created_at.isoformat()} for n in notes
        ],
    }


def erase_contact(db: Session, contact: Contact) -> dict:
    """Scrub all PII for a data subject; return counts of what was erased.
    Irreversible — the contact is tombstoned (erased_at set) so it can never
    be reactivated or re-imported over."""
    conversations = db.scalars(
        select(Conversation).where(Conversation.contact_id == contact.id)
    ).all()
    conv_ids = [c.id for c in conversations]
    messages = (
        db.scalars(select(Message).where(Message.conversation_id.in_(conv_ids))).all()
        if conv_ids
        else []
    )
    calls = db.scalars(select(Call).where(Call.contact_id == contact.id)).all()
    notes = db.scalars(select(Note).where(Note.contact_id == contact.id)).all()
    channels = db.scalars(
        select(ContactChannel).where(ContactChannel.contact_id == contact.id)
    ).all()

    counts = {
        "messages": len(messages),
        "calls": len(calls),
        "notes": len(notes),
        "channels": len(channels),
    }

    for m in messages:
        if m.body:
            m.body = _ERASED_NAME
    for n in notes:
        n.body = _ERASED_NAME
    for c in calls:
        # Drop the recording + any wrap-up notes; keep the metadata skeleton.
        c.recording_url = None
        c.recording_sid = None
        payload = dict(c.payload or {})
        payload.pop("acw_notes", None)
        c.payload = payload
        c.from_number = None
        c.to_number = None
    for ch in channels:
        db.delete(ch)

    contact.display_name = _ERASED_NAME
    contact.given_name = None
    contact.family_name = None
    contact.metadata_ = {}
    contact.deleted_at = contact.deleted_at or datetime.now(UTC)
    contact.erased_at = datetime.now(UTC)

    return counts


def purge_expired_messages(db: Session, organization_id: uuid.UUID, retention_days: int) -> int:
    """Redact message bodies older than the retention window (thread skeleton
    kept). Returns the number redacted. Idempotent — already-redacted rows are
    left alone."""
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    rows = db.scalars(
        select(Message).where(
            Message.organization_id == organization_id,
            Message.created_at < cutoff,
            Message.body.isnot(None),
            Message.body != _ERASED_NAME,
        )
    ).all()
    for m in rows:
        m.body = _ERASED_NAME
    return len(rows)
