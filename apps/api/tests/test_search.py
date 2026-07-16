from __future__ import annotations

from datetime import UTC, datetime

from app.models.calls import Call

from .conftest import ORG_HEADERS


def _mk(client, name, phone):
    return client.post(
        "/v1/contacts",
        json={"display_name": name, "phone_number": phone},
        headers=ORG_HEADERS,
    ).json()


def test_search_finds_contacts_conversations_calls(client, db, org):
    raj = _mk(client, "Raj Search", "+919444433333")
    _mk(client, "Someone Else", "+919111100000")
    conv = client.post(
        "/v1/conversations",
        json={"contact_id": raj["id"], "channel_type": "whatsapp"},
        headers=ORG_HEADERS,
    )
    assert conv.status_code == 201
    db.add(
        Call(
            organization_id=org.id,
            direction="outbound",
            call_type="webrtc",
            status="completed",
            to_number="+919444433333",
            started_at=datetime.now(UTC),
        )
    )
    db.commit()

    # By name fragment.
    r = client.get("/v1/search?q=raj sea", headers=ORG_HEADERS).json()
    assert [c["display_name"] for c in r["contacts"]] == ["Raj Search"]
    assert r["conversations"][0]["contact_display_name"] == "Raj Search"
    assert r["calls"][0]["contact_name"] == "Raj Search"

    # By number fragment.
    r = client.get("/v1/search?q=94444", headers=ORG_HEADERS).json()
    assert [c["display_name"] for c in r["contacts"]] == ["Raj Search"]
    assert len(r["calls"]) == 1

    # No match → empty sections, not errors.
    r = client.get("/v1/search?q=zzzzz", headers=ORG_HEADERS).json()
    assert r == {"contacts": [], "conversations": [], "calls": []}


def test_search_requires_min_length(client, org):
    assert client.get("/v1/search?q=x", headers=ORG_HEADERS).status_code == 422
