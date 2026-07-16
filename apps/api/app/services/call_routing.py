"""Inbound call → agent selection.

Sticky/preferred-agent routing (industry: Genesys, Webex, Exotel): a caller
who spoke to an agent before reaches the SAME agent when they are available;
otherwise the first available agent. Both inbound TwiML paths — the TwiML-app
endpoint (routes/voice.py) and the provisioned-number webhook
(routes/webhooks.py) — must route through this one implementation.

Callers must establish RLS org context on the session before invoking
(the calls SELECT is tenant-scoped).
"""

from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.calls import Call
from app.models.identity import Membership


def pick_inbound_agent(
    db: Session,
    organization_id: uuid.UUID,
    from_number: str | None = None,
    caller_contact_id: uuid.UUID | None = None,
) -> Membership | None:
    last_agent_id = None
    conditions = []
    if caller_contact_id is not None:
        conditions.append(Call.contact_id == caller_contact_id)
    if from_number:
        conditions.append(Call.from_number == from_number)
        conditions.append(Call.to_number == from_number)
    if conditions:
        last_agent_id = db.scalar(
            select(Call.agent_user_id)
            .where(
                Call.organization_id == organization_id,
                Call.agent_user_id.isnot(None),
                # Only calls where a conversation actually happened — a failed
                # dial by another agent must not outrank a completed call's
                # relationship.
                Call.status.in_(("completed", "in-progress")),
                or_(*conditions),
            )
            .order_by(Call.started_at.desc().nullslast(), Call.id.desc())
            .limit(1)
        )

    membership = None
    if last_agent_id:
        membership = db.scalars(
            select(Membership).where(
                Membership.organization_id == organization_id,
                Membership.user_id == last_agent_id,
                Membership.status == "active",
                Membership.availability_status == "available",
            )
        ).first()
    if membership is None:
        membership = db.scalars(
            select(Membership).where(
                Membership.organization_id == organization_id,
                Membership.status == "active",
                Membership.availability_status == "available",
            )
        ).first()
    return membership
