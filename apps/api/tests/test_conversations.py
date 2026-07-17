from __future__ import annotations

import uuid

from .conftest import ORG_HEADERS

CONTACT_PAYLOAD = {"display_name": "Asha Menon"}


def _make_contact(client):
    return client.post("/v1/contacts", json=CONTACT_PAYLOAD, headers=ORG_HEADERS).json()


def test_list_conversations_empty(client):
    r = client.get("/v1/conversations", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_conversation(client):
    contact = _make_contact(client)
    payload = {"contact_id": contact["id"], "subject": "Implant inquiry", "priority": "high"}
    r = client.post("/v1/conversations", json=payload, headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["contact_id"] == contact["id"]
    assert data["subject"] == "Implant inquiry"
    assert data["status"] == "open"


def test_get_conversation_by_id(client):
    contact = _make_contact(client)
    conv = client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()
    r = client.get(f"/v1/conversations/{conv['id']}", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json()["id"] == conv["id"]


def test_get_conversation_not_found(client):
    r = client.get(f"/v1/conversations/{uuid.uuid4()}", headers=ORG_HEADERS)
    assert r.status_code == 404


def test_list_messages_empty(client):
    contact = _make_contact(client)
    conv = client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()
    r = client.get(f"/v1/conversations/{conv['id']}/messages", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_outbound_message(client):
    contact = _make_contact(client)
    conv = client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()
    payload = {
        "conversation_id": conv["id"],
        "body": "Hello, your order is confirmed.",
        "direction": "outbound",
    }
    r = client.post("/v1/conversations/messages", json=payload, headers=ORG_HEADERS)
    assert r.status_code == 201
    msg = r.json()
    assert msg["direction"] == "outbound"
    assert msg["status"] == "queued"
    assert msg["body"] == "Hello, your order is confirmed."


def test_outbound_sms_is_dispatched_via_twilio(client, db, monkeypatch):
    """An outbound SMS on a conversation with a number actually sends via Twilio."""
    from sqlalchemy import select

    from app.models.crm import Contact, ContactChannel
    from app.models.messaging import ChannelAccount, Conversation, Message
    from app.services import twilio as twilio_svc
    from app.services.twilio import SentMessage

    from .conftest import TEST_ORG_ID

    contact = Contact(organization_id=TEST_ORG_ID, display_name="Bob")
    db.add(contact)
    db.flush()
    db.add(
        ContactChannel(
            organization_id=TEST_ORG_ID,
            contact_id=contact.id,
            channel_type="sms",
            channel_value="+12025550111",
        )
    )
    ca = ChannelAccount(
        organization_id=TEST_ORG_ID,
        channel_type="sms",
        provider="twilio",
        provider_account_id="+16168982171",
        status="active",
    )
    db.add(ca)
    db.flush()
    conv = Conversation(
        organization_id=TEST_ORG_ID,
        contact_id=contact.id,
        channel_account_id=ca.id,
        channel_type="sms",
    )
    db.add(conv)
    db.commit()

    sent: dict = {}

    def fake_send_sms(*, from_number, to_number, body):
        sent.update(from_number=from_number, to_number=to_number, body=body)
        return SentMessage(provider_message_id="SM123", status="queued")

    monkeypatch.setattr(twilio_svc, "send_sms", fake_send_sms)

    r = client.post(
        "/v1/conversations/messages",
        json={"conversation_id": str(conv.id), "body": "hi there", "direction": "outbound"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 201
    assert sent == {"from_number": "+16168982171", "to_number": "+12025550111", "body": "hi there"}

    msg = db.scalar(select(Message).where(Message.conversation_id == conv.id))
    assert msg.provider_message_id == "SM123"
    assert msg.channel_type == "sms"


def test_create_inbound_message_is_rejected(client):
    # Inbound exists only via provider webhooks — a client-supplied "inbound"
    # would fabricate what a customer said (RBAC audit 2026-07-16).
    contact = _make_contact(client)
    conv = client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()
    payload = {"conversation_id": conv["id"], "body": "Yes, confirmed!", "direction": "inbound"}
    r = client.post("/v1/conversations/messages", json=payload, headers=ORG_HEADERS)
    assert r.status_code == 422
    assert "webhook" in r.json()["detail"]


def test_list_messages_returns_created(client):
    contact = _make_contact(client)
    conv = client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()
    for body in ("First message", "Second message"):
        client.post(
            "/v1/conversations/messages",
            json={"conversation_id": conv["id"], "body": body, "direction": "outbound"},
            headers=ORG_HEADERS,
        )
    r = client.get(f"/v1/conversations/{conv['id']}/messages", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert len(r.json()) == 2


def test_list_messages_wrong_conversation_not_found(client):
    r = client.get(f"/v1/conversations/{uuid.uuid4()}/messages", headers=ORG_HEADERS)
    assert r.status_code == 404


# ── PATCH /v1/conversations/{id} ───────────────────────────────────────────────


def _make_conv(client):
    contact = client.post("/v1/contacts", json={"display_name": "Bot"}, headers=ORG_HEADERS).json()
    return client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()


def test_patch_conversation_status(client):
    conv = _make_conv(client)
    r = client.patch(
        f"/v1/conversations/{conv['id']}", json={"status": "resolved"}, headers=ORG_HEADERS
    )
    assert r.status_code == 200
    assert r.json()["status"] == "resolved"


def test_patch_conversation_priority(client):
    conv = _make_conv(client)
    r = client.patch(
        f"/v1/conversations/{conv['id']}", json={"priority": "urgent"}, headers=ORG_HEADERS
    )
    assert r.status_code == 200
    assert r.json()["priority"] == "urgent"


def _make_user(db, email="agent@test.com"):
    from app.models.identity import Membership, User

    from .conftest import TEST_ORG_ID

    user = User(email=email, full_name="Test Agent", password_hash="x")
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=TEST_ORG_ID, user_id=user.id, role="agent"))
    db.commit()
    return user


def test_patch_conversation_assigned_to(client, db):
    user = _make_user(db)
    conv = _make_conv(client)
    r = client.patch(
        f"/v1/conversations/{conv['id']}",
        json={"assigned_to_user_id": str(user.id)},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    assert r.json()["assigned_to_user_id"] == str(user.id)


def test_patch_conversation_clear_assigned_to(client, db):
    user = _make_user(db, email="agent2@test.com")
    conv = _make_conv(client)
    client.patch(
        f"/v1/conversations/{conv['id']}",
        json={"assigned_to_user_id": str(user.id)},
        headers=ORG_HEADERS,
    )
    r = client.patch(
        f"/v1/conversations/{conv['id']}",
        json={"assigned_to_user_id": None},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    assert r.json()["assigned_to_user_id"] is None


def test_patch_conversation_not_found(client):
    r = client.patch(
        f"/v1/conversations/{uuid.uuid4()}",
        json={"status": "resolved"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 404


# ── GET /v1/conversations with filters ────────────────────────────────────────


def test_list_conversations_filter_by_status(client):
    contact = client.post("/v1/contacts", json={"display_name": "X"}, headers=ORG_HEADERS).json()
    conv = client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()
    client.patch(
        f"/v1/conversations/{conv['id']}", json={"status": "resolved"}, headers=ORG_HEADERS
    )
    client.post("/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS)

    open_r = client.get("/v1/conversations?status=open", headers=ORG_HEADERS)
    assert open_r.status_code == 200
    assert all(c["status"] == "open" for c in open_r.json())

    resolved_r = client.get("/v1/conversations?status=resolved", headers=ORG_HEADERS)
    assert resolved_r.status_code == 200
    assert all(c["status"] == "resolved" for c in resolved_r.json())


# ── Duplicate-thread prevention (Customer Zero friction, 2026-07-15) ──────────


def test_create_conversation_reuses_open_thread(client):
    """Creating twice for the same contact+channel returns the SAME thread —
    matches the inbound webhook's find-or-open, so a customer can never be
    forked into parallel conversations by the New-conversation button."""
    contact = _make_contact(client)
    first = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_type": "whatsapp"},
        headers=ORG_HEADERS,
    )
    assert first.status_code == 201
    second = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_type": "whatsapp"},
        headers=ORG_HEADERS,
    )
    assert second.status_code == 200  # reused, not created
    assert second.json()["id"] == first.json()["id"]


def test_create_conversation_different_channel_gets_own_thread(client):
    contact = _make_contact(client)
    wa = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_type": "whatsapp"},
        headers=ORG_HEADERS,
    ).json()
    sms = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_type": "sms"},
        headers=ORG_HEADERS,
    )
    assert sms.status_code == 201
    assert sms.json()["id"] != wa["id"]
    assert sms.json()["channel_type"] == "sms"  # payload channel honoured (was ignored)


def test_create_conversation_resolved_thread_not_reused(client):
    contact = _make_contact(client)
    first = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_type": "whatsapp"},
        headers=ORG_HEADERS,
    ).json()
    client.patch(
        f"/v1/conversations/{first['id']}", json={"status": "resolved"}, headers=ORG_HEADERS
    )
    again = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_type": "whatsapp"},
        headers=ORG_HEADERS,
    )
    assert again.status_code == 201  # resolved history stays closed; new thread opens
    assert again.json()["id"] != first["id"]


# ── Outbound dispatch uses the org's number (Customer Zero, 2026-07-15) ───────


def _seed_sms_account(db):
    from app.models.messaging import ChannelAccount

    from .conftest import TEST_ORG_ID

    account = ChannelAccount(
        organization_id=TEST_ORG_ID,
        channel_type="sms",
        provider="twilio",
        provider_account_id="+17624726665",
        status="active",
    )
    db.add(account)
    db.commit()
    return account


def test_manual_conversation_send_dispatches_via_org_number(client, db, monkeypatch):
    """Manually-created conversations never set channel_account_id, so sends
    parked as 'queued' forever despite an assigned number. Dispatch now falls
    back to the org's active channel account."""
    from app.api.routes import conversations as conv_routes
    from app.services.twilio import SentMessage

    _seed_sms_account(db)
    contact = client.post(
        "/v1/contacts",
        json={"display_name": "Send Test", "phone_number": "+919876543219"},
        headers=ORG_HEADERS,
    ).json()
    client.post(
        f"/v1/contacts/{contact['id']}/channels",
        json={"channel_type": "sms", "channel_value": "+919876543219"},
        headers=ORG_HEADERS,
    )
    conv = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_type": "sms"},
        headers=ORG_HEADERS,
    ).json()

    sent = {}

    def fake_send_sms(*, from_number, to_number, body):
        sent.update(from_number=from_number, to_number=to_number, body=body)
        return SentMessage(provider_message_id="SM-dispatch-1", status="queued")

    monkeypatch.setattr(conv_routes.twilio_svc, "send_sms", fake_send_sms)
    r = client.post(
        "/v1/conversations/messages",
        json={"conversation_id": conv["id"], "body": "hello", "direction": "outbound"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 201, r.text
    assert sent["from_number"] == "+17624726665"
    assert sent["to_number"] == "+919876543219"
    from sqlalchemy import select as _select

    from app.models.messaging import Message as _Message

    db.expire_all()
    row = db.scalar(_select(_Message).where(_Message.id == r.json()["id"]))
    assert row.provider_message_id == "SM-dispatch-1"


# ── Cache poisoning regression (root cause of the flaky inbox e2e) ────────────


def test_cursor_page_does_not_poison_default_list_cache(client, db):
    """Any cursor/filtered/custom-limit response used to overwrite the org's
    default-first-page cache key — a later unfiltered poll then served one
    page-2 row as the entire inbox. Only the default unfiltered first page may
    write the cache."""
    import fakeredis

    from app.core.redis import get_redis as route_get_redis

    r = fakeredis.FakeRedis(decode_responses=True)
    client.app.dependency_overrides[route_get_redis] = lambda: r
    try:
        for i in range(3):
            contact = client.post(
                "/v1/contacts", json={"display_name": f"Cache {i}"}, headers=ORG_HEADERS
            ).json()
            client.post(
                "/v1/conversations",
                json={"contact_id": contact["id"]},
                headers=ORG_HEADERS,
            )

        # Default unfiltered page: 3 rows, and this MAY cache.
        assert len(client.get("/v1/conversations", headers=ORG_HEADERS).json()) == 3

        # A short page + its cursor page (1 row) — must NOT touch the cache.
        page1 = client.get("/v1/conversations?limit=2", headers=ORG_HEADERS)
        cursor = page1.headers.get("X-Next-Cursor")
        assert cursor
        page2 = client.get(f"/v1/conversations?after={cursor}", headers=ORG_HEADERS)
        assert len(page2.json()) == 1

        # The default view must still be the full list, not the poisoned page 2.
        assert len(client.get("/v1/conversations", headers=ORG_HEADERS).json()) == 3

        # Filtered views must not poison it either.
        client.get("/v1/conversations?status=resolved", headers=ORG_HEADERS)
        assert len(client.get("/v1/conversations", headers=ORG_HEADERS).json()) == 3
    finally:
        client.app.dependency_overrides.pop(route_get_redis, None)


def test_create_conversation_with_explicit_sending_account(client, db, org):
    # Multi-number orgs pick the number a new thread sends from.
    from app.models.messaging import ChannelAccount

    a1 = ChannelAccount(
        organization_id=org.id,
        channel_type="whatsapp",
        provider="twilio",
        provider_account_id="+15550001111",
        status="active",
    )
    a2 = ChannelAccount(
        organization_id=org.id,
        channel_type="whatsapp",
        provider="twilio",
        provider_account_id="+15550002222",
        status="active",
    )
    db.add_all([a1, a2])
    db.commit()

    contact = _make_contact(client)
    r = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"], "channel_account_id": str(a2.id)},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 201, r.text
    from app.models.messaging import Conversation

    assert db.get(Conversation, uuid.UUID(r.json()["id"])).channel_account_id == a2.id

    # Wrong-channel / inactive / foreign account ids are rejected, not ignored.
    sms_acct = ChannelAccount(
        organization_id=org.id,
        channel_type="sms",
        provider="twilio",
        provider_account_id="+15550003333",
        status="active",
    )
    db.add(sms_acct)
    db.commit()
    contact2 = client.post(
        "/v1/contacts", json={"display_name": "Second"}, headers=ORG_HEADERS
    ).json()
    r = client.post(
        "/v1/conversations",
        json={
            "contact_id": contact2["id"],
            "channel_type": "whatsapp",
            "channel_account_id": str(sms_acct.id),
        },
        headers=ORG_HEADERS,
    )
    assert r.status_code == 422
