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
