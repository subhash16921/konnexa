"""DPDP / data-subject tooling: export, right-to-erasure, retention."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel, Note
from app.models.identity import Membership, User
from app.models.messaging import Conversation, Message
from app.models.ops import AuditLog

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


def _subject(db, org):
    """A contact with channels, a conversation+message, a call, and a note."""
    c = Contact(
        organization_id=org.id,
        display_name="Raj Kumar",
        given_name="Raj",
        family_name="Kumar",
        metadata_={"city": "Pune"},
    )
    db.add(c)
    db.flush()
    db.add(
        ContactChannel(
            organization_id=org.id,
            contact_id=c.id,
            channel_type="voice",
            channel_value="+919812345678",
            is_primary=True,
        )
    )
    conv = Conversation(
        organization_id=org.id, contact_id=c.id, channel_type="whatsapp", status="open"
    )
    db.add(conv)
    db.flush()
    db.add(
        Message(
            organization_id=org.id,
            conversation_id=conv.id,
            contact_id=c.id,
            direction="inbound",
            channel_type="whatsapp",
            body="my account number is 12345",
            status="received",
        )
    )
    db.add(
        Call(
            organization_id=org.id,
            contact_id=c.id,
            direction="outbound",
            call_type="webrtc",
            status="completed",
            to_number="+919812345678",
            recording_url="https://api.twilio.com/rec/RE1",
            payload={"acw_notes": "wants a callback"},
            started_at=datetime.now(UTC),
        )
    )
    db.add(Note(organization_id=org.id, contact_id=c.id, body="VIP customer"))
    db.commit()
    return c


# ── DSR export ───────────────────────────────────────────────────────────────


def test_dsr_export_bundles_everything(client, db, org):
    _u, admin = _role(db, org, "admin", "dpo")
    c = _subject(db, org)
    resp = client.get(f"/v1/privacy/contacts/{c.id}/export", headers=admin)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    bundle = json.loads(resp.text)
    assert bundle["contact"]["display_name"] == "Raj Kumar"
    assert bundle["channels"][0]["value"] == "+919812345678"
    assert any("account number" in m["body"] for m in bundle["messages"])
    assert bundle["calls"] and bundle["notes"]
    # Audited.
    assert db.scalar(select(AuditLog).where(AuditLog.action == "privacy.dsr_export")) is not None


def test_dsr_export_is_owner_admin_only(client, db, org):
    _u, agent = _role(db, org, "agent", "agent-dpo")
    c = _subject(db, org)
    assert client.get(f"/v1/privacy/contacts/{c.id}/export", headers=agent).status_code == 403


# ── Erasure ──────────────────────────────────────────────────────────────────


def test_erasure_scrubs_all_pii_and_tombstones(client, db, org):
    _u, admin = _role(db, org, "admin", "dpo2")
    c = _subject(db, org)

    resp = client.post(f"/v1/privacy/contacts/{c.id}/erase", headers=admin)
    assert resp.status_code == 200
    body = resp.json()
    assert body["erased"] is True
    assert body["counts"]["messages"] == 1 and body["counts"]["channels"] == 1

    db.expire_all()
    contact = db.get(Contact, c.id)
    assert contact.display_name == "[erased]"
    assert contact.given_name is None and contact.metadata_ == {}
    assert contact.erased_at is not None and contact.deleted_at is not None
    # Channels gone; message + note bodies + call recording scrubbed.
    assert db.scalars(select(ContactChannel).where(ContactChannel.contact_id == c.id)).all() == []
    msg = db.scalar(select(Message).where(Message.contact_id == c.id))
    assert msg.body == "[erased]"
    call = db.scalar(select(Call).where(Call.contact_id == c.id))
    assert call.recording_url is None and call.to_number is None
    assert (call.payload or {}).get("acw_notes") is None
    note = db.scalar(select(Note).where(Note.contact_id == c.id))
    assert note.body == "[erased]"
    # Audit keeps counts, never the PII.
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "privacy.contact_erased"))
    assert entry is not None and entry.payload["messages"] == 1

    # Erased contact drops out of the normal list (deleted_at set).
    listed = client.get("/v1/contacts", headers=ORG_HEADERS).json()
    assert all(row["id"] != str(c.id) for row in listed)


def test_double_erasure_is_rejected(client, db, org):
    _u, admin = _role(db, org, "admin", "dpo3")
    c = _subject(db, org)
    assert client.post(f"/v1/privacy/contacts/{c.id}/erase", headers=admin).status_code == 200
    assert client.post(f"/v1/privacy/contacts/{c.id}/erase", headers=admin).status_code == 409


def test_erasure_is_owner_admin_only(client, db, org):
    _u, sup = _role(db, org, "supervisor", "sup-dpo")
    c = _subject(db, org)
    assert client.post(f"/v1/privacy/contacts/{c.id}/erase", headers=sup).status_code == 403


# ── Retention ────────────────────────────────────────────────────────────────


def test_message_retention_redacts_old_bodies(client, db, org):
    _u, admin = _role(db, org, "owner", "ret-owner")
    c = _subject(db, org)
    # Age one message beyond the window, keep another fresh.
    old = db.scalar(select(Message).where(Message.contact_id == c.id))
    old.created_at = datetime.now(UTC) - timedelta(days=400)
    conv_id = old.conversation_id
    db.add(
        Message(
            organization_id=org.id,
            conversation_id=conv_id,
            contact_id=c.id,
            direction="outbound",
            channel_type="whatsapp",
            body="recent reply",
            status="sent",
        )
    )
    db.commit()

    # No policy → nothing happens.
    assert client.post("/v1/privacy/retention/run", headers=admin).json()["redacted"] == 0

    # Set a 365-day message policy, then run.
    client.patch("/v1/organizations/me", json={"message_retention_days": 365}, headers=ORG_HEADERS)
    result = client.post("/v1/privacy/retention/run", headers=admin).json()
    assert result["redacted"] == 1 and result["policy"] == 365

    db.expire_all()
    bodies = {m.body for m in db.scalars(select(Message).where(Message.contact_id == c.id)).all()}
    assert "[erased]" in bodies and "recent reply" in bodies
