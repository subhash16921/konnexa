"""API-key management (staff UI, owner/admin). Keys authenticate the public
API; the raw secret is returned ONCE at creation and only its hash is stored."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.audit_logs import write_audit_log
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.ops import ApiKey
from app.services import api_keys as svc

router = APIRouter(prefix="/api-keys", tags=["api-keys"])


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=list)


class ApiKeyRead(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    last_used_at: datetime | None
    created_at: datetime
    # Populated ONLY in the create response.
    secret: str | None = None


def _read(k: ApiKey, secret: str | None = None) -> ApiKeyRead:
    return ApiKeyRead(
        id=k.id,
        name=k.name,
        prefix=k.prefix,
        scopes=sorted(svc.parse_scopes(k.scopes)),
        last_used_at=k.last_used_at,
        created_at=k.created_at,
        secret=secret,
    )


@router.get("/scopes")
def list_scopes(_auth: tuple = Depends(require_role("owner", "admin"))) -> dict[str, str]:
    """The scopes a key can be granted (id → human label)."""
    return svc.SCOPES


@router.get("", response_model=list[ApiKeyRead])
def list_api_keys(
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> list[ApiKeyRead]:
    _, membership = auth
    keys = db.scalars(
        select(ApiKey)
        .where(ApiKey.organization_id == membership.organization_id, ApiKey.revoked_at.is_(None))
        .order_by(ApiKey.created_at.desc())
    ).all()
    return [_read(k) for k in keys]


@router.post("", response_model=ApiKeyRead, status_code=201)
def create_api_key(
    payload: ApiKeyCreate,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> ApiKeyRead:
    user, membership = auth
    scopes = svc.validate_scopes(payload.scopes)
    if not scopes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one valid scope is required",
        )
    raw, prefix, key_hash = svc.generate_key()
    key = ApiKey(
        organization_id=membership.organization_id,
        name=payload.name.strip(),
        prefix=prefix,
        key_hash=key_hash,
        scopes=" ".join(scopes),
        created_by_user_id=user.id,
    )
    db.add(key)
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="api_key.created",
        target_type="api_key",
        payload={"name": key.name, "scopes": scopes},
    )
    db.commit()
    db.refresh(key)
    return _read(key, secret=raw)


@router.delete("/{key_id}", status_code=204)
def revoke_api_key(
    key_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    user, membership = auth
    key = db.scalar(
        select(ApiKey).where(
            ApiKey.id == key_id, ApiKey.organization_id == membership.organization_id
        )
    )
    if key is None or key.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    from datetime import UTC

    key.revoked_at = datetime.now(UTC)
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="api_key.revoked",
        target_type="api_key",
        target_id=key.id,
        payload={"name": key.name},
    )
    db.commit()
