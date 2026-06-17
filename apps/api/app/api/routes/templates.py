from __future__ import annotations

import uuid

import redis as redis_lib
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.core.cache import cache_bust, cache_get, cache_set
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.templates import Template
from app.schemas.common import decode_cursor
from app.schemas.templates import TemplateCreate, TemplateRead

router = APIRouter(prefix="/templates", tags=["templates"])

_CACHE_KEY = "cache:templates:{}"


_DEFAULT_LIMIT = 50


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
        cached = cache_get(r, _CACHE_KEY.format(organization_id))
        if cached is not None:
            return cached

    stmt = (
        select(Template)
        .where(Template.organization_id == organization_id)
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
        )
    return templates


@router.post("", response_model=TemplateRead, status_code=201)
def create_template(
    payload: TemplateCreate,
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
