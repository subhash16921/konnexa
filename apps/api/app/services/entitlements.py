"""The single entitlement implementation (architecture AD-2).

Every enforcement point — HTTP dependency (Story 1.2) or internal caller —
answers through check_entitlement(). Fail-closed: any uncertainty is a deny.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.redis import get_redis
from app.models.entitlements import OrgEntitlement

log = logging.getLogger(__name__)

SERVICE_VOICE_IN = "voice:inbound"
SERVICE_VOICE_OUT = "voice:outbound"
SERVICE_SMS_IN = "sms:inbound"
SERVICE_SMS_OUT = "sms:outbound"
SERVICE_WHATSAPP_IN = "whatsapp:inbound"
SERVICE_WHATSAPP_OUT = "whatsapp:outbound"
SERVICE_AI_ASSIST = "ai_assist"

# Canonical display order (staff console panels); SERVICES is the policy set.
SERVICE_ORDER: tuple[str, ...] = (
    SERVICE_VOICE_IN,
    SERVICE_VOICE_OUT,
    SERVICE_SMS_IN,
    SERVICE_SMS_OUT,
    SERVICE_WHATSAPP_IN,
    SERVICE_WHATSAPP_OUT,
    SERVICE_AI_ASSIST,
)

SERVICES: frozenset[str] = frozenset(SERVICE_ORDER)

# Trial scope is a product decision (PRD Q3, 2026-07-07): WhatsApp both ways +
# outbound calling only. voice:inbound and SMS are deliberately excluded — they
# require number/DLT onboarding that trials don't get.
TRIAL_SERVICES: tuple[str, ...] = (SERVICE_WHATSAPP_IN, SERVICE_WHATSAPP_OUT, SERVICE_VOICE_OUT)
TRIAL_DAYS = 14

# Safety-net TTL on top of explicit invalidation — a missed invalidation
# self-heals within 5 minutes instead of persisting stale grants forever.
_CACHE_TTL_SECONDS = 300


def _cache_key(org_id: uuid.UUID) -> str:
    return f"ent:{org_id}"


def _effective_grants(rows: list[OrgEntitlement]) -> dict[str, bool]:
    now = datetime.now(UTC)
    return {
        row.service: bool(
            row.granted
            and (row.effective_at is None or row.effective_at <= now)
            and (row.expires_at is None or row.expires_at > now)
        )
        for row in rows
    }


def _cache_ttl(rows: list[OrgEntitlement]) -> int:
    """TTL never outlives the nearest future expiry or start, so a cached snapshot
    can't keep honoring a grant past its expiry (or hiding one past its start)."""
    now = datetime.now(UTC)
    boundaries = [r.expires_at for r in rows if r.expires_at is not None and r.expires_at > now]
    boundaries += [
        r.effective_at for r in rows if r.effective_at is not None and r.effective_at > now
    ]
    if not boundaries:
        return _CACHE_TTL_SECONDS
    return max(1, min(_CACHE_TTL_SECONDS, int((min(boundaries) - now).total_seconds())))


def check_entitlement(db: Session, org_id: uuid.UUID, service: str) -> bool:
    """Return whether the org holds the service. Absent, expired, or unknown state = deny.

    An unknown *service id* raises ValueError instead of denying: service ids only
    ever come from this module's constants, so a mismatch is a programmer error to
    surface loudly, not a policy answer (Story 1.2 boundaries pass constants only).
    """
    if service not in SERVICES:
        raise ValueError(f"unknown entitlement service: {service!r}")

    try:
        cached = get_redis().get(_cache_key(org_id))
        if cached is not None:
            # Strict identity check: anything but literal true in the cached JSON
            # (poisoned value, version skew) falls back to deny, never to grant.
            return json.loads(cached).get(service, False) is True
    except Exception:  # noqa: BLE001 — cache trouble must never decide policy
        log.warning("entitlement cache read failed for org %s; using DB", org_id)

    try:
        rows = list(
            db.scalars(select(OrgEntitlement).where(OrgEntitlement.organization_id == org_id))
        )
        grants = _effective_grants(rows)
    except Exception:  # noqa: BLE001 — fail-closed on any uncertainty (AD-2)
        log.warning("entitlement DB read failed for org %s; denying %s", org_id, service)
        try:
            db.rollback()  # leave the shared request session usable after our failure
        except Exception:  # noqa: BLE001
            pass
        return False

    try:
        get_redis().set(_cache_key(org_id), json.dumps(grants), ex=_cache_ttl(rows))
    except Exception:  # noqa: BLE001 — caching is best-effort
        log.warning("entitlement cache write failed for org %s", org_id)

    return grants.get(service, False)


