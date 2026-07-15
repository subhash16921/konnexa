"""Tenant-visible entitlement state on GET/PATCH /v1/organizations/me (Story 1.4).

The map carries *effective* booleans for all seven services — what the web UI
renders (AD-3: the UI never enforces; the server does).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.entitlements import OrgEntitlement
from app.models.identity import Membership, Organization, User
from app.services.entitlements import SERVICES


def _auth_for(db, org):
    user = User(
        email=f"owner@{org.slug}.example",
        full_name="Owner",
        password_hash=hash_password("x" * 10),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role="owner", billing_access=True))
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role="owner")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def bare_org(db, org):
    o = Organization(name="Bare Me Org", slug="bare-me-org")
    db.add(o)
    db.commit()
    return o


def test_me_includes_full_entitlement_map(client, db, org):
    resp = client.get("/v1/organizations/me", headers=_auth_for(db, org))
    assert resp.status_code == 200, resp.text
    ents = resp.json()["entitlements"]
    assert set(ents) == set(SERVICES)
    assert all(v is True for v in ents.values())  # conftest org holds all seven


def test_me_bare_org_all_false(client, db, bare_org):
    ents = client.get("/v1/organizations/me", headers=_auth_for(db, bare_org)).json()[
        "entitlements"
    ]
    assert set(ents) == set(SERVICES)
    assert all(v is False for v in ents.values())


def test_me_trial_org_exactly_trial_services(client, db, org):
    resp = client.post(
        "/v1/auth/register",
        json={
            "org_name": "Trial Me Org",
            "org_slug": "trial-me-org",
            "full_name": "Owner",
            "email": "owner@trial-me.example",
            "password": "a-strong-password",
        },
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]

    ents = client.get("/v1/organizations/me", headers={"Authorization": f"Bearer {token}"}).json()[
        "entitlements"
    ]
    granted = {s for s, v in ents.items() if v}
    assert granted == {"whatsapp:inbound", "whatsapp:outbound", "voice:outbound"}


def test_me_expired_trial_reads_false(client, db, bare_org):
    now = datetime.now(UTC)
    db.add(
        OrgEntitlement(
            organization_id=bare_org.id,
            service="whatsapp:outbound",
            granted=True,
            effective_at=now - timedelta(days=20),
            expires_at=now - timedelta(days=6),
        )
    )
    db.commit()
    ents = client.get("/v1/organizations/me", headers=_auth_for(db, bare_org)).json()[
        "entitlements"
    ]
    assert ents["whatsapp:outbound"] is False


def test_patch_me_response_carries_entitlements(client, db, org):
    resp = client.patch(
        "/v1/organizations/me",
        headers=_auth_for(db, org),
        json={"name": "Renamed Org"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["name"] == "Renamed Org"
    assert set(body["entitlements"]) == set(SERVICES)

    # rename really persisted
    db.expire_all()
    assert db.scalar(select(Organization).where(Organization.id == org.id)).name == "Renamed Org"


# ── PATCH /me hardening (ID-38) ───────────────────────────────────────────────


def _auth_with_role(db, org, role, email_prefix):
    user = User(
        email=f"{email_prefix}@{org.slug}.example",
        full_name=role.title(),
        password_hash=hash_password("x" * 10),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=role))
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role=role)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("role", ["agent", "supervisor", "viewer"])
def test_patch_me_forbidden_for_non_admin_roles(client, db, org, role):
    resp = client.patch(
        "/v1/organizations/me",
        json={"name": "Hijacked Org"},
        headers=_auth_with_role(db, org, role, f"{role}-patch"),
    )
    assert resp.status_code == 403

    db.expire_all()
    assert db.get(Organization, org.id).name == "Test Org"


def test_patch_me_allowed_for_admin(client, db, org):
    resp = client.patch(
        "/v1/organizations/me",
        json={"name": "Renamed By Admin"},
        headers=_auth_with_role(db, org, "admin", "admin-patch"),
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Renamed By Admin"


def test_patch_me_cannot_change_seat_limit(client, db, org):
    """seat_limit is billing policy (platform staff only) — a tenant sending it
    must not change the stored value (the field is ignored, not honoured)."""
    original = org.seat_limit
    resp = client.patch(
        "/v1/organizations/me",
        json={"name": "Seat Grab", "seat_limit": 500},
        headers=_auth_for(db, org),
    )
    assert resp.status_code == 200
    assert resp.json()["seat_limit"] == original

    db.expire_all()
    assert db.get(Organization, org.id).seat_limit == original
