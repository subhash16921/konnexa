"""Platform-admin entitlement management (Story 1.3).

GET panel data + PATCH grant/revoke with audit and cache invalidation.
Role gates: sales may read, only platform_admin may write.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.security import create_platform_token, hash_platform_password
from app.models.crm import Contact
from app.models.entitlements import OrgEntitlement
from app.models.identity import Organization, PlatformAuditLog, PlatformUser
from app.models.messaging import Conversation
from app.services.entitlements import SERVICES


@pytest.fixture
def platform_admin(db):
    admin = PlatformUser(
        email="ent-admin@example.com",
        full_name="Ent Admin",
        password_hash=hash_platform_password("admin-password-123"),
        platform_role="platform_admin",
    )
    db.add(admin)
    db.commit()
    return admin


@pytest.fixture
def sales_user(db):
    sales = PlatformUser(
        email="ent-sales@example.com",
        full_name="Ent Sales",
        password_hash=hash_platform_password("sales-password-456"),
        platform_role="sales",
    )
    db.add(sales)
    db.commit()
    return sales


@pytest.fixture
def plain_org(db, org):
    """Console-style org with zero entitlement rows (org fixture keeps TEST org alive)."""
    o = Organization(name="Ent Plain Org", slug="ent-plain-org")
    db.add(o)
    db.commit()
    return o


def _headers(user: PlatformUser) -> dict:
    token = create_platform_token(user_id=str(user.id), role=user.platform_role, email=user.email)
    return {"Authorization": f"Bearer {token}"}


def _get(client, headers, org_id):
    return client.get(f"/internal/platform/orgs/{org_id}/entitlements", headers=headers)


def _patch(client, headers, org_id, changes):
    return client.patch(
        f"/internal/platform/orgs/{org_id}/entitlements",
        headers=headers,
        json={"changes": changes},
    )


# ── GET: panel data ───────────────────────────────────────────────────────────


def test_get_returns_all_seven_with_defaults(client, sales_user, plain_org):
    resp = _get(client, _headers(sales_user), plain_org.id)
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert {i["service"] for i in items} == set(SERVICES)
    for i in items:
        assert i["granted"] is False
        assert i["effective"] is False
        assert i["effective_at"] is None
        assert i["expires_at"] is None


def test_get_shows_trial_dates_and_expired_grant_not_effective(client, sales_user, db, plain_org):
    now = datetime.now(UTC)
    db.add(
        OrgEntitlement(
            organization_id=plain_org.id,
            service="whatsapp:outbound",
            granted=True,
            effective_at=now - timedelta(days=1),
            expires_at=now + timedelta(days=13),
        )
    )
    db.add(
        OrgEntitlement(
            organization_id=plain_org.id,
            service="voice:outbound",
            granted=True,
            effective_at=now - timedelta(days=20),
            expires_at=now - timedelta(days=6),  # expired trial
        )
    )
    db.commit()

    items = {i["service"]: i for i in _get(client, _headers(sales_user), plain_org.id).json()}
    live = items["whatsapp:outbound"]
    assert live["granted"] is True and live["effective"] is True
    assert live["expires_at"] is not None
    dead = items["voice:outbound"]
    assert dead["granted"] is True and dead["effective"] is False


# ── PATCH: grant / revoke semantics ──────────────────────────────────────────


def test_patch_grant_upserts_audits_and_returns_state(client, platform_admin, db, plain_org):
    resp = _patch(client, _headers(platform_admin), plain_org.id, {"sms:outbound": True})
    assert resp.status_code == 200, resp.text
    items = {i["service"]: i for i in resp.json()}
    assert items["sms:outbound"]["granted"] is True
    assert items["sms:outbound"]["effective"] is True
    assert items["sms:outbound"]["expires_at"] is None

    row = db.scalar(
        select(OrgEntitlement).where(
            OrgEntitlement.organization_id == plain_org.id,
            OrgEntitlement.service == "sms:outbound",
        )
    )
    assert row is not None and row.granted is True and row.expires_at is None

    audit = db.scalar(
        select(PlatformAuditLog).where(
            PlatformAuditLog.action == "update_entitlements",
            PlatformAuditLog.resource_id == str(plain_org.id),
        )
    )
    assert audit is not None
    assert audit.actor_email == platform_admin.email
    assert audit.resource_type == "organization"
    change = audit.meta["changes"]["sms:outbound"]
    assert change["before"] == {"granted": False, "effective": False, "expires_at": None}
    assert change["after"] == {"granted": True, "effective": True, "expires_at": None}


def test_patch_grant_converts_trial_to_paid(client, platform_admin, db, plain_org):
    now = datetime.now(UTC)
    db.add(
        OrgEntitlement(
            organization_id=plain_org.id,
            service="whatsapp:outbound",
            granted=True,
            effective_at=now,
            expires_at=now + timedelta(days=14),
        )
    )
    db.commit()

    resp = _patch(client, _headers(platform_admin), plain_org.id, {"whatsapp:outbound": True})
    assert resp.status_code == 200, resp.text

    row = db.scalar(
        select(OrgEntitlement).where(
            OrgEntitlement.organization_id == plain_org.id,
            OrgEntitlement.service == "whatsapp:outbound",
        )
    )
    db.refresh(row)
    assert row.granted is True
    assert row.expires_at is None  # paid grants never expire
    # conversion stays distinguishable from a no-op: expiry visible before, cleared after
    audit = db.scalar(
        select(PlatformAuditLog).where(PlatformAuditLog.action == "update_entitlements")
    )
    change = audit.meta["changes"]["whatsapp:outbound"]
    assert change["before"]["effective"] is True and change["after"]["effective"] is True
    assert change["before"]["expires_at"] is not None
    assert change["after"]["expires_at"] is None


def test_patch_revoke_keeps_row(client, platform_admin, db, plain_org):
    headers = _headers(platform_admin)
    assert _patch(client, headers, plain_org.id, {"ai_assist": True}).status_code == 200
    resp = _patch(client, headers, plain_org.id, {"ai_assist": False})
    assert resp.status_code == 200, resp.text
    items = {i["service"]: i for i in resp.json()}
    assert items["ai_assist"]["granted"] is False

    rows = db.scalars(
        select(OrgEntitlement).where(
            OrgEntitlement.organization_id == plain_org.id,
            OrgEntitlement.service == "ai_assist",
        )
    ).all()
    assert len(rows) == 1  # revoked, never deleted
    db.refresh(rows[0])
    assert rows[0].granted is False


def test_patch_multiple_services_single_audit_row(client, platform_admin, db, plain_org):
    resp = _patch(
        client,
        _headers(platform_admin),
        plain_org.id,
        {"sms:inbound": True, "sms:outbound": True},
    )
    assert resp.status_code == 200, resp.text
    audits = db.scalars(
        select(PlatformAuditLog).where(PlatformAuditLog.action == "update_entitlements")
    ).all()
    assert len(audits) == 1
    assert set(audits[0].meta["changes"]) == {"sms:inbound", "sms:outbound"}


def test_patch_regrant_preserves_original_grant_date(client, platform_admin, db, plain_org):
    headers = _headers(platform_admin)
    assert _patch(client, headers, plain_org.id, {"sms:outbound": True}).status_code == 200
    row = db.scalar(
        select(OrgEntitlement).where(
            OrgEntitlement.organization_id == plain_org.id,
            OrgEntitlement.service == "sms:outbound",
        )
    )
    original = row.effective_at

    assert _patch(client, headers, plain_org.id, {"sms:outbound": True}).status_code == 200
    db.refresh(row)
    assert row.effective_at == original  # re-grant of active paid service is a no-op


def test_patch_concurrent_grant_conflict_409(client, platform_admin, db, plain_org, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    def _raise(*a, **k):
        raise IntegrityError("stmt", {}, Exception("uq_org_entitlements_org_service"))

    monkeypatch.setattr(db, "commit", _raise)
    resp = _patch(client, _headers(platform_admin), plain_org.id, {"sms:outbound": True})
    assert resp.status_code == 409
    assert "concurrently" in resp.json()["detail"]


# ── Role gates and validation ────────────────────────────────────────────────


def test_sales_cannot_patch(client, sales_user, plain_org):
    resp = _patch(client, _headers(sales_user), plain_org.id, {"sms:outbound": True})
    assert resp.status_code == 403
    assert "platform_admin role required" in resp.json()["detail"]


def test_patch_unknown_service_422(client, platform_admin, plain_org):
    resp = _patch(client, _headers(platform_admin), plain_org.id, {"email:outbound": True})
    assert resp.status_code == 422


def test_patch_empty_changes_422(client, platform_admin, plain_org):
    resp = _patch(client, _headers(platform_admin), plain_org.id, {})
    assert resp.status_code == 422


def test_bad_org_id_400_and_missing_org_404(client, platform_admin):
    headers = _headers(platform_admin)
    assert _get(client, headers, "not-a-uuid").status_code == 400
    assert _get(client, headers, uuid.uuid4()).status_code == 404
    assert _patch(client, headers, "not-a-uuid", {"ai_assist": True}).status_code == 400
    assert _patch(client, headers, uuid.uuid4(), {"ai_assist": True}).status_code == 404


# ── AC-2 round trip: change bites on the org's next action, no re-login ──────


def test_grant_then_revoke_takes_effect_immediately(client, platform_admin, db, plain_org):
    contact = Contact(organization_id=plain_org.id, display_name="RT")
    db.add(contact)
    db.flush()
    convo = Conversation(organization_id=plain_org.id, contact_id=contact.id, channel_type="sms")
    db.add(convo)
    db.commit()

    # Message POST is role-guarded now — mint a member token for the plain org.
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    tenant_owner = User(
        email="owner@ent-plain.example",
        full_name="Plain Owner",
        password_hash=hash_password("x" * 10),
    )
    db.add(tenant_owner)
    db.flush()
    db.add(Membership(organization_id=plain_org.id, user_id=tenant_owner.id, role="owner"))
    db.commit()
    tenant_token = create_access_token(
        user_id=str(tenant_owner.id), org_id=str(plain_org.id), role="owner"
    )
    tenant_headers = {"Authorization": f"Bearer {tenant_token}"}
    msg = {"conversation_id": str(convo.id), "direction": "outbound", "body": "hi"}
    admin = _headers(platform_admin)

    # not entitled yet → denied (also primes the cache with the deny snapshot)
    denied = client.post("/v1/conversations/messages", json=msg, headers=tenant_headers)
    assert denied.status_code == 403

    # staff grants → very next action succeeds (cache invalidated by PATCH)
    assert _patch(client, admin, plain_org.id, {"sms:outbound": True}).status_code == 200
    allowed = client.post("/v1/conversations/messages", json=msg, headers=tenant_headers)
    assert allowed.status_code == 201, allowed.text

    # staff revokes → very next action is denied again
    assert _patch(client, admin, plain_org.id, {"sms:outbound": False}).status_code == 200
    revoked = client.post("/v1/conversations/messages", json=msg, headers=tenant_headers)
    assert revoked.status_code == 403
    assert revoked.json()["detail"] == "entitlement_missing: sms:outbound"
