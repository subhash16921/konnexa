"""Per-org OIDC SSO: config CRUD, domain verification gating, authorize routing,
JIT provisioning, deactivated-member protection, enforced-SSO block, and real
id_token validation (signature/aud/issuer/nonce/email).
"""

from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, decode_access_token, hash_password
from app.models.identity import Membership, OrgSSOConfig, User
from app.models.ops import AuditLog
from app.services import sso

from .conftest import ORG_HEADERS


def _role(db, org, role, name, email=None):
    u = User(
        email=email or f"{name}@{org.slug}.example",
        full_name=name,
        password_hash=hash_password("Password123!"),
    )
    db.add(u)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=u.id, role=role, status="active"))
    db.commit()
    token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
    return u, {"Authorization": f"Bearer {token}"}


def _configure(client, headers=ORG_HEADERS, **over):
    body = {
        "email_domain": "getkonnexa.com",
        "discovery_url": "https://idp.example/.well-known/openid-configuration",
        "client_id": "client-abc",
        "client_secret": "secret-xyz",
        "enabled": True,
        "enforced": False,
    }
    body.update(over)
    return client.put("/v1/auth/sso/config", json=body, headers=headers)


def _mark_verified(db):
    from datetime import UTC, datetime

    cfg = db.scalar(select(OrgSSOConfig))
    cfg.domain_verified_at = datetime.now(UTC)
    db.commit()
    return cfg


# ── Config ───────────────────────────────────────────────────────────────────


def test_config_upsert_read_and_verification_record(client, db, org):
    assert client.get("/v1/auth/sso/config", headers=ORG_HEADERS).json()["configured"] is False
    r = _configure(client)
    assert r.status_code == 200
    body = r.json()
    assert body["email_domain"] == "getkonnexa.com"
    assert "client_secret" not in body  # write-only
    assert body["domain_verified"] is False
    assert body["verification_record"].startswith("konnexa-verification=")
    assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.sso_configured")) is not None


def test_config_is_owner_admin_only(client, db, org):
    _u, agent = _role(db, org, "agent", "agent-sso")
    assert client.get("/v1/auth/sso/config", headers=agent).status_code == 403
    assert _configure(client, headers=agent).status_code == 403


def test_enforced_requires_verified_domain(client, db, org):
    _configure(client)
    # Can't enforce while unverified — would lock everyone out.
    assert _configure(client, enforced=True).status_code == 400
    _mark_verified(db)
    assert _configure(client, enforced=True, client_secret=None).status_code == 200


def test_domain_uniqueness_across_orgs(client, db, org):
    from app.models.identity import Organization

    _configure(client)
    other = Organization(name="Other SSO", slug="other-sso")
    db.add(other)
    db.flush()
    _u, other_h = _role(db, other, "owner", "owner2", email="o2@other-sso.example")
    db.commit()
    assert _configure(client, headers=other_h).status_code == 409


def test_verify_domain_endpoint(client, db, org, monkeypatch):
    _configure(client)
    monkeypatch.setattr(sso, "verify_domain", lambda cfg: False)
    assert client.post("/v1/auth/sso/config/verify", headers=ORG_HEADERS).status_code == 400
    monkeypatch.setattr(sso, "verify_domain", lambda cfg: True)
    r = client.post("/v1/auth/sso/config/verify", headers=ORG_HEADERS)
    assert r.status_code == 200 and r.json()["domain_verified"] is True


# ── Authorize routing (requires active = enabled + verified) ─────────────────


def test_authorize_needs_verified_domain(client, db, org, monkeypatch):
    _configure(client)
    # Unverified → 404 (falls back to password login).
    assert (
        client.post(
            "/v1/auth/sso/authorize",
            json={"email": "a@getkonnexa.com", "redirect_uri": "https://app/cb"},
        ).status_code
        == 404
    )
    _mark_verified(db)
    monkeypatch.setattr(sso, "build_authorize_url", lambda cfg, ru: ("https://idp/authorize", "b"))
    r = client.post(
        "/v1/auth/sso/authorize",
        json={"email": "a@getkonnexa.com", "redirect_uri": "https://app/cb"},
    )
    assert r.status_code == 200 and r.json()["authorize_url"] == "https://idp/authorize"
    assert "sso_bind" in r.headers.get("set-cookie", "")


def test_authorize_404_for_unconfigured_domain(client, org):
    assert (
        client.post(
            "/v1/auth/sso/authorize",
            json={"email": "x@random.com", "redirect_uri": "https://app/cb"},
        ).status_code
        == 404
    )


