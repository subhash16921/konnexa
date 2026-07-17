from __future__ import annotations

import uuid
from datetime import UTC, datetime

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.core.cache import cache_bust, cache_epoch, cache_get, cache_set
from app.core.permissions import require_role
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.templates import Campaign, Template
from app.schemas.common import decode_cursor
from app.schemas.templates import TemplateCreate, TemplateRead, TemplateUpdate

router = APIRouter(prefix="/templates", tags=["templates"])

_CACHE_KEY = "cache:templates:{}"

_DEFAULT_LIMIT = 50


@router.get("/{template_id}", response_model=TemplateRead)
def get_template(
    template_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Template:
    template = db.get(Template, template_id)
    if not template or template.organization_id != organization_id or template.deleted_at:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return template


@router.get("", response_model=list[TemplateRead])
def list_templates(
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_DEFAULT_LIMIT, ge=1, le=200),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
):
    use_cache = after is None and limit == _DEFAULT_LIMIT
    if use_cache:
        # Epoch BEFORE reading the DB — see cache_epoch: a concurrent write's
        # bust must invalidate this read's later cache_set.
        read_epoch = cache_epoch(r, _CACHE_KEY.format(organization_id))
        cached = cache_get(r, _CACHE_KEY.format(organization_id))
        if cached is not None:
            return cached

    stmt = (
        select(Template)
        .where(Template.organization_id == organization_id, Template.deleted_at.is_(None))
        .order_by(Template.kind.asc(), Template.name.asc(), Template.id.asc())
        .limit(limit)
    )

    if after:
        try:
            kind_val, name_val, id_val = decode_cursor(after)
            cursor_id = uuid.UUID(id_val)
            stmt = stmt.where(
                or_(
                    Template.kind > kind_val,
                    and_(Template.kind == kind_val, Template.name > name_val),
                    and_(
                        Template.kind == kind_val,
                        Template.name == name_val,
                        Template.id > cursor_id,
                    ),
                )
            )
        except Exception:
            pass

    templates = list(db.scalars(stmt))
    if use_cache:
        cache_set(
            r,
            _CACHE_KEY.format(organization_id),
            [TemplateRead.model_validate(t).model_dump(mode="json") for t in templates],
            epoch=read_epoch,
        )
    return templates


@router.post("", response_model=TemplateRead, status_code=201)
def create_template(
    payload: TemplateCreate,
    # Templates map to Meta-approved WhatsApp content and DLT-registered SMS
    # content — provider/compliance surface, managed by supervisors+; agents
    # USE templates via the inbox picker (Freshdesk canned-response norm).
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Template:
    template = Template(organization_id=organization_id, **payload.model_dump())
    db.add(template)
    db.commit()
    db.refresh(template)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return template


def _assert_not_in_active_campaign(db: Session, template_id: uuid.UUID) -> None:
    """A live campaign re-reads its template every batch — an edit mid-send
    silently rewrites the remaining blast, and a delete pauses it. Force an
    explicit pause first (409), so nothing changes under an active send."""
    active = db.scalar(
        select(Campaign.name).where(
            Campaign.template_id == template_id,
            Campaign.status == "active",
        )
    )
    if active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Template is in use by the active campaign '{active}' — pause it first",
        )


@router.patch("/{template_id}", response_model=TemplateRead)
def update_template(
    template_id: uuid.UUID,
    payload: TemplateUpdate,
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Template:
    template = db.get(Template, template_id)
    if not template or template.organization_id != organization_id or template.deleted_at:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    _assert_not_in_active_campaign(db, template.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(template, field, value)
    db.commit()
    db.refresh(template)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return template


@router.delete("/{template_id}", status_code=204)
def delete_template(
    template_id: uuid.UUID,
    # Soft-deleting a template pauses any live campaign using it.
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> None:
    template = db.get(Template, template_id)
    if not template or template.organization_id != organization_id or template.deleted_at:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    _assert_not_in_active_campaign(db, template.id)
    # Soft delete — 30-day archive window before permanent removal
    template.deleted_at = datetime.now(UTC)
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))
