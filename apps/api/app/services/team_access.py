"""Org team-access policy (owner/admin configurable — Settings → Team access).

inbox_visibility: "shared" (default — the whole team inbox is visible to
agents, the Freshdesk/Front norm) or "personal" (agents see only
conversations assigned to them, plus unassigned ones so new inbound work
is never invisible). Supervisor and above always see everything.

agents_claim_unassigned: whether agents see the unassigned task pool and
may claim tasks for themselves (see routes/tasks.py).

Like call visibility, an enforced policy must cover every surface — the
list, the single-thread GET, messages, notes, and PATCH — or it is
bypassable by direct object reference.
"""

from __future__ import annotations

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.identity import Membership, Organization, User
from app.models.messaging import Conversation
from app.services.call_visibility import sees_org_wide_calls


def inbox_is_personal(db: Session, membership: Membership) -> bool:
    if sees_org_wide_calls(membership):
        return False
    org = db.get(Organization, membership.organization_id)
    return bool(org and org.inbox_visibility == "personal")


def personal_inbox_clause(user: User):
    """SQL predicate for personal mode: assigned to me, or not yet assigned."""
    return or_(
        Conversation.assigned_to_user_id == user.id,
        Conversation.assigned_to_user_id.is_(None),
    )


def can_touch_conversation(
    db: Session, conversation: Conversation, user: User, membership: Membership
) -> bool:
    if not inbox_is_personal(db, membership):
        return True
    return conversation.assigned_to_user_id in (None, user.id)


def agents_claim_unassigned(db: Session, membership: Membership) -> bool:
    org = db.get(Organization, membership.organization_id)
    return bool(org is None or org.agents_claim_unassigned)
