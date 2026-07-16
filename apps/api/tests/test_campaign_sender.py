from __future__ import annotations

import uuid

import pytest

from app.models.crm import Contact, ContactChannel
from app.models.messaging import ChannelAccount, Conversation, Message
from app.models.templates import Campaign, CampaignRecipient, Template
from app.services import campaign_sender
from app.services.twilio import SentMessage

from .conftest import TEST_ORG_ID


@pytest.fixture(autouse=True)
def _no_pacing(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "campaign_send_pacing_seconds", 0.0)


@pytest.fixture(autouse=True)
def _quiet_redis_publish(monkeypatch):
    monkeypatch.setattr(campaign_sender, "get_redis", lambda: (_ for _ in ()).throw(RuntimeError))


@pytest.fixture
def sends(monkeypatch):
    calls: list[dict] = []

    def fake_send(*, from_number, to_number, body):
        calls.append({"from": from_number, "to": to_number, "body": body})
        return SentMessage(provider_message_id=f"SM-{len(calls)}", status="queued")

    monkeypatch.setattr(campaign_sender.twilio_svc, "send_whatsapp", fake_send)
    monkeypatch.setattr(campaign_sender.twilio_svc, "send_sms", fake_send)
    return calls


def _seed_campaign(db, org, *, campaign_type="whatsapp", status="active", with_template=True):
    template = None
    if with_template:
        template = Template(
            organization_id=org.id,
            name="Promo",
            kind="campaign",
            channel_type=campaign_type,
            body="Hi {{name}}, offer inside!",
            status="approved",
        )
        db.add(template)
        db.flush()
    account = ChannelAccount(
        organization_id=org.id,
        channel_type=campaign_type,
        provider="twilio",
        provider_account_id="+15550001111",
        status="active",
    )
    db.add(account)
    campaign = Campaign(
        organization_id=org.id,
        name="Test blast",
        campaign_type=campaign_type,
        status=status,
        template_id=template.id if template else None,
    )
    db.add(campaign)
    db.commit()
    return campaign


def _seed_recipient(db, org, campaign, *, name="Susheel", with_channel=True, is_dnc=False):
    contact = Contact(organization_id=org.id, display_name=name)
    db.add(contact)
    db.flush()
    if with_channel:
        db.add(
            ContactChannel(
                organization_id=org.id,
                contact_id=contact.id,
                channel_type=campaign.campaign_type,
                channel_value=f"+9198{uuid.uuid4().hex[:8]}",
                is_primary=True,
            )
        )
    recipient = CampaignRecipient(
        organization_id=org.id,
        campaign_id=campaign.id,
        contact_id=contact.id,
        status="pending",
        is_dnc=is_dnc,
    )
    db.add(recipient)
    db.commit()
    return recipient


def _run(campaign):
    campaign_sender.run_campaign_send(str(campaign.id), str(TEST_ORG_ID))


def test_sends_rendered_template_and_completes(db, org, sends):
    campaign = _seed_campaign(db, org)
    r1 = _seed_recipient(db, org, campaign, name="Susheel")
    r2 = _seed_recipient(db, org, campaign, name="Varun")

    _run(campaign)

    assert [s["body"] for s in sends] == [
        "Hi Susheel, offer inside!",
        "Hi Varun, offer inside!",
    ]
    db.expire_all()
    assert db.get(CampaignRecipient, r1.id).status == "sent"
    assert db.get(CampaignRecipient, r2.id).status == "sent"
    assert db.get(Campaign, campaign.id).status == "completed"
    assert db.get(Campaign, campaign.id).sent_at is not None
    # Every send landed in a conversation as a template message.
    msgs = db.query(Message).filter_by(organization_id=org.id).all()
    assert len(msgs) == 2
    assert all(m.message_type == "template" and m.provider_message_id for m in msgs)


