from __future__ import annotations

from .conftest import ORG_HEADERS, TEST_ORG_ID

CAMPAIGN_PAYLOAD = {
    "name": "May outreach blast",
    "audience_filter": {"tag": "warm-lead", "last_contact_before": "2026-07-01"},
}


def test_list_campaigns_empty(client):
    r = client.get("/v1/campaigns", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_campaign(client):
    r = client.post("/v1/campaigns", json=CAMPAIGN_PAYLOAD, headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["name"] == "May outreach blast"
    assert data["organization_id"] == str(TEST_ORG_ID)
    assert data["status"] == "draft"
    assert data["audience_filter"]["tag"] == "warm-lead"


def test_create_campaign_with_template(client):
    template = client.post(
        "/v1/templates",
        json={"name": "Re-engage", "kind": "re_engage", "body": "Hi {{name}}"},
        headers=ORG_HEADERS,
    ).json()
    payload = {**CAMPAIGN_PAYLOAD, "template_id": template["id"]}
    r = client.post("/v1/campaigns", json=payload, headers=ORG_HEADERS)
    assert r.status_code == 201
    assert r.json()["template_id"] == template["id"]


def test_list_campaigns_returns_all(client):
    client.post("/v1/campaigns", json=CAMPAIGN_PAYLOAD, headers=ORG_HEADERS)
    client.post(
        "/v1/campaigns", json={**CAMPAIGN_PAYLOAD, "name": "Summer campaign"}, headers=ORG_HEADERS
    )
    r = client.get("/v1/campaigns", headers=ORG_HEADERS)
    assert len(r.json()) == 2
