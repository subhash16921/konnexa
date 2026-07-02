"""Internal super-admin API — used by Konnexa's own team to provision new organisations.

Protected by INTERNAL_ADMIN_KEY env var (Bearer token). Never exposed to end users.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import get_db
from app.models.identity import Membership, Organization, User
from app.schemas.auth import OrgRead
from app.services import twilio_provisioning

log = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"])


def _verify_internal_key(x_internal_key: Annotated[str | None, Header()] = None) -> None:
    """Dependency: enforce INTERNAL_ADMIN_KEY header check."""
    import os

    expected = os.environ.get("INTERNAL_ADMIN_KEY", "")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Internal admin endpoint not configured",
        )
    if x_internal_key != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal admin key",
        )


class CreateOrgRequest(BaseModel):
    org_name: str = Field(min_length=1, max_length=180)
    org_slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")
    owner_full_name: str = Field(min_length=1, max_length=180)
    owner_email: EmailStr
    owner_password: str = Field(min_length=8)
    seat_limit: int = Field(default=10, ge=1, le=1000)
    timezone: str = Field(default="Asia/Kolkata", max_length=80)


class OrgWithOwner(BaseModel):
    org: OrgRead
    owner_email: str
    owner_user_id: str
    membership_id: str

    model_config = {"from_attributes": True}


class OrgSummary(BaseModel):
    id: str
    name: str
    slug: str
    is_active: bool
    twilio_status: str
    seat_limit: int
    member_count: int = 0

    model_config = {"from_attributes": True}


@router.get("/orgs", response_model=list[OrgSummary])
def list_orgs(
    _: None = Depends(_verify_internal_key),
    db: Session = Depends(get_db),
) -> list[OrgSummary]:
    """List all organisations with owner count."""
    from sqlalchemy import func

    rows = db.execute(
        select(Organization, func.count(Membership.id).label("member_count"))
        .outerjoin(Membership, Membership.organization_id == Organization.id)
        .group_by(Organization.id)
        .order_by(Organization.created_at.desc())
    ).all()
    return [
        OrgSummary(
            id=str(org.id),
            name=org.name,
            slug=org.slug,
            is_active=org.is_active,
            twilio_status=org.twilio_status,
            seat_limit=org.seat_limit,
            member_count=count,
        )
        for org, count in rows
    ]


@router.post("/orgs", response_model=OrgWithOwner, status_code=201)
def create_org(
    payload: CreateOrgRequest,
    background_tasks: BackgroundTasks,
    _: None = Depends(_verify_internal_key),
    db: Session = Depends(get_db),
) -> OrgWithOwner:
    """Create a new organisation and its first owner user in one call."""
    existing_user = db.scalar(select(User).where(User.email == payload.owner_email))
    if existing_user:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    org = Organization(
        name=payload.org_name,
        slug=payload.org_slug,
        seat_limit=payload.seat_limit,
        timezone=payload.timezone,
    )
    user = User(
        email=payload.owner_email,
        full_name=payload.owner_full_name,
        password_hash=hash_password(payload.owner_password),
    )
    db.add(org)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Org slug already taken"
        ) from exc

    membership = Membership(
        organization_id=org.id, user_id=user.id, role="owner", billing_access=True
    )
    db.add(membership)

    if twilio_provisioning.is_configured():
        org.twilio_status = "provisioning"
        background_tasks.add_task(twilio_provisioning.run_provisioning, str(org.id))
    else:
        log.info("Twilio not configured — skipping provisioning for org %s", org.slug)

    db.commit()
    db.refresh(org)
    db.refresh(membership)

    return OrgWithOwner(
        org=OrgRead.model_validate(org),
        owner_email=user.email,
        owner_user_id=str(user.id),
        membership_id=str(membership.id),
    )


@router.patch("/orgs/{org_id}", response_model=OrgRead)
def update_org(
    org_id: str,
    payload: dict,
    _: None = Depends(_verify_internal_key),
    db: Session = Depends(get_db),
) -> Organization:
    """Toggle org active status or update seat_limit."""
    import uuid as _uuid

    try:
        uid = _uuid.UUID(org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid org ID"
        ) from exc

    org = db.get(Organization, uid)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Org not found")

    allowed = {"is_active", "seat_limit", "name", "timezone"}
    for key, value in payload.items():
        if key in allowed:
            setattr(org, key, value)

    db.commit()
    db.refresh(org)
    return org
