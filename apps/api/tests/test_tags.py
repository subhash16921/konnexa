from __future__ import annotations

import uuid

from .conftest import ORG_HEADERS


def _make_contact(client):
    return client.post(
        "/v1/contacts", json={"display_name": "Tag Test Contact"}, headers=ORG_HEADERS
    ).json()


def _make_tag(client, name="urgent", color="rose"):
    return client.post("/v1/tags", json={"name": name, "color": color}, headers=ORG_HEADERS).json()


# ── Tag CRUD ───────────────────────────────────────────────────────────────


def test_list_tags_empty(client):
    r = client.get("/v1/tags", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_tag(client):
    r = client.post("/v1/tags", json={"name": "VIP", "color": "cyan"}, headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["name"] == "VIP"
    assert data["color"] == "cyan"


def test_create_tag_duplicate_returns_409(client):
    client.post("/v1/tags", json={"name": "VIP"}, headers=ORG_HEADERS)
    r = client.post("/v1/tags", json={"name": "VIP"}, headers=ORG_HEADERS)
    assert r.status_code == 409


def test_delete_tag(client):
    tag = _make_tag(client, "to-delete")
    r = client.delete(f"/v1/tags/{tag['id']}", headers=ORG_HEADERS)
    assert r.status_code == 204
    tags = client.get("/v1/tags", headers=ORG_HEADERS).json()
    assert not any(t["id"] == tag["id"] for t in tags)


def test_delete_tag_not_found(client):
    r = client.delete(f"/v1/tags/{uuid.uuid4()}", headers=ORG_HEADERS)
    assert r.status_code == 404


def test_other_org_cannot_see_tags(client):
    _make_tag(client, "mine")
    other = {"X-Organization-Id": str(uuid.uuid4())}
    r = client.get("/v1/tags", headers=other)
    assert r.status_code == 200
    assert r.json() == []


# ── Contact-tag association ────────────────────────────────────────────────


def test_add_tag_to_contact(client):
    contact = _make_contact(client)
    tag = _make_tag(client, "follow-up")
    r = client.post(
        f"/v1/contacts/{contact['id']}/tags",
        json={"tag_id": tag["id"]},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 201
    tags = r.json()
    assert len(tags) == 1
    assert tags[0]["name"] == "follow-up"


def test_contact_tags_appear_in_contact_read(client):
    contact = _make_contact(client)
    tag = _make_tag(client, "vip")
    client.post(
        f"/v1/contacts/{contact['id']}/tags",
        json={"tag_id": tag["id"]},
        headers=ORG_HEADERS,
    )
    r = client.get(f"/v1/contacts/{contact['id']}", headers=ORG_HEADERS)
    assert r.status_code == 200
    tag_names = [t["name"] for t in r.json()["tags"]]
    assert "vip" in tag_names


def test_remove_tag_from_contact(client):
    contact = _make_contact(client)
    tag = _make_tag(client, "temp")
    client.post(
        f"/v1/contacts/{contact['id']}/tags",
        json={"tag_id": tag["id"]},
        headers=ORG_HEADERS,
    )
    r = client.delete(f"/v1/contacts/{contact['id']}/tags/{tag['id']}", headers=ORG_HEADERS)
    assert r.status_code == 204
    data = client.get(f"/v1/contacts/{contact['id']}", headers=ORG_HEADERS).json()
    assert data["tags"] == []


def test_filter_contacts_by_tag(client):
    c1 = _make_contact(client)
    c2 = client.post("/v1/contacts", json={"display_name": "Untagged"}, headers=ORG_HEADERS).json()
    tag = _make_tag(client, "premium")
    client.post(
        f"/v1/contacts/{c1['id']}/tags",
        json={"tag_id": tag["id"]},
        headers=ORG_HEADERS,
    )
    r = client.get(f"/v1/contacts?tag_id={tag['id']}", headers=ORG_HEADERS)
    assert r.status_code == 200
    ids = [c["id"] for c in r.json()]
    assert c1["id"] in ids
    assert c2["id"] not in ids
