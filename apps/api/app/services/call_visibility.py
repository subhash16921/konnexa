"""Role-scoped call visibility (Aircall/Talkdesk default).

Agents — and viewers, who rank below agents — see their own calls plus
unattributed ones (agent_user_id NULL: rows from before attribution landed
on every create path, so nobody loses their pre-existing history).
Supervisors and above see the org-wide log.

Every surface that exposes call data must apply the same rule: the list,
the recording stream, AI notes, dispositions, global search, and the SSE
stream. Scoping only the list is cosmetic — call IDs leak through the
other surfaces and unlock the data by direct object reference.
"""

from __future__ import annotations

from sqlalchemy import or_

from app.core.permissions import ROLE_HIERARCHY
from app.models.calls import Call
from app.models.identity import Membership, User

_SUPERVISOR_RANK = ROLE_HIERARCHY["supervisor"]


def sees_org_wide_calls(membership: Membership) -> bool:
    return ROLE_HIERARCHY.get(membership.role, 0) >= _SUPERVISOR_RANK


def own_calls_clause(user: User):
    """SQL predicate limiting a Call select to the user's own + unattributed calls."""
    return or_(Call.agent_user_id == user.id, Call.agent_user_id.is_(None))


def can_view_call(call: Call, user: User, membership: Membership) -> bool:
    if sees_org_wide_calls(membership):
        return True
    return call.agent_user_id is None or call.agent_user_id == user.id
