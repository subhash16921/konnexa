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


def test_admin_creates_platform_user_duplicate_409(client, platform_admin):
    headers = _headers(platform_admin)
    payload = {
        "email": "rep@example.com",
        "full_name": "Rep",
        "password": "long-enough-pw",
        "platform_role": "sales",
    }
    r = client.post("/internal/platform/users", headers=headers, json=payload)
    assert r.status_code == 201
    assert r.json()["platform_role"] == "sales"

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

    orgs = {o["slug"]: o for o in client.get("/internal/platform/orgs", headers=headers).json()}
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
