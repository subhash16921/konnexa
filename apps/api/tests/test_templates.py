from __future__ import annotations

from .conftest import ORG_HEADERS, TEST_ORG_ID

TEMPLATE_PAYLOAD = {
    "name": "Follow-up reminder",
    "kind": "follow_up_reminder",
    "body": "Hi {{contact_name}}, following up — are you free on {{date}}?",
    "language": "en",
    "variables": {"contact_name": "string", "date": "string"},
}


def test_list_templates_empty(client):
    r = client.get("/v1/templates", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_template(client):
    r = client.post("/v1/templates", json=TEMPLATE_PAYLOAD, headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["name"] == "Follow-up reminder"
    assert data["kind"] == "follow_up_reminder"
    assert data["organization_id"] == str(TEST_ORG_ID)
    assert data["status"] == "draft"
    assert data["variables"] == {"contact_name": "string", "date": "string"}


def test_list_templates_returns_created(client):
    client.post("/v1/templates", json=TEMPLATE_PAYLOAD, headers=ORG_HEADERS)
    client.post(
        "/v1/templates",
        json={**TEMPLATE_PAYLOAD, "name": "No-show recovery", "kind": "no_show_follow_up"},
        headers=ORG_HEADERS,
    )
    r = client.get("/v1/templates", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert len(r.json()) == 2


def test_template_isolation_across_orgs(client):
    import uuid

    client.post("/v1/templates", json=TEMPLATE_PAYLOAD, headers=ORG_HEADERS)
    other = {"X-Organization-Id": str(uuid.uuid4())}
    r = client.get("/v1/templates", headers=other)
    assert r.json() == []
