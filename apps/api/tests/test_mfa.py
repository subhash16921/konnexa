"""Enterprise security: TOTP MFA enrolment, login challenge, backup codes,
org enforcement; audit-log export/search/coverage."""

from __future__ import annotations

import pyotp
import pytest
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.identity import Membership, Organization, User
from app.models.ops import AuditLog

from .conftest import ORG_HEADERS


def _user(db, org, role="admin", pw="OldPass123!", name="mfa"):
    u = User(email=f"{name}@{org.slug}.example", full_name=name, password_hash=hash_password(pw))
    db.add(u)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=u.id, role=role, status="active"))
    db.commit()
    token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
    return u, {"Authorization": f"Bearer {token}"}


def _enrol(client, db, user, headers):
    setup = client.post("/v1/auth/mfa/setup", headers=headers).json()
    secret = setup["secret"]
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    code = pyotp.TOTP(secret).now()
    enabled = client.post("/v1/auth/mfa/enable", json={"code": code}, headers=headers)
    assert enabled.status_code == 200, enabled.text
    return secret, enabled.json()["backup_codes"]


# ── Enrolment ────────────────────────────────────────────────────────────────


def test_mfa_enrolment_and_status(client, db, org):
    user, h = _user(db, org)
    assert client.get("/v1/auth/mfa/status", headers=h).json() == {
        "enabled": False,
        "org_required": False,
    }
    secret, backup = _enrol(client, db, user, h)
    assert len(backup) == 10 and all(len(c) == 8 for c in backup)
    assert client.get("/v1/auth/mfa/status", headers=h).json()["enabled"] is True
    # /auth/me reflects it.
    assert client.get("/v1/auth/me", headers=h).json()["mfa_enabled"] is True
    # Audit row written.
    assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.mfa_enabled")) is not None


def test_mfa_enable_rejects_wrong_code(client, db, org):
    _user_obj, h = _user(db, org)
    client.post("/v1/auth/mfa/setup", headers=h)
    r = client.post("/v1/auth/mfa/enable", json={"code": "000000"}, headers=h)
    assert r.status_code == 400


# ── Login challenge → verify ─────────────────────────────────────────────────


def test_login_requires_second_factor_when_enabled(client, db, org):
    user, h = _user(db, org, pw="LoginPass123!")
    secret, backup = _enrol(client, db, user, h)

    # Password alone returns a challenge, NOT an access token.
    login = client.post(
        "/v1/auth/login", json={"email": user.email, "password": "LoginPass123!"}
    ).json()
    assert login["mfa_required"] is True
    assert login["access_token"] is None
    assert login["mfa_token"]

    # Wrong TOTP → 400.
    assert (
        client.post(
            "/v1/auth/mfa/verify",
            json={"mfa_token": login["mfa_token"], "code": "000000"},
        ).status_code
        == 400
    )
    # Correct TOTP → access token.
    verify = client.post(
        "/v1/auth/mfa/verify",
        json={"mfa_token": login["mfa_token"], "code": pyotp.TOTP(secret).now()},
    )
    assert verify.status_code == 200 and verify.json()["access_token"]


def test_backup_code_is_single_use(client, db, org):
    user, h = _user(db, org, pw="LoginPass123!")
    _secret, backup = _enrol(client, db, user, h)
    code = backup[0]

    def challenge():
        return client.post(
            "/v1/auth/login", json={"email": user.email, "password": "LoginPass123!"}
        ).json()["mfa_token"]

    # First use works...
    assert (
        client.post(
            "/v1/auth/mfa/verify", json={"mfa_token": challenge(), "code": code}
        ).status_code
        == 200
    )
    # ...second use of the SAME code is rejected (burned).
    assert (
        client.post(
            "/v1/auth/mfa/verify", json={"mfa_token": challenge(), "code": code}
        ).status_code
        == 400
    )


# ── Disable + org enforcement ────────────────────────────────────────────────


def test_disable_requires_a_code(client, db, org):
    user, h = _user(db, org)
    secret, _backup = _enrol(client, db, user, h)
    assert (
        client.post("/v1/auth/mfa/disable", json={"code": "000000"}, headers=h).status_code == 400
    )
    r = client.post("/v1/auth/mfa/disable", json={"code": pyotp.TOTP(secret).now()}, headers=h)
    assert r.status_code == 204
    assert client.get("/v1/auth/mfa/status", headers=h).json()["enabled"] is False
    assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.mfa_disabled")) is not None


def test_org_required_blocks_disable_and_flags_enrollment(client, db, org):
    user, h = _user(db, org, pw="LoginPass123!")
    secret, _backup = _enrol(client, db, user, h)
    # Owner turns on org-wide MFA requirement.
    assert (
        client.patch(
            "/v1/organizations/me", json={"require_mfa": True}, headers=ORG_HEADERS
        ).status_code
        == 200
    )
    # An enrolled user can't disable it while the org requires it.
    assert (
        client.post(
            "/v1/auth/mfa/disable", json={"code": pyotp.TOTP(secret).now()}, headers=h
        ).status_code
        == 403
    )
    # A DIFFERENT user without MFA is let in but flagged to enrol.
    _u2, h2 = _user(db, org, pw="Other123!!", name="noenrol")
    # (they log in by password; org requires MFA but they haven't set it up)
    login = client.post(
        "/v1/auth/login",
        json={"email": "noenrol@" + org.slug + ".example", "password": "Other123!!"},
    ).json()
    assert login["access_token"] and login["enrollment_required"] is True


# ── Audit export + search ────────────────────────────────────────────────────


def test_audit_export_csv_and_search(client, db, org):
    _user_obj, h = _user(db, org, role="owner", name="owner-aud")
    # Generate a couple of auditable events (org settings + a number-less action).
    client.patch("/v1/organizations/me", json={"name": "Renamed Inc"}, headers=h)

    # Export is CSV, owner/admin only.
    exp = client.get("/v1/audit-logs/export", headers=h)
    assert exp.status_code == 200
    assert exp.headers["content-type"].startswith("text/csv")
    assert "org.settings_updated" in exp.text

    # Search by action filters the list.
    rows = client.get("/v1/audit-logs?action=org.settings_updated", headers=h).json()
    assert rows and all(r["action"] == "org.settings_updated" for r in rows)

    # Agent can't read or export the trail.
    _a, agent_h = _user(db, org, role="agent", name="agent-aud")
    assert client.get("/v1/audit-logs", headers=agent_h).status_code == 403
    assert client.get("/v1/audit-logs/export", headers=agent_h).status_code == 403


@pytest.fixture()
def _second_org(db):
    o = Organization(name="Other MFA Org", slug="other-mfa")
    db.add(o)
    db.commit()
    return o
