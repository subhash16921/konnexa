"""SLA policy management (owner/admin). Per-priority first-response and
resolution targets in minutes; the breach report lives in routes/reports.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.messaging import SLAPolicy

router = APIRouter(prefix="/sla", tags=["sla"])

_PRIORITIES = ("low", "normal", "high", "urgent")


class PolicyEntry(BaseModel):
    priority: str
    first_response_minutes: int | None = None
    resolution_minutes: int | None = None


class PoliciesWrite(BaseModel):
    policies: list[PolicyEntry] = Field(default_factory=list)


@router.get("/policies", response_model=list[PolicyEntry])
def get_policies(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PolicyEntry]:
    _, membership = current
    existing = {
        p.priority: p
        for p in db.scalars(
            select(SLAPolicy).where(SLAPolicy.organization_id == membership.organization_id)
        )
    }
    # Always return all four priorities so the UI renders a complete grid.
    return [
        PolicyEntry(
            priority=pr,
            first_response_minutes=existing[pr].first_response_minutes if pr in existing else None,
            resolution_minutes=existing[pr].resolution_minutes if pr in existing else None,
        )
        for pr in _PRIORITIES
    ]


@router.put("/policies", response_model=list[PolicyEntry])
def set_policies(
    payload: PoliciesWrite,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> list[PolicyEntry]:
    """Upsert the org's per-priority SLA targets. A priority with both values
    null is treated as 'no SLA' and its row removed."""
    _, membership = auth
    org_id = membership.organization_id
    existing = {
        p.priority: p
        for p in db.scalars(select(SLAPolicy).where(SLAPolicy.organization_id == org_id))
    }
    for entry in payload.policies:
        if entry.priority not in _PRIORITIES:
            continue
        fr = entry.first_response_minutes if (entry.first_response_minutes or 0) > 0 else None
        res = entry.resolution_minutes if (entry.resolution_minutes or 0) > 0 else None
        row = existing.get(entry.priority)
        if fr is None and res is None:
            if row is not None:
                db.delete(row)
            continue
        if row is None:
            row = SLAPolicy(organization_id=org_id, priority=entry.priority)
            db.add(row)
        row.first_response_minutes = fr
        row.resolution_minutes = res
    db.commit()
    return get_policies((None, membership), db)