def test_reuses_open_conversation(db, org, sends):
    campaign = _seed_campaign(db, org)
    recipient = _seed_recipient(db, org, campaign)
    conv = Conversation(
        organization_id=org.id,
        contact_id=recipient.contact_id,
        channel_type="whatsapp",
        status="open",
    )
    db.add(conv)
    db.commit()

    _run(campaign)

    convs = db.query(Conversation).filter_by(contact_id=recipient.contact_id).all()
    assert len(convs) == 1  # find-or-open, no duplicate thread
    msg = db.query(Message).filter_by(contact_id=recipient.contact_id).one()
    assert msg.conversation_id == conv.id


def test_dnc_and_channelless_recipients_never_send(db, org, sends):
    campaign = _seed_campaign(db, org)
    dnc = _seed_recipient(db, org, campaign, is_dnc=True)
    bare = _seed_recipient(db, org, campaign, with_channel=False)
    ok = _seed_recipient(db, org, campaign, name="Fine")

    _run(campaign)

    assert len(sends) == 1
    db.expire_all()
    assert db.get(CampaignRecipient, dnc.id).status == "failed"
    assert "do-not-contact" in db.get(CampaignRecipient, dnc.id).last_error
    assert db.get(CampaignRecipient, bare.id).status == "failed"
    assert "no whatsapp channel" in db.get(CampaignRecipient, bare.id).last_error
    assert db.get(CampaignRecipient, ok.id).status == "sent"
    # Blocked recipients don't stop the campaign from completing.
    assert db.get(Campaign, campaign.id).status == "completed"


def test_one_send_failure_does_not_stop_the_batch(db, org, monkeypatch):
    campaign = _seed_campaign(db, org)
    r1 = _seed_recipient(db, org, campaign, name="Boom")
    r2 = _seed_recipient(db, org, campaign, name="Fine")

    calls: list[str] = []

    def flaky(*, from_number, to_number, body):
        calls.append(body)
        if "Boom" in body:
            raise RuntimeError("twilio 21211 invalid number")
        return SentMessage(provider_message_id="SM-ok", status="queued")

    monkeypatch.setattr(campaign_sender.twilio_svc, "send_whatsapp", flaky)

    _run(campaign)

    db.expire_all()
    assert db.get(CampaignRecipient, r1.id).status == "failed"
    assert "21211" in db.get(CampaignRecipient, r1.id).last_error
    assert db.get(CampaignRecipient, r2.id).status == "sent"
    assert db.get(Campaign, campaign.id).status == "completed"


def test_paused_campaign_sends_nothing(db, org, sends):
    campaign = _seed_campaign(db, org, status="paused")
    _seed_recipient(db, org, campaign)
    _run(campaign)
    assert sends == []


def test_missing_template_pauses_campaign(db, org, sends):
    campaign = _seed_campaign(db, org, with_template=False)
    _seed_recipient(db, org, campaign)
    _run(campaign)
    assert sends == []
    db.expire_all()
    assert db.get(Campaign, campaign.id).status == "paused"


def test_batch_continuation_processes_all(db, org, sends, monkeypatch):
    # Service Bus unset in tests → the re-enqueue falls back to running the
    # next batch inline; with BATCH_SIZE=2 and 3 recipients everything must
    # still complete in one entry call.
    monkeypatch.setattr(campaign_sender, "BATCH_SIZE", 2)
    campaign = _seed_campaign(db, org)
    for i in range(3):
        _seed_recipient(db, org, campaign, name=f"C{i}")

    _run(campaign)

    assert len(sends) == 3
    db.expire_all()
    assert db.get(Campaign, campaign.id).status == "completed"


def test_voice_campaign_is_refused(db, org, sends):
    campaign = _seed_campaign(db, org, campaign_type="voice", with_template=False)
    _run(campaign)
    assert sends == []
    db.expire_all()
    assert db.get(Campaign, campaign.id).status == "active"  # untouched


