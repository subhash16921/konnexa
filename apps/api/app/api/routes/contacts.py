from __future__ import annotations

import uuid

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_organization_id
from app.core.cache import cache_bust, cache_get, cache_set
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.crm import Contact, ContactChannel
from app.schemas.contacts import ContactCreate, ContactRead

router = APIRouter(prefix="/contacts", tags=["contacts"])

_CACHE_KEY = "cache:contacts:{}"


@router.get("/{contact_id}", response_model=ContactRead)
def get_contact(
    contact_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Contact:
    contact = db.scalar(
        select(Contact)
        .where(Contact.id == contact_id, Contact.organization_id == organization_id)
        .options(selectinload(Contact.channels))
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return contact


@router.get("", response_model=list[ContactRead])
def list_contacts(
    q: str | None = Query(default=None),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
):
    if not q:
        cached = cache_get(r, _CACHE_KEY.format(organization_id))
        if cached is not None:
            return cached

    stmt = (
        select(Contact)
        .where(Contact.organization_id == organization_id)
        .options(selectinload(Contact.channels))
        .order_by(Contact.updated_at.desc())
        .limit(100)
    )
    if q:
        stmt = stmt.where(Contact.display_name.ilike(f"%{q}%"))
    contacts = list(db.scalars(stmt))

    if not q:
        cache_set(
            r,
            _CACHE_KEY.format(organization_id),
            [ContactRead.model_validate(c).model_dump(mode="json") for c in contacts],
        )
    return contacts


@router.post("", response_model=ContactRead, status_code=201)
def create_contact(
    payload: ContactCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Contact:
    contact = Contact(
        organization_id=organization_id,
        display_name=payload.display_name,
        given_name=payload.given_name,
        family_name=payload.family_name,
        lifecycle_stage=payload.lifecycle_stage,
        source=payload.source,
        consent_status=payload.consent_status,
    )
    db.add(contact)
    db.flush()

    if payload.whatsapp_number:
        db.add(
            ContactChannel(
                organization_id=organization_id,
                contact_id=contact.id,
                channel_type="whatsapp",
                channel_value=payload.whatsapp_number,
                is_primary=True,
            )
        )

    if payload.phone_number:
        db.add(
            ContactChannel(
                organization_id=organization_id,
                contact_id=contact.id,
                channel_type="voice",
                channel_value=payload.phone_number,
                is_primary=not payload.whatsapp_number,
            )
        )

    db.commit()
    db.refresh(contact)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return contact
