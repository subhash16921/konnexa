from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

from app.models.messaging import ChannelAccount
from app.services import twilio_numbers


def _fake_client_with_number() -> tuple[MagicMock, MagicMock]:
    num = MagicMock()
    client = MagicMock()
    client.incoming_phone_numbers.list.return_value = [num]
    return client, num


def test_webhook_urls(monkeypatch):
    monkeypatch.setattr(twilio_numbers.settings, "api_base_url", "https://api.example.com/")
    urls = twilio_numbers.webhook_urls()
    assert urls.sms == "https://api.example.com/v1/webhooks/twilio"
    assert urls.voice == "https://api.example.com/v1/webhooks/twilio/voice"


def test_assign_creates_channel_accounts_and_configures_webhooks(db, org, monkeypatch):
    client, num = _fake_client_with_number()
    monkeypatch.setattr(twilio_numbers.twilio_svc, "master_client", lambda: client)
    monkeypatch.setattr(twilio_numbers.settings, "api_base_url", "https://api.example.com")

    accounts = twilio_numbers.assign_number_to_org(db, org=org, phone_number="+16168982171")

    assert {a.channel_type for a in accounts} == {"sms", "voice"}
    num.update.assert_called_once()
    _, kwargs = num.update.call_args
    assert kwargs["sms_url"] == "https://api.example.com/v1/webhooks/twilio"
    assert kwargs["voice_url"] == "https://api.example.com/v1/webhooks/twilio/voice"

    rows = db.scalars(select(ChannelAccount).where(ChannelAccount.organization_id == org.id)).all()
    assert len(rows) == 2
    assert all(r.provider_account_id == "+16168982171" and r.status == "active" for r in rows)


def test_assign_is_idempotent(db, org, monkeypatch):
    client, _ = _fake_client_with_number()
    monkeypatch.setattr(twilio_numbers.twilio_svc, "master_client", lambda: client)

    twilio_numbers.assign_number_to_org(db, org=org, phone_number="+16168982171")
    twilio_numbers.assign_number_to_org(db, org=org, phone_number="+16168982171")

    rows = db.scalars(select(ChannelAccount).where(ChannelAccount.organization_id == org.id)).all()
    assert len(rows) == 2  # updated in place, not duplicated


def test_assign_number_not_found_raises(db, org, monkeypatch):
    client = MagicMock()
    client.incoming_phone_numbers.list.return_value = []
    monkeypatch.setattr(twilio_numbers.twilio_svc, "master_client", lambda: client)

    with pytest.raises(twilio_numbers.NumberAssignmentError):
        twilio_numbers.assign_number_to_org(db, org=org, phone_number="+19999999999")


# ── Route-level role guard (ID-39): owner must be able to manage numbers ──────
# The endpoints previously hand-rolled `role != "admin"`, locking out the OWNER
# role — the very person who assigns the org's first number (found live by
# Customer Zero on PRD).


def _role_headers(db, org, role):
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    user = User(
        email=f"{role}-numbers@{org.slug}.example",
        full_name=role.title(),
        password_hash=hash_password("x" * 10),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=role))
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role=role)
    return {"Authorization": f"Bearer {token}"}


def test_owner_can_assign_number(client, db, org, monkeypatch):
    from app.services import twilio_numbers as svc

    monkeypatch.setattr(svc, "assign_number_to_org", lambda *a, **k: None)
    resp = client.post(
        "/v1/numbers/assign",
        json={"phone_number": "+17624726665", "channel_types": ["voice", "sms"]},
        headers=_role_headers(db, org, "owner"),
    )
    assert resp.status_code == 201, resp.text


def test_admin_can_assign_number(client, db, org, monkeypatch):
    from app.services import twilio_numbers as svc

    monkeypatch.setattr(svc, "assign_number_to_org", lambda *a, **k: None)
    resp = client.post(
        "/v1/numbers/assign",
        json={"phone_number": "+17624726665", "channel_types": ["voice"]},
        headers=_role_headers(db, org, "admin"),
    )
    assert resp.status_code == 201, resp.text


def test_agent_cannot_assign_number(client, db, org):
    resp = client.post(
        "/v1/numbers/assign",
        json={"phone_number": "+17624726665", "channel_types": ["voice"]},
        headers=_role_headers(db, org, "agent"),
    )
    assert resp.status_code == 403
