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
        "body": "Hello, your appointment is confirmed.",
        "direction": "outbound",
    }
    r = client.post("/v1/conversations/messages", json=payload, headers=ORG_HEADERS)
    assert r.status_code == 201
    msg = r.json()
    assert msg["direction"] == "outbound"
    assert msg["status"] == "queued"
    assert msg["body"] == "Hello, your appointment is confirmed."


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


def test_create_inbound_message(client):
    contact = _make_contact(client)
    conv = client.post(
        "/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS
    ).json()
    payload = {"conversation_id": conv["id"], "body": "Yes, confirmed!", "direction": "inbound"}
    r = client.post("/v1/conversations/messages", json=payload, headers=ORG_HEADERS)
    assert r.status_code == 201
    msg = r.json()
    assert msg["direction"] == "inbound"
    assert msg["status"] == "received"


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
