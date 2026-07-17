"""Outbound-webhook management (staff UI, owner/admin): register endpoints that
receive signed event callbacks, choose which events, revoke, and send a test."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.audit_logs import write_audit_log
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.ops import WebhookEndpoint
from app.services import webhooks_out as svc

router = APIRouter(prefix="/webhook-endpoints", tags=["webhooks"])


class EndpointCreate(BaseModel):
    url: str = Field(min_length=1, max_length=500)
    events: list[str] = Field(default_factory=list)

    @field_validator("url")
    @classmethod
    def _https(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("Webhook URL must be https://")
        return v


class EndpointRead(BaseModel):
    id: uuid.UUID
    url: str
    events: list[str]
    active: bool
    last_delivery_at: datetime | None
    last_error: str | None
    failure_count: int
    created_at: datetime
    # Present only in the create response.
    secret: str | None = None


def _read(e: WebhookEndpoint, secret: str | None = None) -> EndpointRead:
    return EndpointRead(
        id=e.id,
        url=e.url,
        events=e.events.split(),
        active=e.active,
        last_delivery_at=e.last_delivery_at,
        last_error=e.last_error,
        failure_count=e.failure_count,
        created_at=e.created_at,
        secret=secret,
    )


@router.get("/events")
def list_event_types(_auth: tuple = Depends(require_role("owner", "admin"))) -> dict[str, str]:
    return svc.EVENT_TYPES


@router.get("", response_model=list[EndpointRead])
def list_endpoints(
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> list[EndpointRead]:
    _, membership = auth
    rows = db.scalars(
        select(WebhookEndpoint)
        .where(WebhookEndpoint.organization_id == membership.organization_id)
        .order_by(WebhookEndpoint.created_at.desc())
    ).all()
    return [_read(e) for e in rows]


@router.post("", response_model=EndpointRead, status_code=201)
def create_endpoint(
    payload: EndpointCreate,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> EndpointRead:
    user, membership = auth
    events = [e for e in dict.fromkeys(payload.events) if e in svc.EVENT_TYPES]
    if not events:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one valid event type is required",
        )
    secret = svc.new_secret()
    endpoint = WebhookEndpoint(
        organization_id=membership.organization_id,
        url=payload.url,
        secret=secret,
        events=" ".join(events),
        created_by_user_id=user.id,
    )
    db.add(endpoint)
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="webhook.created",
        target_type="webhook_endpoint",
        payload={"url": endpoint.url, "events": events},
    )
    db.commit()
    db.refresh(endpoint)
    return _read(endpoint, secret=secret)


def _endpoint_or_404(db, endpoint_id, org_id) -> WebhookEndpoint:
    e = db.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == endpoint_id, WebhookEndpoint.organization_id == org_id
        )
    )
    if not e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint not found")
    return e


class EndpointUpdate(BaseModel):
    active: bool


@router.patch("/{endpoint_id}", response_model=EndpointRead)
def update_endpoint(
    endpoint_id: uuid.UUID,
    payload: EndpointUpdate,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> EndpointRead:
    _, membership = auth
    e = _endpoint_or_404(db, endpoint_id, membership.organization_id)
    e.active = payload.active
    if payload.active:
        e.failure_count = 0  # re-enabling clears the failure streak
    db.commit()
    db.refresh(e)
    return _read(e)


@router.delete("/{endpoint_id}", status_code=204)
def delete_endpoint(
    endpoint_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    user, membership = auth
    e = _endpoint_or_404(db, endpoint_id, membership.organization_id)
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="webhook.deleted",
        target_type="webhook_endpoint",
        target_id=e.id,
        payload={"url": e.url},
    )
    db.delete(e)
    db.commit()


@router.post("/{endpoint_id}/test", status_code=202)
def test_endpoint(
    endpoint_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Fire a synthetic `ping` event at the endpoint so the customer can confirm
    receipt + signature verification. Runs inline and reports the outcome."""
    _, membership = auth
    e = _endpoint_or_404(db, endpoint_id, membership.organization_id)
    import json

    body = json.dumps({"event": "ping", "data": {"message": "Konnexa test event"}}).encode()
    svc._deliver(db, e, "ping", body)
    db.commit()
    db.refresh(e)
    return {"delivered": e.last_error is None, "last_error": e.last_error}
