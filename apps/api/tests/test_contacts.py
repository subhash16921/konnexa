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


def test_list_contacts_search_by_phone(client):
    """?q= should match on ContactChannel.channel_value (phone/WhatsApp number)."""
    client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS)
    client.post("/v1/contacts", json={"display_name": "Ravi Kumar"}, headers=ORG_HEADERS)
    r = client.get("/v1/contacts?q=%2B9198", headers=ORG_HEADERS)
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["display_name"] == "Asha Menon"


def test_list_contacts_search_no_match(client):
    client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS)
    r = client.get("/v1/contacts?q=XXXXNOTFOUND", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_patch_contact(client):
    created = client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS).json()
    r = client.patch(
        f"/v1/contacts/{created['id']}",
        json={"display_name": "Asha Pillai", "lifecycle_stage": "active"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["display_name"] == "Asha Pillai"
    assert data["lifecycle_stage"] == "active"


def test_delete_contact(client):
    created = client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS).json()
    r = client.delete(f"/v1/contacts/{created['id']}", headers=ORG_HEADERS)
    assert r.status_code == 204
    get_r = client.get(f"/v1/contacts/{created['id']}", headers=ORG_HEADERS)
    assert get_r.status_code == 404


# ── Channel management ──────────────────────────────────────────────────────


def _make_contact(client):
    r = client.post("/v1/contacts", json={"display_name": "Channel Test"}, headers=ORG_HEADERS)
    return r.json()


def test_add_channel(client):
    contact = _make_contact(client)
    r = client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "voice", "channel_value": "+911234567890"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 201
    channels = r.json()
    assert len(channels) == 1
    assert channels[0]["channel_value"] == "+911234567890"
    assert channels[0]["channel_type"] == "voice"


def test_add_channel_duplicate_returns_409(client):
    contact = _make_contact(client)
    client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "voice", "channel_value": "+911234567890"},
        headers=ORG_HEADERS,
    )
    r = client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "voice", "channel_value": "+911234567890"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 409


def test_set_channel_primary(client):
    contact = _make_contact(client)
    ch1 = client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "voice", "channel_value": "+919876500001", "is_primary": True},
        headers=ORG_HEADERS,
    ).json()[0]
    ch2 = client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "sms", "channel_value": "+919876500002"},
        headers=ORG_HEADERS,
    ).json()
    # ch2 now has two entries; find the sms one
    sms_ch = next(c for c in ch2 if c["channel_value"] == "+919876500002")
    r = client.patch(
        f"/v1/contacts/{contact['id']}/channels/{sms_ch['id']}",
        json={"is_primary": True},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    updated = r.json()
    primaries = [c for c in updated if c["is_primary"]]
    assert len(primaries) == 1
    assert primaries[0]["channel_value"] == "+919876500002"
    # old primary ch1 must be demoted
    old_primary = next(c for c in updated if c["id"] == ch1["id"])
    assert not old_primary["is_primary"]


def test_delete_channel(client):
    contact = _make_contact(client)
    channels = client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "voice", "channel_value": "+919876500099"},
        headers=ORG_HEADERS,
    ).json()
    ch_id = channels[0]["id"]
    r = client.delete(
        f"/v1/contacts/{contact['id']}/channels/{ch_id}",
        headers=ORG_HEADERS,
    )
    assert r.status_code == 204
    # Contact should now have no channels
    contact_data = client.get(f"/v1/contacts/{contact['id']}", headers=ORG_HEADERS).json()
    assert contact_data["channels"] == []


# ── Manual-entry phone normalisation (parity with CSV import / lead webhook) ───


def test_create_contact_normalises_national_number(client):
    r = client.post(
        "/v1/contacts",
        json={"display_name": "Local Format", "phone_number": "98765 43211"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 201
    assert r.json()["channels"][0]["channel_value"] == "+919876543211"


def test_create_contact_rejects_invalid_phone(client):
    r = client.post(
        "/v1/contacts",
        json={"display_name": "Bad Number", "phone_number": "12345"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 422
    assert "phone_number" in r.json()["detail"]


def test_create_contact_duplicate_detected_across_formats(client):
    first = client.post(
        "/v1/contacts",
        json={"display_name": "Canonical", "phone_number": "+919876543212"},
        headers=ORG_HEADERS,
    )
    assert first.status_code == 201
    # Same number typed in national format must hit the duplicate guard,
    # not create a second contact with a raw-string channel value.
    dup = client.post(
        "/v1/contacts",
        json={"display_name": "Duplicate", "phone_number": "098765 43212"},
        headers=ORG_HEADERS,
    )
    assert dup.status_code == 409


def test_add_channel_normalises_and_rejects_invalid(client):
    contact = client.post(
        "/v1/contacts", json={"display_name": "Channels"}, headers=ORG_HEADERS
    ).json()

    ok = client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "sms", "channel_value": "98765-43213", "is_primary": True},
        headers=ORG_HEADERS,
    )
    assert ok.status_code == 201
    assert any(c["channel_value"] == "+919876543213" for c in ok.json())

    bad = client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "voice", "channel_value": "not-a-number"},
        headers=ORG_HEADERS,
    )
    assert bad.status_code == 422


