from __future__ import annotations

import uuid

from .conftest import ORG_HEADERS, TEST_ORG_ID

CONTACT_PAYLOAD = {
    "display_name": "Asha Menon",
    "given_name": "Asha",
    "family_name": "Menon",
    "whatsapp_number": "+919876543210",
    "lifecycle_stage": "lead",
    "consent_status": "opted_in",
}


def test_list_contacts_empty(client):
    r = client.get("/v1/contacts", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_contact(client):
    r = client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["display_name"] == "Asha Menon"
    assert data["organization_id"] == str(TEST_ORG_ID)
    assert data["lifecycle_stage"] == "lead"
    assert len(data["channels"]) == 1
    assert data["channels"][0]["channel_value"] == "+919876543210"


def test_create_contact_minimal(client):
    r = client.post("/v1/contacts", json={"display_name": "New Lead"}, headers=ORG_HEADERS)
    assert r.status_code == 201
    assert r.json()["channels"] == []


def test_get_contact_by_id(client):
    created = client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS).json()
    r = client.get(f"/v1/contacts/{created['id']}", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json()["id"] == created["id"]


def test_get_contact_not_found(client):
    r = client.get(f"/v1/contacts/{uuid.uuid4()}", headers=ORG_HEADERS)
    assert r.status_code == 404


def test_list_contacts_returns_created(client):
    client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS)
    client.post("/v1/contacts", json={"display_name": "Ravi Kumar"}, headers=ORG_HEADERS)
    r = client.get("/v1/contacts", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert len(r.json()) == 2


def test_list_contacts_search(client):
    client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS)
    client.post("/v1/contacts", json={"display_name": "Ravi Kumar"}, headers=ORG_HEADERS)
    r = client.get("/v1/contacts?q=asha", headers=ORG_HEADERS)
    assert r.status_code == 200
    names = [c["display_name"] for c in r.json()]
    assert "Asha Menon" in names
    assert "Ravi Kumar" not in names


def test_missing_org_header(client):
    r = client.get("/v1/contacts")
    assert r.status_code in (400, 401)


def test_wrong_org_does_not_see_contact(client):
    client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS)
    other_org = str(uuid.uuid4())
    r = client.get("/v1/contacts", headers={"X-Organization-Id": other_org})
    assert r.status_code == 200
    assert r.json() == []
