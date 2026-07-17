from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.audit_logs import write_audit_log
from app.core.permissions import ROLE_HIERARCHY, require_role
from app.db.session import get_db
from app.models.identity import Membership, MemberSkill, Team, User
from app.schemas.auth import BulkDeactivateRequest, BulkDeactivateResponse, MemberRead, MemberUpdate

router = APIRouter(prefix="/members", tags=["members"])

_SKILL_RE = re.compile(r"^[a-z0-9][a-z0-9 _-]{0,39}$")


def _normalise_skill(raw: str) -> str:
    return raw.strip().lower()


class SkillsWrite(BaseModel):
    skills: list[str] = Field(default_factory=list)


def _member_read(m: Membership, u: User) -> MemberRead:
    return MemberRead(
        id=str(m.id),
        user_id=str(u.id),
        email=u.email,
        full_name=u.full_name,
        role=m.role,
        status=m.status,
        billing_access=m.billing_access,
        team_id=str(m.team_id) if m.team_id else None,
    )


@router.get("", response_model=list[MemberRead])
def list_members(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MemberRead]:
    _, membership = current
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == membership.organization_id)
        .order_by(Membership.created_at)
    ).all()
    members = [_member_read(m, u) for m, u in rows]
    # The list stays open (assignment dropdowns need id→name for every role),
    # but email + billing flags are management data — redact below admin.
    if membership.role not in ("owner", "admin"):
        for m in members:
            m.email = ""
            m.billing_access = False
    return members


@router.patch("/{member_id}", response_model=MemberRead)
def update_member(
    member_id: uuid.UUID,
    payload: MemberUpdate,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemberRead:
    actor_user, caller = current

    if caller.role not in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only owners and admins can update members",
        )

    target = db.scalar(
        select(Membership).where(
            Membership.id == member_id,
            Membership.organization_id == caller.organization_id,
        )
    )
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    # Anti-escalation: admins cannot grant owner or billing_access
    if caller.role == "admin":
        if payload.role == "owner":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the owner can promote another member to owner",
            )
        if payload.billing_access is True:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the owner can grant billing access",
            )

    # Admins cannot touch other admins or higher ranks
    caller_rank = ROLE_HIERARCHY.get(caller.role, 0)
    target_rank = ROLE_HIERARCHY.get(target.role, 0)
    if caller.role == "admin" and target_rank >= caller_rank:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot modify other admins or higher roles",
        )

    # Prevent demoting the only owner
    if payload.role and payload.role != "owner" and target.role == "owner":
        owner_count = db.scalar(
            select(Membership).where(
                Membership.organization_id == caller.organization_id,
                Membership.role == "owner",
                Membership.status == "active",
            )
        )
        if owner_count and owner_count.id == target.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change role of the only owner",
            )

    # Team must belong to the caller's org — a foreign team_id must not
    # attach (cross-tenant) nor 500 on the FK.
    updates = payload.model_dump(exclude_unset=True)
    if updates.get("team_id") is not None:
        team = db.scalar(
            select(Team).where(
                Team.id == updates["team_id"],
                Team.organization_id == caller.organization_id,
            )
        )
        if not team:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    prev_role = target.role
    prev_status = target.status
    for field, value in updates.items():
        setattr(target, field, value)

    # Owner always retains billing access
    if target.role == "owner":
        target.billing_access = True

    extra: dict = {}
    if payload.status and payload.status != prev_status:
        extra["prev_status"] = prev_status
    if payload.role and payload.role != prev_role:
        extra["prev_role"] = prev_role

    write_audit_log(
        db,
        organization_id=caller.organization_id,
        actor_user_id=actor_user.id,
        action="member.updated",
        target_type="membership",
        target_id=target.id,
        payload={**payload.model_dump(exclude_unset=True, mode="json"), **extra},
    )
    db.commit()
    db.refresh(target)

    user = db.get(User, target.user_id)
    return _member_read(target, user)  # type: ignore[arg-type]


@router.post("/bulk-deactivate", response_model=BulkDeactivateResponse)
def bulk_deactivate(
    payload: BulkDeactivateRequest,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BulkDeactivateResponse:
    """Deactivate multiple members at once. Owner/admin only; cannot deactivate owners."""
    _, caller = current
    if caller.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")

    targets = db.scalars(
        select(Membership).where(
            Membership.id.in_(payload.member_ids),
            Membership.organization_id == caller.organization_id,
        )
    ).all()

    caller_rank = ROLE_HIERARCHY.get(caller.role, 0)
    count = 0
    for m in targets:
        if m.role == "owner":
            continue
        if caller.role == "admin" and ROLE_HIERARCHY.get(m.role, 0) >= caller_rank:
            continue
        m.status = "inactive"
        count += 1

    db.commit()
    return BulkDeactivateResponse(deactivated=count)


# ── Skills-based routing ─────────────────────────────────────────────────────


@router.get("/skills", response_model=list[str])
def org_skills(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[str]:
    """The org's skill catalogue — the distinct skills used across all agents.
    Powers the "required skill" picker on inbound numbers and skill filters."""
    _, membership = current
    rows = db.scalars(
        select(MemberSkill.skill)
        .where(MemberSkill.organization_id == membership.organization_id)
        .distinct()
        .order_by(MemberSkill.skill)
    )
    return list(rows)


@router.get("/{member_id}/skills", response_model=list[str])
def get_member_skills(
    member_id: uuid.UUID,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[str]:
    _, membership = current
    target = db.scalar(
        select(Membership).where(
            Membership.id == member_id,
            Membership.organization_id == membership.organization_id,
        )
    )
    if not target:
        raise HTTPException(status_code=404, detail="Member not found")
    return list(
        db.scalars(
            select(MemberSkill.skill)
            .where(MemberSkill.membership_id == member_id)
            .order_by(MemberSkill.skill)
        )
    )


@router.put("/{member_id}/skills", response_model=list[str])
def set_member_skills(
    member_id: uuid.UUID,
    payload: SkillsWrite,
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> list[str]:
    """Replace an agent's skill set. Supervisor+ — supervisors run the floor."""
    actor_user, caller = auth
    target = db.scalar(
        select(Membership).where(
            Membership.id == member_id,
            Membership.organization_id == caller.organization_id,
        )
    )
    if not target:
        raise HTTPException(status_code=404, detail="Member not found")

    cleaned: list[str] = []
    for raw in payload.skills:
        s = _normalise_skill(raw)
        if not s:
            continue
        if not _SKILL_RE.match(s):
            raise HTTPException(
                status_code=422,
                detail=f"Invalid skill '{raw}': use letters, numbers, spaces, - or _",
            )
        if s not in cleaned:
            cleaned.append(s)

    existing = {
        m.skill: m
        for m in db.scalars(select(MemberSkill).where(MemberSkill.membership_id == member_id))
    }
    for skill, row in existing.items():
        if skill not in cleaned:
            db.delete(row)
    for skill in cleaned:
        if skill not in existing:
            db.add(
                MemberSkill(
                    organization_id=caller.organization_id,
                    membership_id=member_id,
                    skill=skill,
                )
            )

    write_audit_log(
        db,
        organization_id=caller.organization_id,
        actor_user_id=actor_user.id,
        action="member.skills_updated",
        target_type="membership",
        target_id=member_id,
        payload={"skills": cleaned},
    )
    db.commit()
    return cleaned