def test_update_channel_normalises_value(client):
    contact = client.post(
        "/v1/contacts",
        json={"display_name": "Editable", "phone_number": "+919876543214"},
        headers=ORG_HEADERS,
    ).json()
    channel_id = contact["channels"][0]["id"]

    r = client.patch(
        f"/v1/contacts/{contact['id']}/channels/{channel_id}",
        json={"channel_value": "98765 43215"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    assert any(c["channel_value"] == "+919876543215" for c in r.json())


# ── Restore-on-re-add for soft-deleted contacts (Customer Zero friction) ──────


def test_readding_deleted_contact_restores_it_with_history_identity(client):
    created = client.post(
        "/v1/contacts",
        json={"display_name": "Mistake Delete", "phone_number": "+919876543216"},
        headers=ORG_HEADERS,
    ).json()
    assert client.delete(f"/v1/contacts/{created['id']}", headers=ORG_HEADERS).status_code == 204

    # "Add them again" = the undo gesture: same number must restore the SAME
    # contact (conversations/calls/notes history hangs off its id), not 409.
    readd = client.post(
        "/v1/contacts",
        json={"display_name": "Restored Name", "phone_number": "+919876543216"},
        headers=ORG_HEADERS,
    )
    assert readd.status_code == 200  # restored, not created
    assert readd.json()["id"] == created["id"]
    assert readd.json()["display_name"] == "Restored Name"

    # Restored contact is visible in the list again
    listing = client.get("/v1/contacts", headers=ORG_HEADERS).json()
    assert any(c["id"] == created["id"] for c in listing)


def test_readding_deleted_contact_can_gain_new_channel(client):
    created = client.post(
        "/v1/contacts",
        json={"display_name": "Voice Only", "phone_number": "+919876543217"},
        headers=ORG_HEADERS,
    ).json()
    client.delete(f"/v1/contacts/{created['id']}", headers=ORG_HEADERS)

    readd = client.post(
        "/v1/contacts",
        json={
            "display_name": "Voice And WA",
            "phone_number": "+919876543217",
            "whatsapp_number": "+919876543217",
        },
        headers=ORG_HEADERS,
    )
    assert readd.status_code == 200
    types = {c["channel_type"] for c in readd.json()["channels"]}
    assert types == {"voice", "whatsapp"}


def test_live_duplicate_still_conflicts(client):
    client.post(
        "/v1/contacts",
        json={"display_name": "Alive", "phone_number": "+919876543218"},
        headers=ORG_HEADERS,
    )
    dup = client.post(
        "/v1/contacts",
        json={"display_name": "Second", "phone_number": "+919876543218"},
        headers=ORG_HEADERS,
    )
    assert dup.status_code == 409


def test_contact_calls_timeline_matches_by_number(client, db, org):
    # Softphone calls recorded without a contact_id must still appear on the
    # contact's Activity timeline (matched via the contact's numbers).
    from datetime import UTC, datetime

    from app.models.calls import Call

    from .conftest import ORG_HEADERS

    contact = client.post(
        "/v1/contacts",
        json={"display_name": "Timeline Test", "phone_number": "+919888877777"},
        headers=ORG_HEADERS,
    ).json()
    db.add(
        Call(
            organization_id=org.id,
            direction="outbound",
            call_type="webrtc",
            status="completed",
            to_number="+919888877777",
            contact_id=None,  # the pre-fix softphone shape
            started_at=datetime.now(UTC),
        )
    )
    db.commit()

    # The timeline endpoint is role-scoped now — authenticate as a real user.
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    owner = User(
        email=f"owner-tl@{org.slug}.example",
        full_name="Owner",
        password_hash=hash_password("x" * 10),
    )
    db.add(owner)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=owner.id, role="owner"))
    db.commit()
    token = create_access_token(user_id=str(owner.id), org_id=str(org.id), role="owner")

    rows = client.get(
        f"/v1/contacts/{contact['id']}/calls", headers={"Authorization": f"Bearer {token}"}
    ).json()
    assert len(rows) == 1
    assert rows[0]["to_number"] == "+919888877777"