def test_sent_recipients_are_not_resent(db, org, sends):
    # Service Bus redelivery re-runs the whole entry — only pending rows go out.
    campaign = _seed_campaign(db, org)
    done = _seed_recipient(db, org, campaign, name="Done")
    done.status = "sent"
    db.commit()
    fresh = _seed_recipient(db, org, campaign, name="Fresh")

    _run(campaign)

    assert len(sends) == 1
    assert "Fresh" in sends[0]["body"]
    db.expire_all()
    assert db.get(CampaignRecipient, fresh.id).status == "sent"


def test_completed_at_needs_no_pending(db, org, sends):
    campaign = _seed_campaign(db, org)
    _run(campaign)  # zero recipients → completes immediately
    db.expire_all()
    assert db.get(Campaign, campaign.id).status == "completed"


def test_activation_endpoint_dispatches_whatsapp_campaign(db, monkeypatch):
    # End-to-end through PATCH /campaigns/{id}/status: registered org (trial
    # grants include whatsapp:outbound) activates → dev fallback background
    # task sends the batch.
    import fakeredis
    from fastapi.testclient import TestClient

    from app.core.redis import get_redis as route_get_redis
    from app.db.session import get_db
    from app.main import app
    from app.services.twilio import SentMessage as SM

    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[route_get_redis] = lambda: fakeredis.FakeRedis(decode_responses=True)
    sends: list[str] = []
    monkeypatch.setattr(
        campaign_sender.twilio_svc,
        "send_whatsapp",
        lambda *, from_number, to_number, body: (
            sends.append(body),
            SM(provider_message_id="SM-e2e", status="queued"),
        )[1],
    )
    from app.core.config import settings

    monkeypatch.setattr(settings, "campaign_send_pacing_seconds", 0.0)

    with TestClient(app) as client:
        reg = client.post(
            "/v1/auth/register",
            json={
                "org_name": "Blast Org",
                "org_slug": f"blast-{uuid.uuid4().hex[:8]}",
                "full_name": "Blast Admin",
                "email": f"blast-{uuid.uuid4().hex[:8]}@example.com",
                "password": "blast-password-1",
            },
        )
        assert reg.status_code == 201, reg.text
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        org_id = client.get("/v1/auth/me", headers=headers).json()["organization_id"]

        template = Template(
            organization_id=org_id,
            name="Promo",
            kind="campaign",
            channel_type="whatsapp",
            body="Hello {{name}}",
            status="approved",
        )
        account = ChannelAccount(
            organization_id=org_id,
            channel_type="whatsapp",
            provider="twilio",
            provider_account_id="+15550002222",
            status="active",
        )
        db.add_all([template, account])
        db.flush()
        camp = client.post(
            "/v1/campaigns",
            json={"name": "WA blast", "campaign_type": "whatsapp"},
            headers=headers,
        ).json()
        db.query(Campaign).filter_by(id=camp["id"]).update({"template_id": template.id})
        contact = Contact(organization_id=org_id, display_name="Riya")
        db.add(contact)
        db.flush()
        db.add(
            ContactChannel(
                organization_id=org_id,
                contact_id=contact.id,
                channel_type="whatsapp",
                channel_value="+919812345678",
                is_primary=True,
            )
        )
        db.add(
            CampaignRecipient(
                organization_id=org_id,
                campaign_id=camp["id"],
                contact_id=contact.id,
                status="pending",
            )
        )
        db.commit()

        r = client.patch(
            f"/v1/campaigns/{camp['id']}/status", json={"status": "active"}, headers=headers
        )
        assert r.status_code == 200, r.text

    app.dependency_overrides.clear()
    assert sends == ["Hello Riya"]
    db.expire_all()
    assert db.get(Campaign, uuid.UUID(camp["id"])).status == "completed"
    assert db.query(CampaignRecipient).filter_by(campaign_id=camp["id"]).one().status == "sent"


