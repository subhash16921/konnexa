"""Role-scoped call visibility (Aircall/Talkdesk default).

Agents — and viewers, who rank below agents — see their own calls plus
unattributed ones (agent_user_id NULL: rows from before attribution landed
on every create path, so nobody loses their pre-existing history).
Supervisors and above see the org-wide log — unless the supervisor belongs
to a team, in which case they see their team's calls (+ unattributed).
Owners/admins are never team-limited, and a supervisor without a team keeps
the org-wide view, so orgs that don't use teams are unaffected.

Every surface that exposes call data must apply the same rule: the list,
the recording stream, AI notes, dispositions, global search, and the SSE
stream. Scoping only the list is cosmetic — call IDs leak through the
other surfaces and unlock the data by direct object reference.
"""

from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_HIERARCHY
from app.models.calls import Call
from app.models.identity import Membership, User

_SUPERVISOR_RANK = ROLE_HIERARCHY["supervisor"]


def sees_org_wide_calls(membership: Membership) -> bool:
    return ROLE_HIERARCHY.get(membership.role, 0) >= _SUPERVISOR_RANK


def team_user_ids(db: Session, membership: Membership) -> set[uuid.UUID] | None:
    """The user_ids a team-scoped supervisor may see, or None if not team-limited.

    Only supervisors are team-limited: owner/admin stay org-wide even when
    they carry a team_id (a team on a manager is organisational, not a cage),
    and agents/viewers are already limited to their own calls.
    """
    if membership.role != "supervisor" or membership.team_id is None:
        return None
    return set(
        db.scalars(
            select(Membership.user_id).where(
                Membership.organization_id == membership.organization_id,
                Membership.team_id == membership.team_id,
            )
        )
    )


def own_calls_clause(user: User):
    """SQL predicate limiting a Call select to the user's own + unattributed calls."""
    return or_(Call.agent_user_id == user.id, Call.agent_user_id.is_(None))


def calls_scope_clause(db: Session, user: User, membership: Membership):
    """The viewer's Call predicate, or None for the unrestricted org-wide view.

    Single source of truth for every call surface: agents/viewers get their
    own + unattributed calls; team supervisors their team's + unattributed;
    everyone else the org log.
    """
    if not sees_org_wide_calls(membership):
        return own_calls_clause(user)
    ids = team_user_ids(db, membership)
    if ids is None:
        return None
    return or_(Call.agent_user_id.in_(ids), Call.agent_user_id.is_(None))


def can_view_call(db: Session, call: Call, user: User, membership: Membership) -> bool:
    if sees_org_wide_calls(membership):
        ids = team_user_ids(db, membership)
        if ids is None:
            return True
        return call.agent_user_id is None or call.agent_user_id in ids
    return call.agent_user_id is None or call.agent_user_id == user.id
