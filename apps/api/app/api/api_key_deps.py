"""FastAPI dependencies that authenticate the PUBLIC API via an API key.

Distinct from the JWT deps (staff UI): the public API is machine-to-machine,
authenticated by the ``X-API-Key`` header, and authorised by per-key scopes.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db, set_org_context
from app.models.ops import ApiKey
from app.services.api_keys import hash_key, parse_scopes


def get_api_key(
    x_api_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> ApiKey:
    """Resolve + validate the X-API-Key header. Sets RLS org context so the
    public routes are tenant-scoped exactly like the UI routes."""
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-API-Key header"
        )
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(x_api_key)))
    if key is None or key.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    # Best-effort last-used stamp (skips a write on every call within a minute).
    now = datetime.now(UTC)
    if key.last_used_at is None or (now - key.last_used_at).total_seconds() > 60:
        key.last_used_at = now
        db.commit()
    set_org_context(db, key.organization_id)
    return key


def require_scope(scope: str):
    """Dependency factory: 403 unless the calling key holds `scope`."""

    def _check(key: ApiKey = Depends(get_api_key)) -> ApiKey:
        if scope not in parse_scopes(key.scopes):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API key is missing the required scope: {scope}",
            )
        return key

    return _check
