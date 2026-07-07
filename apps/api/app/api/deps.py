from __future__ import annotations

import uuid

import jwt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.identity import Membership, User

# The X-Organization-Id header is a TEST-ONLY convenience. Allowing it in a
# deployed environment is a cross-tenant auth bypass (any unauthenticated caller
# could act as any org), so it is only honored in local/test.
_ALLOW_ORG_HEADER = settings.environment in {"local", "test"}


def get_organization_id(
    authorization: str | None = Header(default=None),
    x_organization_id: str | None = Header(default=None),
) -> uuid.UUID:
    """Extract org UUID from the Bearer JWT. In local/test only, fall back to the
    X-Organization-Id header (never in deployed environments)."""
    if authorization and authorization.startswith("Bearer "):
        try:
            payload = decode_access_token(authorization[7:])
            return uuid.UUID(payload["org_id"])
        except (jwt.PyJWTError, KeyError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            ) from exc

    if x_organization_id and _ALLOW_ORG_HEADER:
        try:
            return uuid.UUID(x_organization_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="X-Organization-Id must be a valid UUID",
            ) from exc

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> tuple[User, Membership]:
    """Decode Bearer JWT and return (User, Membership). Used by /auth/me and protected routes."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    try:
        payload = decode_access_token(authorization[7:])
        user_id = uuid.UUID(payload["sub"])
        org_id = uuid.UUID(payload["org_id"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.organization_id == org_id,
            Membership.status == "active",
        )
    )
    if not membership:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No active membership")

    return user, membership


def require_entitlement(service: str):
    """Dependency factory: 403 `entitlement_missing` unless the org holds `service`.

    For endpoints whose service depends on the request payload, call
    app.services.entitlements.ensure_entitled inside the handler instead.
    """

    def _dep(
        organization_id: uuid.UUID = Depends(get_organization_id),
        db: Session = Depends(get_db),
    ) -> None:
        from app.services.entitlements import ensure_entitled

        ensure_entitled(db, organization_id, service)

    return _dep
