"""Owner invitation flow — org created password-less, owner activates via
single-use set-password link issued on approval."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from app.core.security import create_platform_token, hash_platform_password
from app.models.identity import PasswordToken, PlatformUser, User


@pytest.fixture
def platform_admin(db):
    admin = PlatformUser(
        email="admin@example.com",
        full_name="Platform Admin",
        password_hash=hash_platform_password("admin-password-123"),
        platform_role="platform_admin",
    )
    db.add(admin)
    db.commit()
    return admin


@pytest.fixture
def admin_headers(platform_admin):
    token = create_platform_token(
        user_id=str(platform_admin.id),
        role=platform_admin.platform_role,
        email=platform_admin.email,
    )
    return {"Authorization": f"Bearer {token}"}


def _create_org(client, admin_headers, slug="acme-dental"):
    res = client.post(
        "/internal/platform/orgs",
        headers=admin_headers,
        json={
            "org_name": "Acme Dental",
            "org_slug": slug,
            "owner_full_name": "Dr. Jane Smith",
            "owner_email": f"owner-{slug}@example.com",
            "seat_limit": 5,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _approve(client, admin_headers, org_id, send_email=True):
    res = client.post(
        f"/internal/platform/orgs/{org_id}/approve",
        headers=admin_headers,
        json={"send_email": send_email},
    )
    assert res.status_code == 200, res.text
    return res.json()


def _token_from_url(invite_url: str) -> str:
    return parse_qs(urlparse(invite_url).query)["token"][0]


def test_create_org_owner_cannot_login_before_invite(client, admin_headers):
    created = _create_org(client, admin_headers)
    res = client.post(
        "/v1/auth/login",
        json={"email": created["owner_email"], "password": "whatever123"},
    )
    assert res.status_code == 401


def test_approve_returns_hashed_single_use_invite(client, admin_headers, db):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"])

    assert approved["invite_url"] is not None
    assert approved["email_sent"] is True
    assert approved["owner_email"] == created["owner_email"]
    raw = _token_from_url(approved["invite_url"])

    pt = db.scalar(select(PasswordToken))
    assert pt is not None
    assert pt.purpose == "owner_invite"
    assert pt.used_at is None
    # Raw token never stored — only its sha256 hash
    assert raw not in (pt.token_hash,)
    assert len(pt.token_hash) == 64
    expires = pt.expires_at if pt.expires_at.tzinfo else pt.expires_at.replace(tzinfo=UTC)
    assert expires > datetime.now(UTC) + timedelta(hours=71)


def test_approve_without_email_still_returns_link(client, admin_headers):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"], send_email=False)
    assert approved["invite_url"] is not None
    assert approved["email_sent"] is False


def test_set_password_happy_path(client, admin_headers):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"])
    raw = _token_from_url(approved["invite_url"])

    # Details endpoint shows who/which org
    details = client.get(f"/v1/auth/set-password?token={raw}")
    assert details.status_code == 200
    assert details.json()["email"] == created["owner_email"]
    assert details.json()["org_name"] == "Acme Dental"

    # Set the password — returns a logged-in customer token
    res = client.post("/v1/auth/set-password", json={"token": raw, "password": "new-secret-123"})
    assert res.status_code == 200
    assert res.json()["access_token"]

    # Login now works with the chosen password
    login = client.post(
        "/v1/auth/login",
        json={"email": created["owner_email"], "password": "new-secret-123"},
    )
    assert login.status_code == 200


def test_set_password_token_is_single_use(client, admin_headers):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"])
    raw = _token_from_url(approved["invite_url"])

    first = client.post("/v1/auth/set-password", json={"token": raw, "password": "secret-123"})
    assert first.status_code == 200

    second = client.post("/v1/auth/set-password", json={"token": raw, "password": "other-456"})
    assert second.status_code == 410
    assert client.get(f"/v1/auth/set-password?token={raw}").status_code == 410


def test_expired_token_is_rejected(client, admin_headers, db):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"])
    raw = _token_from_url(approved["invite_url"])

    pt = db.scalar(select(PasswordToken))
    pt.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()

    assert client.get(f"/v1/auth/set-password?token={raw}").status_code == 410
    res = client.post("/v1/auth/set-password", json={"token": raw, "password": "secret-123"})
    assert res.status_code == 410


def test_unknown_token_404(client, org):
    assert client.get("/v1/auth/set-password?token=not-a-real-token-value").status_code == 404


def test_resend_rotates_token(client, admin_headers, db):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"])
    old_raw = _token_from_url(approved["invite_url"])

    res = client.post(
        f"/internal/platform/orgs/{created['org']['id']}/resend-invite",
        headers=admin_headers,
        json={"send_email": False},
    )
    assert res.status_code == 200, res.text
    assert res.json()["owner_email"] == created["owner_email"]
    new_raw = _token_from_url(res.json()["invite_url"])
    assert new_raw != old_raw

    # Old link is dead, new one works
    assert client.get(f"/v1/auth/set-password?token={old_raw}").status_code == 404
    assert client.get(f"/v1/auth/set-password?token={new_raw}").status_code == 200
    # Exactly one live token
    assert len(db.scalars(select(PasswordToken)).all()) == 1


def test_resend_409_after_owner_activated(client, admin_headers):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"])
    raw = _token_from_url(approved["invite_url"])
    client.post("/v1/auth/set-password", json={"token": raw, "password": "secret-123"})

    res = client.post(
        f"/internal/platform/orgs/{created['org']['id']}/resend-invite",
        headers=admin_headers,
        json={},
    )
    assert res.status_code == 409


def test_resend_409_before_approval(client, admin_headers):
    created = _create_org(client, admin_headers)
    res = client.post(
        f"/internal/platform/orgs/{created['org']['id']}/resend-invite",
        headers=admin_headers,
        json={},
    )
    assert res.status_code == 409


def test_org_list_reports_owner_activation(client, admin_headers):
    created = _create_org(client, admin_headers)
    approved = _approve(client, admin_headers, created["org"]["id"])
    raw = _token_from_url(approved["invite_url"])

    listing = client.get("/internal/platform/orgs", headers=admin_headers).json()["items"]
    orgs = {o["slug"]: o for o in listing}
    assert orgs["acme-dental"]["owner_activated"] is False
    assert orgs["acme-dental"]["owner_email"] == created["owner_email"]

    client.post("/v1/auth/set-password", json={"token": raw, "password": "secret-123"})

    listing = client.get("/internal/platform/orgs", headers=admin_headers).json()["items"]
    orgs = {o["slug"]: o for o in listing}
    assert orgs["acme-dental"]["owner_activated"] is True


def test_owner_created_without_password(client, admin_headers, db):
    created = _create_org(client, admin_headers)
    owner = db.scalar(select(User).where(User.email == created["owner_email"]))
    assert owner is not None
    assert owner.password_hash is None