def ensure_entitled(db: Session, org_id: uuid.UUID, service: str) -> None:
    """Raise the standard 403 when the org lacks the service (AD-3 envelope).

    Use directly in endpoints whose service depends on the payload; use the
    require_entitlement() dependency in app.api.deps for fixed-service routes.
    """
    from fastapi import HTTPException

    if not check_entitlement(db, org_id, service):
        raise HTTPException(status_code=403, detail=f"entitlement_missing: {service}")


def ensure_any_entitled(db: Session, org_id: uuid.UUID, services: tuple[str, ...]) -> None:
    """Raise 403 unless the org holds at least one of the services (voice token rule)."""
    from fastapi import HTTPException

    if not any(check_entitlement(db, org_id, s) for s in services):
        raise HTTPException(status_code=403, detail=f"entitlement_missing: {' or '.join(services)}")


def invalidate_entitlements(org_id: uuid.UUID) -> None:
    """Drop the org's cached grants; next check re-reads the DB."""
    try:
        get_redis().delete(_cache_key(org_id))
    except Exception:  # noqa: BLE001 — TTL is the safety net if this fails
        log.warning("entitlement cache invalidation failed for org %s", org_id)


def list_entitlements(db: Session, org_id: uuid.UUID) -> list[OrgEntitlement]:
    """All stored grant rows for the org (staff console; absent services have no row)."""
    return list(db.scalars(select(OrgEntitlement).where(OrgEntitlement.organization_id == org_id)))


def entitlement_panel(db: Session, org_id: uuid.UUID) -> list[dict]:
    """The staff-console view: all seven services, stored rows merged over defaults.

    `granted` is the raw stored flag; `effective` is what enforcement computes now
    (a trial grant past its expiry is granted-but-not-effective).
    """
    rows = {row.service: row for row in list_entitlements(db, org_id)}
    effective = _effective_grants(list(rows.values()))
    panel = []
    for service in SERVICE_ORDER:
        row = rows.get(service)
        panel.append(
            {
                "service": service,
                "granted": bool(row.granted) if row else False,
                "effective": effective.get(service, False),
                "effective_at": row.effective_at if row else None,
                "expires_at": row.expires_at if row else None,
            }
        )
    return panel


def _audit_snapshot(row: OrgEntitlement | None, effective: bool) -> dict:
    """One side of an audit before/after pair: raw flag, effective answer, expiry."""
    return {
        "granted": bool(row.granted) if row else False,
        "effective": effective,
        "expires_at": row.expires_at.isoformat() if row and row.expires_at else None,
    }


def effective_entitlements(db: Session, org_id: uuid.UUID) -> dict[str, bool]:
    """Tenant-facing view: all seven services → effective grant, absent = False.

    Display path only (GET /v1/organizations/me) — enforcement stays with
    check_entitlement and its cache (AD-2).
    """
    effective = _effective_grants(list_entitlements(db, org_id))
    return {service: effective.get(service, False) for service in SERVICE_ORDER}


def set_entitlements(db: Session, org_id: uuid.UUID, changes: dict[str, bool]) -> dict[str, dict]:
    """Apply staff grant/revoke decisions; return per-service audit before → after.

    Grant = paid: effective now, never expires (overwrites any trial expiry — this
    is the convert-trial-to-paid path, UJ-1). Re-granting an already-active paid
    service is a no-op so the original grant date survives. Revoke flips
    granted=False on the existing row; rows are never deleted.
    Each audit side records {granted, effective, expires_at} so a trial→paid
    conversion (effective true→true but expiry cleared) stays distinguishable
    from a no-op. No commit: the caller owns the transaction and must invalidate
    the cache after committing.
    """
    unknown = set(changes) - SERVICES
    if unknown:
        raise ValueError(f"unknown entitlement services: {sorted(unknown)}")

    rows = {row.service: row for row in list_entitlements(db, org_id)}
    effective = _effective_grants(list(rows.values()))
    now = datetime.now(UTC)
    audit: dict[str, dict] = {}

    for service, granted in changes.items():
        row = rows.get(service)
        before = _audit_snapshot(row, effective.get(service, False))
        if granted:
            if row is None:
                row = OrgEntitlement(organization_id=org_id, service=service)
                db.add(row)
                rows[service] = row
            already_paid_active = (
                row.granted and row.expires_at is None and effective.get(service, False)
            )
            row.granted = True
            if not already_paid_active:
                row.effective_at = now
            row.expires_at = None
        elif row is not None:
            row.granted = False
        audit[service] = {"before": before, "after": _audit_snapshot(row, granted)}

    return audit


def grant_trial_entitlements(db: Session, org_id: uuid.UUID) -> None:
    """Insert the self-serve trial grants. No commit — the caller owns the transaction."""
    expires = datetime.now(UTC) + timedelta(days=TRIAL_DAYS)
    for service in TRIAL_SERVICES:
        db.add(
            OrgEntitlement(
                organization_id=org_id,
                service=service,
                granted=True,
                effective_at=datetime.now(UTC),
                expires_at=expires,
            )
        )