# ── Exchange + JIT + protections ─────────────────────────────────────────────


def _state_for(cfg_id, bind="b"):
    return jwt.encode(
        {
            "token_type": "sso_state",
            "cfg": str(cfg_id),
            "nonce": "n",
            "bind": bind,
            "redirect_uri": "https://app/cb",
            "exp": int(time.time()) + 300,
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def test_exchange_jit_provisions_new_user(client, db, org, monkeypatch):
    _configure(client)
    cfg = _mark_verified(db)
    monkeypatch.setattr(
        sso, "exchange_code", lambda c, code, s, b: {"email": "newhire@getkonnexa.com", "name": "N"}
    )
    r = client.post(
        "/v1/auth/sso/exchange",
        json={"code": "authcode", "state": _state_for(cfg.id)},
        cookies={"sso_bind": "b"},
    )
    assert r.status_code == 200
    claims = decode_access_token(r.json()["access_token"])
    user = db.scalar(select(User).where(User.email == "newhire@getkonnexa.com"))
    assert user is not None and user.password_hash is None
    assert claims["org_id"] == str(org.id) and claims["role"] == "agent"


def test_exchange_rejects_foreign_domain(client, db, org, monkeypatch):
    _configure(client)
    cfg = _mark_verified(db)
    monkeypatch.setattr(
        sso, "exchange_code", lambda c, code, s, b: {"email": "evil@elsewhere.com", "name": "E"}
    )
    r = client.post(
        "/v1/auth/sso/exchange",
        json={"code": "x", "state": _state_for(cfg.id)},
        cookies={"sso_bind": "b"},
    )
    assert r.status_code == 403


def test_exchange_existing_user_keeps_role(client, db, org, monkeypatch):
    _role(db, org, "supervisor", "sup", email="lead@getkonnexa.com")
    _configure(client)
    cfg = _mark_verified(db)
    monkeypatch.setattr(
        sso, "exchange_code", lambda c, code, s, b: {"email": "lead@getkonnexa.com", "name": "L"}
    )
    r = client.post(
        "/v1/auth/sso/exchange",
        json={"code": "x", "state": _state_for(cfg.id)},
        cookies={"sso_bind": "b"},
    )
    assert decode_access_token(r.json()["access_token"])["role"] == "supervisor"


def test_deactivated_member_is_not_readmitted(client, db, org, monkeypatch):
    user, _h = _role(db, org, "agent", "fired", email="fired@getkonnexa.com")
    m = db.scalar(select(Membership).where(Membership.user_id == user.id))
    m.status = "inactive"
    db.commit()
    _configure(client)
    cfg = _mark_verified(db)
    monkeypatch.setattr(
        sso, "exchange_code", lambda c, code, s, b: {"email": "fired@getkonnexa.com", "name": "F"}
    )
    r = client.post(
        "/v1/auth/sso/exchange",
        json={"code": "x", "state": _state_for(cfg.id)},
        cookies={"sso_bind": "b"},
    )
    assert r.status_code == 403 and "deactivated" in r.json()["detail"].lower()


def test_inactive_user_blocked(client, db, org, monkeypatch):
    user, _h = _role(db, org, "agent", "disabled", email="disabled@getkonnexa.com")
    user.is_active = False
    db.commit()
    _configure(client)
    cfg = _mark_verified(db)
    monkeypatch.setattr(
        sso,
        "exchange_code",
        lambda c, code, s, b: {"email": "disabled@getkonnexa.com", "name": "D"},
    )
    r = client.post(
        "/v1/auth/sso/exchange",
        json={"code": "x", "state": _state_for(cfg.id)},
        cookies={"sso_bind": "b"},
    )
    assert r.status_code == 403


# ── Enforced SSO / password login ────────────────────────────────────────────


def test_enforced_verified_domain_blocks_password_login(client, db, org):
    _role(db, org, "admin", "enf", email="enf@getkonnexa.com")
    _configure(client)
    _mark_verified(db)
    _configure(client, enforced=True, client_secret=None)
    r = client.post(
        "/v1/auth/login", json={"email": "enf@getkonnexa.com", "password": "Password123!"}
    )
    assert r.status_code == 403 and "single sign-on" in r.json()["detail"].lower()


def test_password_login_works_when_not_enforced(client, db, org):
    _role(db, org, "admin", "soft", email="soft@getkonnexa.com")
    _configure(client)
    _mark_verified(db)
    r = client.post(
        "/v1/auth/login", json={"email": "soft@getkonnexa.com", "password": "Password123!"}
    )
    assert r.status_code == 200 and r.json()["access_token"]


# ── Real id_token validation ─────────────────────────────────────────────────


@pytest.fixture()
def rsa_signing():
    """A private key + a monkeypatchable JWKS so validate_id_token runs its real
    RS256 signature/aud/issuer/nonce checks against a token we craft."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class _FakeJWKClient:
        def __init__(self, uri):
            pass

        def get_signing_key_from_jwt(self, token):
            class _K:
                pass

            k = _K()
            k.key = key.public_key()
            return k

    return key, _FakeJWKClient


def _make_config():
    return OrgSSOConfig(
        provider="oidc",
        email_domain="getkonnexa.com",
        discovery_url="https://idp/.well-known",
        client_id="client-abc",
        client_secret="s",
        verification_token="t",
    )


def _doc():
    return {"issuer": "https://issuer.example", "jwks_uri": "https://issuer.example/jwks"}


def _id_token(key, **over):
    payload = {
        "iss": "https://issuer.example",
        "aud": "client-abc",
        "exp": int(time.time()) + 300,
        "nonce": "the-nonce",
        "email": "user@getkonnexa.com",
        "email_verified": True,
        "name": "User",
    }
    payload.update(over)
    return jwt.encode(payload, key, algorithm="RS256")


def test_validate_id_token_happy_path(rsa_signing, monkeypatch):
    key, client_cls = rsa_signing
    monkeypatch.setattr(sso.jwt, "PyJWKClient", client_cls)
    monkeypatch.setattr(sso, "_assert_safe_url", lambda url: None)
    out = sso.validate_id_token(_make_config(), _doc(), _id_token(key), "the-nonce")
    assert out["email"] == "user@getkonnexa.com"


def test_validate_id_token_rejects_bad_aud_iss_nonce_and_unverified(rsa_signing, monkeypatch):
    key, client_cls = rsa_signing
    monkeypatch.setattr(sso.jwt, "PyJWKClient", client_cls)
    monkeypatch.setattr(sso, "_assert_safe_url", lambda url: None)
    cfg, doc = _make_config(), _doc()

    with pytest.raises(sso.SSOError):  # wrong audience
        sso.validate_id_token(cfg, doc, _id_token(key, aud="someone-else"), "the-nonce")
    with pytest.raises(sso.SSOError):  # wrong issuer
        sso.validate_id_token(cfg, doc, _id_token(key, iss="https://evil"), "the-nonce")
    with pytest.raises(sso.SSOError):  # nonce mismatch (replay)
        sso.validate_id_token(cfg, doc, _id_token(key), "different-nonce")
    with pytest.raises(sso.SSOError):  # explicitly unverified email
        sso.validate_id_token(cfg, doc, _id_token(key, email_verified=False), "the-nonce")


def test_validate_id_token_rejects_forged_signature(rsa_signing, monkeypatch):
    key, client_cls = rsa_signing
    monkeypatch.setattr(sso.jwt, "PyJWKClient", client_cls)
    monkeypatch.setattr(sso, "_assert_safe_url", lambda url: None)
    # Token signed by a DIFFERENT key must fail the JWKS signature check.
    attacker = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(sso.SSOError):
        sso.validate_id_token(_make_config(), _doc(), _id_token(attacker), "the-nonce")


def test_ssrf_guard_blocks_private_hosts():
    with pytest.raises(sso.SSOError):
        sso._assert_safe_url("http://internal/x")  # not https
    with pytest.raises(sso.SSOError):
        sso._assert_safe_url("https://127.0.0.1/x")  # loopback


# ── Pure helpers ─────────────────────────────────────────────────────────────


def test_domain_of():
    assert sso.domain_of("A@Getkonnexa.com") == "getkonnexa.com"
    assert sso.domain_of("noatsign") == ""


def test_owner_keeps_password_login_under_enforced_sso(client, db, org):
    # Break-glass: an owner can always password-login even when SSO is enforced.
    _role(db, org, "owner", "boss", email="boss@getkonnexa.com")
    _configure(client)
    _mark_verified(db)
    _configure(client, enforced=True, client_secret=None)
    r = client.post(
        "/v1/auth/login", json={"email": "boss@getkonnexa.com", "password": "Password123!"}
    )
    assert r.status_code == 200 and r.json()["access_token"]