def test_dnc_added_after_enrolment_is_skipped_at_send(db, org, sends):
    from app.models.dialler import DNCEntry

    campaign = _seed_campaign(db, org)
    recipient = _seed_recipient(db, org, campaign, name="Late DNC")
    # Number is on the DNC list but the recipient row was NOT flagged at enrolment.
    ch = db.query(ContactChannel).filter_by(contact_id=recipient.contact_id).one()
    db.add(DNCEntry(organization_id=org.id, phone=ch.channel_value, source="agent_flag"))
    db.commit()

    _run(campaign)

    assert sends == []
    db.expire_all()
    assert db.get(CampaignRecipient, recipient.id).status == "failed"
    assert "do-not-contact" in db.get(CampaignRecipient, recipient.id).last_error


def test_opted_out_contact_is_skipped(db, org, sends):
    from app.models.crm import Contact

    campaign = _seed_campaign(db, org)
    recipient = _seed_recipient(db, org, campaign, name="Opted Out")
    contact = db.get(Contact, recipient.contact_id)
    contact.consent_status = "opted_out"
    db.commit()

    _run(campaign)

    assert sends == []
    db.expire_all()
    assert db.get(CampaignRecipient, recipient.id).status == "failed"
    assert "opted out" in db.get(CampaignRecipient, recipient.id).last_error


def test_wrong_channel_account_falls_back_to_valid_number(db, org, sends):
    # A campaign whose channel_account_id is an SMS account on a WhatsApp
    # campaign must fall back to a valid WhatsApp number, not fail everyone.
    from app.models.messaging import ChannelAccount

    campaign = _seed_campaign(db, org)  # seeds a valid whatsapp account
    sms_acct = ChannelAccount(
        organization_id=org.id,
        channel_type="sms",
        provider="twilio",
        provider_account_id="+15559999999",
        status="active",
    )
    db.add(sms_acct)
    db.flush()
    campaign.channel_account_id = sms_acct.id
    db.commit()
    _seed_recipient(db, org, campaign, name="Fallback")

    _run(campaign)

    assert len(sends) == 1
    assert sends[0]["from"] == "+15550001111"  # the valid whatsapp account


def test_name_containing_phone_placeholder_is_not_injected(db, org, sends):
    campaign = _seed_campaign(db, org)
    _seed_recipient(db, org, campaign, name="{{phone}}")
    _run(campaign)
    # Single-pass render: the literal {{phone}} in the name stays literal,
    # never substituted with the recipient's number.
    assert sends[0]["body"] == "Hi {{phone}}, offer inside!"


def test_empty_name_gets_neutral_greeting(db, org, sends):
    campaign = _seed_campaign(db, org)
    _seed_recipient(db, org, campaign, name="   ")
    _run(campaign)
    assert sends[0]["body"] == "Hi there, offer inside!"


def test_dlr_flips_recipient_to_delivered_and_failed(db, org, sends):
    # Delivery callbacks must reach the recipients table — "sent" forever is
    # the metric gap a campaign owner notices first.
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app

    campaign = _seed_campaign(db, org)
    r1 = _seed_recipient(db, org, campaign, name="Del")
    r2 = _seed_recipient(db, org, campaign, name="Und")
    _run(campaign)  # both sent, provider ids SM-1 / SM-2

    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as client:
        for sid, status in (("SM-1", "delivered"), ("SM-2", "undelivered")):
            resp = client.post(
                "/v1/webhooks/twilio/status",
                data={
                    "MessageSid": sid,
                    "MessageStatus": status,
                    "From": "+15550001111",
                    "To": "+919800000000",
                },
            )
            assert resp.status_code == 204
    app.dependency_overrides.clear()

    db.expire_all()
    assert db.get(CampaignRecipient, r1.id).status == "delivered"
    failed = db.get(CampaignRecipient, r2.id)
    assert failed.status == "failed"
    assert "undelivered" in failed.last_error
