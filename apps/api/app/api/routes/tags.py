from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.crm import Tag
from app.schemas.tags import TagCreate, TagRead

router = APIRouter(prefix="/tags", tags=["tags"])


@router.get("", response_model=list[TagRead])
def list_tags(
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Tag]:
    return list(
        db.scalars(
            select(Tag).where(Tag.organization_id == organization_id).order_by(Tag.name.asc())
        )
    )


@router.post("", response_model=TagRead, status_code=201)
def create_tag(
    payload: TagCreate,
    # Tag taxonomy is a management artifact (Aircall: admin-managed) — agents
    # APPLY tags to contacts, they don't create/delete the org-wide set.
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Tag:
    existing = db.scalar(
        select(Tag).where(
            Tag.organization_id == organization_id,
            Tag.name == payload.name,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A tag with this name already exists.",
        )
    tag = Tag(organization_id=organization_id, name=payload.name, color=payload.color)
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return tag


@router.delete("/{tag_id}", status_code=204)
def delete_tag(
    tag_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> None:
    tag = db.scalar(select(Tag).where(Tag.id == tag_id, Tag.organization_id == organization_id))
    if not tag:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tag not found")
    db.delete(tag)
    db.commit()
