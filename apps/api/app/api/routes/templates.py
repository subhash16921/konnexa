from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.db.session import get_db
from app.models.templates import Template
from app.schemas.templates import TemplateCreate, TemplateRead

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateRead])
def list_templates(
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Template]:
    stmt = (
        select(Template)
        .where(Template.organization_id == organization_id)
        .order_by(Template.kind.asc(), Template.name.asc())
        .limit(100)
    )
    return list(db.scalars(stmt))


@router.post("", response_model=TemplateRead, status_code=201)
def create_template(
    payload: TemplateCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Template:
    template = Template(organization_id=organization_id, **payload.model_dump())
    db.add(template)
    db.commit()
    db.refresh(template)
    return template

