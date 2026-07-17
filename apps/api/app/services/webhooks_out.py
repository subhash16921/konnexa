"""Outbound webhooks — deliver signed event callbacks to customer endpoints.

Each delivery is a POST with an ``X-Konnexa-Signature`` header:
``sha256=<hmac(secret, raw_body)>`` so the receiver can verify authenticity.
Delivery is best-effort and fired from a background task so it never blocks the
originating request; failures are recorded on the endpoint (a durable retry
queue is a later hardening — noted, not built here).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy import select

from app.db.session import SessionLocal, set_org_context
from app.models.ops import WebhookEndpoint

log = logging.getLogger(__name__)

# The event types a customer can subscribe to (id → human label).
EVENT_TYPES: dict[str, str] = {
    "contact.created": "A contact was created",
    "message.received": "An inbound message arrived",
    "call.completed": "A call finished",
}

_TIMEOUT = httpx.Timeout(5.0)
_MAX_FAILURES_BEFORE_DISABLE = 20


def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(24)


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def emit(organization_id: uuid.UUID, event_type: str, data: dict) -> None:
    """Fire an event to every active endpoint subscribed to it. Safe to hand to
    BackgroundTasks — opens its own session and never raises to the caller."""
    try:
        with SessionLocal() as db:
            set_org_context(db, organization_id)
            endpoints = db.scalars(
                select(WebhookEndpoint).where(
                    WebhookEndpoint.organization_id == organization_id,
                    WebhookEndpoint.active.is_(True),
                )
            ).all()
            targets = [e for e in endpoints if event_type in e.events.split()]
            if not targets:
                return
            body = json.dumps(
                {
                    "event": event_type,
                    "created_at": datetime.now(UTC).isoformat(),
                    "data": data,
                },
                separators=(",", ":"),
            ).encode()
            for endpoint in targets:
                _deliver(db, endpoint, event_type, body)
            db.commit()
    except Exception:  # noqa: BLE001 — outbound delivery must never break the request
        log.exception("webhook emit failed for %s", event_type)


def _deliver(db, endpoint: WebhookEndpoint, event_type: str, body: bytes) -> None:
    now = datetime.now(UTC)
    try:
        resp = httpx.post(
            endpoint.url,
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Konnexa-Event": event_type,
                "X-Konnexa-Signature": sign(endpoint.secret, body),
            },
            timeout=_TIMEOUT,
        )
        if resp.status_code >= 400:
            _record_failure(endpoint, f"HTTP {resp.status_code}")
        else:
            endpoint.last_delivery_at = now
            endpoint.last_error = None
            endpoint.failure_count = 0
    except Exception as exc:  # noqa: BLE001
        _record_failure(endpoint, str(exc)[:280])


def _record_failure(endpoint: WebhookEndpoint, reason: str) -> None:
    endpoint.failure_count += 1
    endpoint.last_error = reason
    # Auto-disable a chronically failing endpoint so we stop hammering a dead
    # URL; the customer re-enables after fixing it.
    if endpoint.failure_count >= _MAX_FAILURES_BEFORE_DISABLE:
        endpoint.active = False
