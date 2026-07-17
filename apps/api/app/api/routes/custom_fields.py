"""Custom-field schema management. Definitions are owner/admin-managed; the
list is readable by any member so the contacts UI can render the fields."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.crm import CustomFieldDef
from app.services import custom_fields as svc

router = APIRouter(prefix="/custom-fields", tags=["custom-fields"])

_TYPES = {"text", "number", "date", "select", "boolean"}


class FieldRead(BaseModel):
    id: uuid.UUID
    key: str
    label: str
    field_type: str
    options: list[str] | None
    required: bool
    sort_order: int

    model_config = {"from_attributes": True}


class FieldWrite(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    field_type: str = "text"
    options: list[str] | None = None
    required: bool = False
    sort_order: int = 0


@router.get("", response_model=list[FieldRead])
def list_fields(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CustomFieldDef]:
    _, membership = current
    return svc.load_defs(db, membership.organization_id)


@router.post("", response_model=FieldRead, status_code=201)
def create_field(
    payload: FieldWrite,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> CustomFieldDef:
    _, membership = auth
    if payload.field_type not in _TYPES:
        raise HTTPException(status_code=422, detail=f"field_type must be one of {sorted(_TYPES)}")
    key = svc.normalise_key(payload.label)
    if not svc.KEY_RE.match(key):
        raise HTTPException(status_code=422, detail="Label must start with a letter")
    if db.scalar(
        select(CustomFieldDef).where(
            CustomFieldDef.organization_id == membership.organization_id,
            CustomFieldDef.key == key,
        )
    ):
        raise HTTPException(status_code=409, detail="A field with that name already exists")
    field = CustomFieldDef(
        organization_id=membership.organization_id,
        key=key,
        label=payload.label.strip(),
        field_type=payload.field_type,
        options=payload.options if payload.field_type == "select" else None,
        required=payload.required,
        sort_order=payload.sort_order,
    )
    db.add(field)
    db.commit()
    db.refresh(field)
    return field


@router.patch("/{field_id}", response_model=FieldRead)
def update_field(
    field_id: uuid.UUID,
    payload: FieldWrite,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> CustomFieldDef:
    _, membership = auth
    field = db.scalar(
        select(CustomFieldDef).where(
            CustomFieldDef.id == field_id,
            CustomFieldDef.organization_id == membership.organization_id,
        )
    )
    if not field:
        raise HTTPException(status_code=404, detail="Field not found")
    if payload.field_type not in _TYPES:
        raise HTTPException(status_code=422, detail="Invalid field_type")
    # `key` is immutable (contact values are stored under it) — only presentation
    # and validation attributes change.
    field.label = payload.label.strip()
    field.field_type = payload.field_type
    field.options = payload.options if payload.field_type == "select" else None
    field.required = payload.required
    field.sort_order = payload.sort_order
    db.commit()
    db.refresh(field)
    return field


@router.delete("/{field_id}", status_code=204)
def delete_field(
    field_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    _, membership = auth
    field = db.scalar(
        select(CustomFieldDef).where(
            CustomFieldDef.id == field_id,
            CustomFieldDef.organization_id == membership.organization_id,
        )
    )
    if not field:
        raise HTTPException(status_code=404, detail="Field not found")
    # The definition is removed; existing contact values under this key remain
    # in metadata (harmless) and simply stop being rendered/validated.
    db.delete(field)
    db.commit()
