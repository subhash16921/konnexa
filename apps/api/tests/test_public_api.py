"""Public API: key management (owner/admin), key auth + scopes, and the
public contacts/calls/messages surface."""

from __future__ import annotations

from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.crm import Contact
from app.models.identity import Membership, User
from app.models.messaging import Conversation
from app.models.ops import ApiKey, AuditLog

from .conftest import ORG_HEADERS


def _role(db, org, role, name):
    u = User(
        email=f"{name}@{org.slug}.example", full_name=name, password_hash=hash_password("x" * 10)
    )
    db.add(u)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=u.id, role=role, status="active"))
    db.commit()
    token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
    return u, {"Authorization": f"Bearer {token}"}


def _make_key(client, scopes, headers=ORG_HEADERS, name="Integration"):
    r = client.post("/v1/api-keys", json={"name": name, "scopes": scopes}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["secret"]


# ── Key management ───────────────────────────────────────────────────────────


def test_key_lifecycle_and_secret_shown_once(client, db, org):
    created = client.post(
        "/v1/api-keys",
        json={"name": "Zapier", "scopes": ["contacts:read", "contacts:write"]},
        headers=ORG_HEADERS,
    )
    assert created.status_code == 201
    body = created.json()
    assert body["secret"].startswith("kxk_")
    assert sorted(body["scopes"]) == ["contacts:read", "contacts:write"]

    # List never returns the secret.
    listed = client.get("/v1/api-keys", headers=ORG_HEADERS).json()
    assert len(listed) == 1 and listed[0]["secret"] is None

    # Audited.
    assert db.scalar(select(AuditLog).where(AuditLog.action == "api_key.created")) is not None

    # Revoke → gone from the list, and audited.
    key_id = body["id"]
    assert client.delete(f"/v1/api-keys/{key_id}", headers=ORG_HEADERS).status_code == 204
    assert client.get("/v1/api-keys", headers=ORG_HEADERS).json() == []
    assert db.scalar(select(AuditLog).where(AuditLog.action == "api_key.revoked")) is not None


def test_key_management_is_owner_admin_only(client, db, org):
    _u, agent = _role(db, org, "agent", "agent-key")
    assert client.get("/v1/api-keys", headers=agent).status_code == 403
    assert (
        client.post(
            "/v1/api-keys", json={"name": "x", "scopes": ["contacts:read"]}, headers=agent
        ).status_code
        == 403
    )


def test_create_requires_a_valid_scope(client, org):
    r = client.post(
        "/v1/api-keys", json={"name": "x", "scopes": ["bogus:scope"]}, headers=ORG_HEADERS
    )
    assert r.status_code == 422


# ── Public API auth + scopes ─────────────────────────────────────────────────


def test_public_api_requires_key(client, org):
    assert client.get("/v1/public/contacts").status_code == 401
    assert client.get("/v1/public/contacts", headers={"X-API-Key": "kxk_bad"}).status_code == 401


def test_scope_enforced(client, org):
    read_only = _make_key(client, ["contacts:read"])
    # Has read...
    assert client.get("/v1/public/contacts", headers={"X-API-Key": read_only}).status_code == 200
    # ...but not write.
    r = client.post(
        "/v1/public/contacts", json={"display_name": "X"}, headers={"X-API-Key": read_only}
    )
    assert r.status_code == 403
    assert "contacts:write" in r.json()["detail"]


def test_revoked_key_is_rejected(client, db, org):
    secret = _make_key(client, ["contacts:read"])
    assert client.get("/v1/public/contacts", headers={"X-API-Key": secret}).status_code == 200
    # Revoke it.
    key = db.scalar(select(ApiKey).where(ApiKey.revoked_at.is_(None)))
    client.delete(f"/v1/api-keys/{key.id}", headers=ORG_HEADERS)
    assert client.get("/v1/public/contacts", headers={"X-API-Key": secret}).status_code == 401


# ── Public API behaviour ─────────────────────────────────────────────────────


def test_public_contacts_read_write_roundtrip(client, db, org):
    key = _make_key(client, ["contacts:read", "contacts:write"])
    h = {"X-API-Key": key}

    created = client.post(
        "/v1/public/contacts",
        json={"display_name": "Api Contact", "phone_number": "+919812345678"},
        headers=h,
    )
    assert created.status_code == 201
    cid = created.json()["id"]
    assert created.json()["channels"][0]["value"] == "+919812345678"

    got = client.get(f"/v1/public/contacts/{cid}", headers=h)
    assert got.status_code == 200 and got.json()["display_name"] == "Api Contact"

    listed = client.get("/v1/public/contacts?q=Api", headers=h).json()
    assert any(c["id"] == cid for c in listed)


def test_public_key_is_tenant_scoped(client, db, org):
    """A key only sees its own org's data."""
    from app.models.identity import Organization

    other = Organization(name="Other API Org", slug="other-api")
    db.add(other)
    db.flush()
    db.add(Contact(organization_id=other.id, display_name="Foreign Contact"))
    db.commit()

    key = _make_key(client, ["contacts:read"])
    names = {
        c["display_name"]
        for c in client.get("/v1/public/contacts", headers={"X-API-Key": key}).json()
    }
    assert "Foreign Contact" not in names


def test_public_send_message(client, db, org):
    contact = Contact(organization_id=org.id, display_name="Msg Target")
    db.add(contact)
    db.flush()
    conv = Conversation(
        organization_id=org.id, contact_id=contact.id, channel_type="whatsapp", status="open"
    )
    db.add(conv)
    db.commit()

    key = _make_key(client, ["messages:write"])
    r = client.post(
        "/v1/public/messages",
        json={"conversation_id": str(conv.id), "body": "hello via API"},
        headers={"X-API-Key": key},
    )
    assert r.status_code == 201 and r.json()["status"] == "queued"
