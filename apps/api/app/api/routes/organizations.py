from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.identity import Organization
from app.schemas.auth import OrgRead, OrgUpdate

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("/me", response_model=OrgRead)
def get_my_org(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Organization:
    _, membership = current
    return db.get(Organization, membership.organization_id)


@router.patch("/me", response_model=OrgRead)
def update_my_org(
    payload: OrgUpdate,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Organization:
    _, membership = current
    org = db.get(Organization, membership.organization_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(org, field, value)
    db.commit()
    db.refresh(org)
    return org
