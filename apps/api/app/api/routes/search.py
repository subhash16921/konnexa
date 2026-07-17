"""Global search — powers the top-bar search box (contacts, conversations, calls).

One round trip, capped sections, matched the way an agent thinks: a name or a
number fragment finds the person, their threads, and their calls.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel
from app.models.identity import Membership, User
from app.models.messaging import Conversation
from app.services.call_visibility import calls_scope_clause

router = APIRouter(prefix="/search", tags=["search"])

_SECTION_LIMIT = 5


class SearchContact(BaseModel):
    id: uuid.UUID
    display_name: str
    lifecycle_stage: str
    channel_value: str | None = None


class SearchConversation(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    contact_display_name: str
    channel_type: str
    status: str
    last_message_at: str | None = None


class SearchCall(BaseModel):
    id: uuid.UUID
    direction: str
    status: str
    other_party: str | None = None
    contact_name: str | None = None
    started_at: str | None = None


class SearchResults(BaseModel):
    contacts: list[SearchContact]
    conversations: list[SearchConversation]
    calls: list[SearchCall]


@router.get("", response_model=SearchResults)
def global_search(
    q: str = Query(min_length=2, max_length=100),
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SearchResults:
    user, membership = current
    organization_id = membership.organization_id
    like = f"%{q}%"

    # Contacts: by name or any channel value.
    matched_contact_ids = (
        select(ContactChannel.contact_id)
        .where(
            ContactChannel.organization_id == organization_id,
            ContactChannel.channel_value.ilike(like),
        )
        .scalar_subquery()
    )
    contact_filter = or_(Contact.display_name.ilike(like), Contact.id.in_(matched_contact_ids))
    contacts = list(
        db.scalars(
            select(Contact)
            .where(
                Contact.organization_id == organization_id,
                Contact.deleted_at.is_(None),
                contact_filter,
            )
            .order_by(Contact.display_name)
            .limit(_SECTION_LIMIT)
        )
    )

    # Conversations: their matched contacts' threads, most recent first.
    conv_rows = db.execute(
        select(Conversation, Contact.display_name)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(
            Conversation.organization_id == organization_id,
            Contact.deleted_at.is_(None),
            or_(Contact.display_name.ilike(like), Contact.id.in_(matched_contact_ids)),
        )
        .order_by(Conversation.last_message_at.desc().nullslast())
        .limit(_SECTION_LIMIT)
    ).all()

    # Calls: by either leg's number, or by the matched contacts' numbers.
    matched_numbers = (
        select(ContactChannel.channel_value)
        .join(Contact, Contact.id == ContactChannel.contact_id)
        .where(
            ContactChannel.organization_id == organization_id,
            Contact.display_name.ilike(like),
        )
        .scalar_subquery()
    )
    calls_stmt = (
        select(Call)
        .where(
            Call.organization_id == organization_id,
            or_(
                Call.to_number.ilike(like),
                Call.from_number.ilike(like),
                Call.to_number.in_(matched_numbers),
                Call.from_number.in_(matched_numbers),
            ),
        )
        .order_by(Call.started_at.desc().nullslast(), Call.id.desc())
        .limit(_SECTION_LIMIT)
    )
    # Same visibility rule as the call log — search must not become the ID
    # oracle that leaks other agents' calls.
    call_scope = calls_scope_clause(db, user, membership)
    if call_scope is not None:
        calls_stmt = calls_stmt.where(call_scope)
    calls = list(db.scalars(calls_stmt))
    name_by_number: dict[str, str] = {}
    if calls:
        rows = db.execute(
            select(ContactChannel.channel_value, Contact.display_name)
            .join(Contact, Contact.id == ContactChannel.contact_id)
            .where(
                ContactChannel.organization_id == organization_id,
                ContactChannel.channel_value.in_(
                    {n for c in calls for n in (c.to_number, c.from_number) if n}
                ),
            )
        ).all()
        name_by_number = {cv: dn for cv, dn in rows}

    return SearchResults(
        contacts=[
            SearchContact(
                id=c.id,
                display_name=c.display_name,
                lifecycle_stage=c.lifecycle_stage,
                channel_value=next((ch.channel_value for ch in c.channels), None),
            )
            for c in contacts
        ],
        conversations=[
            SearchConversation(
                id=conv.id,
                contact_id=conv.contact_id,
                contact_display_name=name,
                channel_type=conv.channel_type,
                status=conv.status,
                last_message_at=conv.last_message_at.isoformat() if conv.last_message_at else None,
            )
            for conv, name in conv_rows
        ],
        calls=[
            SearchCall(
                id=c.id,
                direction=c.direction,
                status=c.status,
                other_party=(party := c.from_number if c.direction == "inbound" else c.to_number),
                contact_name=name_by_number.get(party) if party else None,
                started_at=c.started_at.isoformat() if c.started_at else None,
            )
            for c in calls
        ],
    )
