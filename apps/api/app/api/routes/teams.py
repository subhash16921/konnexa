"""Team management (owner/admin). Teams group members; a supervisor assigned
to a team is scoped to that team's call data (services/call_visibility.py).
The list is readable by any member so pickers and filters can render."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.audit_logs import write_audit_log
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.identity import Membership, Team

router = APIRouter(prefix="/teams", tags=["teams"])


class TeamRead(BaseModel):
    id: uuid.UUID
    name: str
    member_count: int = 0

    model_config = {"from_attributes": True}


class TeamWrite(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.get("", response_model=list[TeamRead])
def list_teams(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeamRead]:
    _, membership = current
    rows = db.execute(
        select(Team, func.count(Membership.id))
        .outerjoin(Membership, Membership.team_id == Team.id)
        .where(Team.organization_id == membership.organization_id)
        .group_by(Team.id)
        .order_by(Team.name)
    ).all()
    return [TeamRead(id=t.id, name=t.name, member_count=n) for t, n in rows]


@router.post("", response_model=TeamRead, status_code=201)
def create_team(
    payload: TeamWrite,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> TeamRead:
    actor_user, membership = auth
    name = payload.name.strip()
    dup = db.scalar(
        select(Team).where(
            Team.organization_id == membership.organization_id,
            func.lower(Team.name) == name.lower(),
        )
    )
    if dup:
        raise HTTPException(status_code=409, detail="A team with that name already exists")
    team = Team(organization_id=membership.organization_id, name=name)
    db.add(team)
    db.flush()
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=actor_user.id,
        action="team.created",
        target_type="team",
        target_id=team.id,
        payload={"name": name},
    )
    db.commit()
    db.refresh(team)
    return TeamRead(id=team.id, name=team.name, member_count=0)


@router.patch("/{team_id}", response_model=TeamRead)
def rename_team(
    team_id: uuid.UUID,
    payload: TeamWrite,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> TeamRead:
    _actor, membership = auth
    team = db.scalar(
        select(Team).where(Team.id == team_id, Team.organization_id == membership.organization_id)
    )
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    team.name = payload.name.strip()
    db.commit()
    db.refresh(team)
    count = db.scalar(select(func.count(Membership.id)).where(Membership.team_id == team.id)) or 0
    return TeamRead(id=team.id, name=team.name, member_count=count)


@router.delete("/{team_id}", status_code=204)
def delete_team(
    team_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    actor_user, membership = auth
    team = db.scalar(
        select(Team).where(Team.id == team_id, Team.organization_id == membership.organization_id)
    )
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    # memberships.team_id is ON DELETE SET NULL — members detach; a detached
    # supervisor regains the org-wide default.
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=actor_user.id,
        action="team.deleted",
        target_type="team",
        target_id=team.id,
        payload={"name": team.name},
    )
    db.delete(team)
    db.commit()
