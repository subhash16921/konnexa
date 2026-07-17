"""Admin-defined contact custom fields: schema CRUD + typed validation on
contact create/update."""

from __future__ import annotations

from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.crm import Contact
from app.models.identity import Membership, User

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


def _field(client, **over):
    body = {
        "label": "Account Tier",
        "field_type": "select",
        "options": ["gold", "silver"],
        "required": False,
    }
    body.update(over)
    return client.post("/v1/custom-fields", json=body, headers=ORG_HEADERS)


# ── Schema management ────────────────────────────────────────────────────────


def test_field_crud_and_key_derivation(client, db, org):
    r = _field(client)
    assert r.status_code == 201
    f = r.json()
    assert f["key"] == "account_tier" and f["field_type"] == "select"

    # Any member can read the schema (to render fields).
    _u, agent = _role(db, org, "agent", "agent-cf")
    assert len(client.get("/v1/custom-fields", headers=agent).json()) == 1
    # ...but not manage it.
    assert _field(client, label="X").status_code == 201  # owner ok
    assert client.post("/v1/custom-fields", json={"label": "Y"}, headers=agent).status_code == 403

    # Duplicate key rejected.
    assert _field(client).status_code == 409

    fid = f["id"]
    assert client.delete(f"/v1/custom-fields/{fid}", headers=ORG_HEADERS).status_code == 204


def test_invalid_field_type(client, org):
    assert _field(client, field_type="bogus").status_code == 422


# ── Value validation on contacts ─────────────────────────────────────────────


def test_contact_create_validates_custom_fields(client, db, org):
    _field(client, label="Priority", field_type="number", required=True)
    _field(client, label="Region", field_type="select", options=["north", "south"])

    # Missing required field → 422.
    assert (
        client.post(
            "/v1/contacts", json={"display_name": "A", "custom_fields": {}}, headers=ORG_HEADERS
        ).status_code
        == 422
    )
    # Bad number + bad select → 422.
    assert (
        client.post(
            "/v1/contacts",
            json={"display_name": "A", "custom_fields": {"priority": "high"}},
            headers=ORG_HEADERS,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/contacts",
            json={"display_name": "A", "custom_fields": {"priority": 5, "region": "east"}},
            headers=ORG_HEADERS,
        ).status_code
        == 422
    )
    # Valid → stored coerced (number → int, select ok).
    r = client.post(
        "/v1/contacts",
        json={"display_name": "A", "custom_fields": {"priority": "5", "region": "north"}},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 201
    c = db.scalar(select(Contact).where(Contact.display_name == "A"))
    assert c.metadata_["priority"] == 5 and c.metadata_["region"] == "north"


def test_contact_update_merges_custom_fields(client, db, org):
    _field(client, label="Region", field_type="select", options=["north", "south"])
    contact = Contact(organization_id=org.id, display_name="C", metadata_={"existing": "keep"})
    db.add(contact)
    db.commit()

    r = client.patch(
        f"/v1/contacts/{contact.id}",
        json={"custom_fields": {"region": "south"}},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    db.expire_all()
    c = db.get(Contact, contact.id)
    assert c.metadata_["region"] == "south" and c.metadata_["existing"] == "keep"

    # Invalid option on update → 422.
    assert (
        client.patch(
            f"/v1/contacts/{contact.id}",
            json={"custom_fields": {"region": "east"}},
            headers=ORG_HEADERS,
        ).status_code
        == 422
    )
