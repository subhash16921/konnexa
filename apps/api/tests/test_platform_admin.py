"""Platform admin plane — login, bootstrap, role gates, user management, org admin.

The owner-invite lifecycle lives in test_owner_invite.py; this file covers the
auth/security surface around it.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.security import create_platform_token, hash_platform_password
from app.models.identity import PlatformAuditLog, PlatformUser

ADMIN_PW = "admin-password-123"
SALES_PW = "sales-password-456"


@pytest.fixture
def platform_admin(db):
    admin = PlatformUser(
        email="admin@example.com",
        full_name="Platform Admin",
        password_hash=hash_platform_password(ADMIN_PW),
        platform_role="platform_admin",
    )
    db.add(admin)
    db.commit()
    return admin


@pytest.fixture
def sales_user(db):
    sales = PlatformUser(
        email="sales@example.com",
        full_name="Sales Rep",
        password_hash=hash_platform_password(SALES_PW),
        platform_role="sales",
    )
    db.add(sales)
    db.commit()
    return sales


def _headers(user: PlatformUser) -> dict:
    token = create_platform_token(user_id=str(user.id), role=user.platform_role, email=user.email)
    return {"Authorization": f"Bearer {token}"}


def _create_org(client, headers, slug="gate-test"):
    r = client.post(
        "/internal/platform/orgs",
        headers=headers,
        json={
            "org_name": "Gate Test Org",
            "org_slug": slug,
            "owner_full_name": "Owner",
            "owner_email": f"owner-{slug}@example.com",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


# ── Login ─────────────────────────────────────────────────────────────────────


def test_login_success_returns_typed_token_and_audits(client, platform_admin, db):
    r = client.post(
        "/internal/platform/login",
        json={"email": platform_admin.email, "password": ADMIN_PW},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["platform_role"] == "platform_admin"
    assert body["access_token"]

    audit = db.scalar(select(PlatformAuditLog).where(PlatformAuditLog.action == "login"))
    assert audit is not None
    assert audit.actor_email == platform_admin.email


def test_login_wrong_password_401(client, platform_admin):
    r = client.post(
        "/internal/platform/login",
        json={"email": platform_admin.email, "password": "not-the-password"},
    )
    assert r.status_code == 401


def test_login_inactive_account_403(client, platform_admin, db):
    platform_admin.is_active = False
    db.commit()
    r = client.post(
        "/internal/platform/login",
        json={"email": platform_admin.email, "password": ADMIN_PW},
    )
    assert r.status_code == 403


def test_customer_token_rejected_on_platform_routes(client, org):
    r = client.post(
        "/v1/auth/register",
        json={
            "org_name": "Customer Org",
            "org_slug": "customer-org",
            "full_name": "Customer",
            "email": "customer@example.com",
            "password": "password-123",
        },
    )
    customer_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/internal/platform/me", headers=customer_headers).status_code == 401


def test_me_requires_token(client, org):
    assert client.get("/internal/platform/me").status_code == 401


# ── Bootstrap ─────────────────────────────────────────────────────────────────


def test_bootstrap_creates_first_admin_once(client, org, monkeypatch):
    monkeypatch.setenv("INTERNAL_ADMIN_KEY", "bootstrap-key")
    payload = {
        "email": "first-admin@example.com",
        "full_name": "First Admin",
        "password": "long-enough-password",
    }

    # wrong key rejected
    r = client.post(
        "/internal/platform/bootstrap", json=payload, headers={"X-Internal-Key": "wrong"}
    )
    assert r.status_code == 401

    r = client.post(
        "/internal/platform/bootstrap", json=payload, headers={"X-Internal-Key": "bootstrap-key"}
    )
    assert r.status_code == 201
    assert r.json()["platform_role"] == "platform_admin"

    # blocked once an admin exists
    r = client.post(
        "/internal/platform/bootstrap",
        json={**payload, "email": "second@example.com"},
        headers={"X-Internal-Key": "bootstrap-key"},
    )
    assert r.status_code == 409


def test_bootstrap_unconfigured_key_rejected(client, org, monkeypatch):
    monkeypatch.delenv("INTERNAL_ADMIN_KEY", raising=False)
    r = client.post(
        "/internal/platform/bootstrap",
        json={"email": "x@example.com", "full_name": "X", "password": "long-enough-pw"},
        headers={"X-Internal-Key": ""},
    )
    assert r.status_code == 401


# ── Platform user management (admin only) ─────────────────────────────────────


def test_sales_cannot_manage_platform_users(client, sales_user):
    headers = _headers(sales_user)
    assert client.get("/internal/platform/users", headers=headers).status_code == 403
    r = client.post(
        "/internal/platform/users",
        headers=headers,
        json={"email": "new@example.com", "full_name": "New", "password": "long-enough-pw"},
    )
    assert r.status_code == 403


def test_admin_creates_platform_user_via_invite_duplicate_409(client, platform_admin):
    headers = _headers(platform_admin)
    payload = {
        "email": "rep@example.com",
        "full_name": "Rep",
        "platform_role": "sales",
        "send_email": False,
    }
    r = client.post("/internal/platform/users", headers=headers, json=payload)
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["platform_role"] == "sales"
    assert body["user"]["password_set"] is False
    assert "/platform-admin/set-password?token=" in body["invite_url"]
    assert body["email_sent"] is False

    assert client.post("/internal/platform/users", headers=headers, json=payload).status_code == 409

    users = client.get("/internal/platform/users", headers=headers).json()
    assert {u["email"] for u in users} >= {platform_admin.email, "rep@example.com"}


# ── Role gates on org actions ─────────────────────────────────────────────────


def test_sales_can_create_and_list_but_not_approve_or_update(client, sales_user):
    headers = _headers(sales_user)
    created = _create_org(client, headers)
    org_id = created["org"]["id"]

    assert client.get("/internal/platform/orgs", headers=headers).status_code == 200
    assert (
        client.post(
            f"/internal/platform/orgs/{org_id}/approve", headers=headers, json={}
        ).status_code
        == 403
    )
    assert (
        client.post(f"/internal/platform/orgs/{org_id}/reject", headers=headers).status_code == 403
    )
    assert (
        client.patch(
            f"/internal/platform/orgs/{org_id}", headers=headers, json={"seat_limit": 5}
        ).status_code
        == 403
    )


# ── update_org / reject_org ───────────────────────────────────────────────────


def test_update_org_fields_and_errors(client, platform_admin):
    headers = _headers(platform_admin)
    created = _create_org(client, headers, slug="update-me")
    org_id = created["org"]["id"]

    r = client.patch(
        f"/internal/platform/orgs/{org_id}",
        headers=headers,
        json={"name": "Renamed Org", "seat_limit": 25, "is_active": False},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Renamed Org"
    assert body["seat_limit"] == 25
    assert body["is_active"] is False

    assert (
        client.patch(
            "/internal/platform/orgs/not-a-uuid", headers=headers, json={"seat_limit": 5}
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"/internal/platform/orgs/{uuid.uuid4()}", headers=headers, json={"seat_limit": 5}
        ).status_code
        == 404
    )


def test_reject_org_lifecycle(client, platform_admin):
    headers = _headers(platform_admin)
    created = _create_org(client, headers, slug="reject-me")
    org_id = created["org"]["id"]

    r = client.post(f"/internal/platform/orgs/{org_id}/reject", headers=headers)
    assert r.status_code == 200

    listing = client.get("/internal/platform/orgs", headers=headers).json()
    orgs = {o["slug"]: o for o in listing["items"]}
    assert orgs["reject-me"]["approval_status"] == "rejected"

    # terminal state: cannot re-reject or approve afterwards
    assert (
        client.post(f"/internal/platform/orgs/{org_id}/reject", headers=headers).status_code == 409
    )
    assert (
        client.post(
            f"/internal/platform/orgs/{org_id}/approve", headers=headers, json={}
        ).status_code
        == 409
    )


# ── Staff invite lifecycle (P0) ───────────────────────────────────────────────


def _token_from_url(url: str) -> str:
    from urllib.parse import parse_qs, urlparse

    return parse_qs(urlparse(url).query)["token"][0]


def _invite_staff(client, headers, email="newstaff@example.com"):
    r = client.post(
        "/internal/platform/users",
        headers=headers,
        json={"email": email, "full_name": "New Staff", "send_email": False},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_staff_invite_set_password_and_login(client, platform_admin):
    headers = _headers(platform_admin)
    created = _invite_staff(client, headers)
    raw = _token_from_url(created["invite_url"])

    # cannot log in before setting a password
    r = client.post(
        "/internal/platform/login",
        json={"email": "newstaff@example.com", "password": "whatever-password"},
    )
    assert r.status_code == 401

    details = client.get(f"/internal/platform/set-password?token={raw}")
    assert details.status_code == 200
    assert details.json()["email"] == "newstaff@example.com"

    r = client.post(
        "/internal/platform/set-password",
        json={"token": raw, "password": "chosen-password-1"},
    )
    assert r.status_code == 200
    assert r.json()["platform_role"] == "sales"

    # single use
    assert (
        client.post(
            "/internal/platform/set-password",
            json={"token": raw, "password": "other-password-2"},
        ).status_code
        == 410
    )

    # login now works
    r = client.post(
        "/internal/platform/login",
        json={"email": "newstaff@example.com", "password": "chosen-password-1"},
    )
    assert r.status_code == 200


def test_staff_resend_invite_rotates_and_409_after_activation(client, platform_admin):
    headers = _headers(platform_admin)
    created = _invite_staff(client, headers, email="rotate@example.com")
    old_raw = _token_from_url(created["invite_url"])
    user_id = created["user"]["id"]

    r = client.post(f"/internal/platform/users/{user_id}/resend-invite", headers=headers)
    assert r.status_code == 200
    new_raw = _token_from_url(r.json()["invite_url"])
    assert new_raw != old_raw
    assert client.get(f"/internal/platform/set-password?token={old_raw}").status_code == 404

    client.post(
        "/internal/platform/set-password", json={"token": new_raw, "password": "chosen-pass-12"}
    )
    assert (
        client.post(
            f"/internal/platform/users/{user_id}/resend-invite", headers=headers
        ).status_code
        == 409
    )


def test_update_platform_user_role_and_deactivate(client, platform_admin, sales_user):
    headers = _headers(platform_admin)

    r = client.patch(
        f"/internal/platform/users/{sales_user.id}",
        headers=headers,
        json={"platform_role": "platform_admin"},
    )
    assert r.status_code == 200
    assert r.json()["platform_role"] == "platform_admin"

    r = client.patch(
        f"/internal/platform/users/{sales_user.id}", headers=headers, json={"is_active": False}
    )
    assert r.status_code == 200
    assert r.json()["is_active"] is False

    # deactivated: login blocked and existing tokens rejected
    assert (
        client.post(
            "/internal/platform/login",
            json={"email": sales_user.email, "password": SALES_PW},
        ).status_code
        == 403
    )
    assert client.get("/internal/platform/me", headers=_headers(sales_user)).status_code == 401


def test_cannot_modify_own_account(client, platform_admin):
    headers = _headers(platform_admin)
    r = client.patch(
        f"/internal/platform/users/{platform_admin.id}",
        headers=headers,
        json={"is_active": False},
    )
    assert r.status_code == 400


def test_staff_forgot_password_flow(client, platform_admin, db):
    from app.models.identity import PlatformPasswordToken

    # unknown email: same response, no token created
    r = client.post("/internal/platform/forgot-password", json={"email": "ghost@example.com"})
    assert r.status_code == 200
    assert db.scalar(select(PlatformPasswordToken)) is None

    r = client.post("/internal/platform/forgot-password", json={"email": platform_admin.email})
    assert r.status_code == 200
    pt = db.scalar(select(PlatformPasswordToken))
    assert pt is not None and pt.purpose == "password_reset"

    # swap in a known hash to exercise the reset end-to-end
    from app.core.security import generate_url_token

    raw, token_hash = generate_url_token()
    pt.token_hash = token_hash
    db.commit()

    r = client.post(
        "/internal/platform/set-password", json={"token": raw, "password": "new-admin-pass-1"}
    )
    assert r.status_code == 200
    assert (
        client.post(
            "/internal/platform/login",
            json={"email": platform_admin.email, "password": "new-admin-pass-1"},
        ).status_code
        == 200
    )


# ── Org detail / members / audit / retry (P1) ─────────────────────────────────


def test_org_detail_and_members(client, platform_admin):
    headers = _headers(platform_admin)
    created = _create_org(client, headers, slug="detail-org")
    org_id = created["org"]["id"]

    r = client.get(f"/internal/platform/orgs/{org_id}", headers=headers)
    assert r.status_code == 200
    detail = r.json()
    assert detail["slug"] == "detail-org"
    assert detail["owner_email"] == created["owner_email"]
    assert detail["owner_activated"] is False
    assert detail["member_count"] == 1
    assert detail["approval_status"] == "pending"

    members = client.get(f"/internal/platform/orgs/{org_id}/members", headers=headers).json()
    assert len(members) == 1
    assert members[0]["role"] == "owner"
    assert members[0]["email"] == created["owner_email"]

    assert client.get(f"/internal/platform/orgs/{uuid.uuid4()}", headers=headers).status_code == 404


def test_org_audit_trail_admin_only(client, platform_admin, sales_user):
    admin_headers = _headers(platform_admin)
    created = _create_org(client, admin_headers, slug="audit-org")
    org_id = created["org"]["id"]
    client.post(f"/internal/platform/orgs/{org_id}/approve", headers=admin_headers, json={})

    trail = client.get(f"/internal/platform/orgs/{org_id}/audit", headers=admin_headers)
    assert trail.status_code == 200
    actions = [e["action"] for e in trail.json()]
    assert "create_org" in actions
    assert "approve_org" in actions

    assert (
        client.get(
            f"/internal/platform/orgs/{org_id}/audit", headers=_headers(sales_user)
        ).status_code
        == 403
    )


def test_provision_retry(client, platform_admin, monkeypatch, db):
    from app.services import twilio_provisioning as tp

    headers = _headers(platform_admin)
    created = _create_org(client, headers, slug="retry-org")
    org_id = created["org"]["id"]

    # not approved yet → 409
    assert (
        client.post(
            f"/internal/platform/orgs/{org_id}/provision-retry", headers=headers
        ).status_code
        == 409
    )

    client.post(f"/internal/platform/orgs/{org_id}/approve", headers=headers, json={})

    # twilio unconfigured in tests → 503
    assert (
        client.post(
            f"/internal/platform/orgs/{org_id}/provision-retry", headers=headers
        ).status_code
        == 503
    )

    monkeypatch.setattr(tp, "is_configured", lambda: True)
    monkeypatch.setattr(tp, "run_provisioning", lambda org_id: None)
    r = client.post(f"/internal/platform/orgs/{org_id}/provision-retry", headers=headers)
    assert r.status_code == 200
    assert r.json()["twilio_status"] == "provisioning"


# ── Audit viewer + stats + org search (P1/P2) ─────────────────────────────────


def test_audit_list_filters_and_pagination(client, platform_admin, sales_user):
    headers = _headers(platform_admin)
    for slug in ("a-org", "b-org", "c-org"):
        _create_org(client, headers, slug=slug)

    r = client.get("/internal/platform/audit?page=1&page_size=2", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 3
    assert len(body["items"]) == 2

    r = client.get("/internal/platform/audit?action=create_org", headers=headers)
    assert {e["action"] for e in r.json()["items"]} == {"create_org"}

    assert client.get("/internal/platform/audit", headers=_headers(sales_user)).status_code == 403


def test_platform_stats(client, platform_admin):
    headers = _headers(platform_admin)
    created = _create_org(client, headers, slug="stats-org")
    client.post(f"/internal/platform/orgs/{created['org']['id']}/approve", headers=headers, json={})
    _create_org(client, headers, slug="stats-pending")

    r = client.get("/internal/platform/stats", headers=headers)
    assert r.status_code == 200
    stats = r.json()
    assert stats["total_orgs"] >= 2
    assert stats["pending_approvals"] >= 1
    assert stats["owners_pending_activation"] >= 1
    assert stats["active_staff"] >= 1


def test_org_list_search_filter_pagination(client, platform_admin):
    headers = _headers(platform_admin)
    _create_org(client, headers, slug="alpha-clinic")
    _create_org(client, headers, slug="beta-clinic")
    created = _create_org(client, headers, slug="gamma-clinic")
    client.post(f"/internal/platform/orgs/{created['org']['id']}/approve", headers=headers, json={})

    r = client.get("/internal/platform/orgs?q=alpha", headers=headers).json()
    assert r["total"] == 1
    assert r["items"][0]["slug"] == "alpha-clinic"

    r = client.get("/internal/platform/orgs?approval_status=approved", headers=headers).json()
    assert {o["slug"] for o in r["items"]} == {"gamma-clinic"}

    # 3 created here + the conftest-seeded Test Clinic = 4 total
    r = client.get("/internal/platform/orgs?page=1&page_size=2", headers=headers).json()
    assert r["total"] == 4
    assert len(r["items"]) == 2
    r2 = client.get("/internal/platform/orgs?page=2&page_size=2", headers=headers).json()
    assert len(r2["items"]) == 2
