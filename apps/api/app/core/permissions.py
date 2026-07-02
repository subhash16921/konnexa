from __future__ import annotations

from fastapi import Depends, HTTPException, status

from app.api.deps import get_current_user
from app.models.identity import Membership, User

ROLE_HIERARCHY: dict[str, int] = {
    "owner": 5,
    "admin": 4,
    "supervisor": 3,
    "agent": 2,
    "viewer": 1,
}

# Roles that can be assigned via invite (owner is never sent via invite)
INVITABLE_ROLES = frozenset({"admin", "supervisor", "agent", "viewer"})


def require_role(*roles: str):
    """FastAPI dependency factory — raises 403 if membership role is not in allowed set."""
    allowed = set(roles)

    def _check(
        auth: tuple[User, Membership] = Depends(get_current_user),
    ) -> tuple[User, Membership]:
        _, membership = auth
        if membership.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Role '{membership.role}' is not permitted for this action. "
                    f"Required: {sorted(allowed)}"
                ),
            )
        return auth

    return _check


def require_min_role(min_role: str):
    """FastAPI dependency factory — raises 403 if membership role rank is below min_role."""
    min_rank = ROLE_HIERARCHY.get(min_role, 0)

    def _check(
        auth: tuple[User, Membership] = Depends(get_current_user),
    ) -> tuple[User, Membership]:
        _, membership = auth
        rank = ROLE_HIERARCHY.get(membership.role, 0)
        if rank < min_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{membership.role}' does not have sufficient permissions.",
            )
        return auth

    return _check
