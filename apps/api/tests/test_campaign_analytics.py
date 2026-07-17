"""Per-campaign analytics: recipient funnel, reply rate, voice connect stats
and disposition breakdown, plus the supervisor+ role gate."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.security import create_access_token, hash_password
from app.models.calls import Call
from app.models.crm import Contact
from app.models.dialler import CampaignCall, CampaignSession
from app.models.identity import Membership, User
from app.models.messaging import Conversation, Message
from app.models.templates import Campaign, CampaignRecipient

from .conftest import ORG_HEADERS, TEST_ORG_ID


def _campaign(db, *, sent=True):
    c = Campaign(
        organization_id=TEST_ORG_ID,
        name="Q3 blast",
        status="completed",
        sent_at=datetime.now(UTC) - timedelta(hours=2) if sent else None,
    )
    db.add(c)
    db.commit()
    return c


def _contact(db, name):
    c = Contact(organization_id=TEST_ORG_ID, display_name=name)
    db.add(c)
    db.commit()
    return c


def _recipient(db, campaign, contact, status):
    r = CampaignRecipient(
        organization_id=TEST_ORG_ID,
        campaign_id=campaign.id,
        contact_id=contact.id,
        status=status,
    )
    db.add(r)
    db.commit()
    return r


def _inbound_msg(db, contact, when):
    conv = Conversation(organization_id=TEST_ORG_ID, contact_id=contact.id, channel_type="whatsapp")
    db.add(conv)
    db.flush()
    db.add(
        Message(
            organization_id=TEST_ORG_ID,
            conversation_id=conv.id,
            contact_id=contact.id,
            direction="inbound",
            channel_type="whatsapp",
            body="hi",
            created_at=when,
        )
    )
    db.commit()


def test_recipient_funnel_and_reply_rate(client, db, org):
    camp = _campaign(db)
    replier = _contact(db, "Replier")
    quiet = _contact(db, "Quiet")
    _recipient(db, camp, replier, "delivered")
    _recipient(db, camp, quiet, "sent")
    _recipient(db, camp, _contact(db, "Bounced"), "failed")
    # inbound message after send → a reply from `replier` only
    _inbound_msg(db, replier, datetime.now(UTC) - timedelta(minutes=30))

    r = client.get(f"/v1/campaigns/{camp.id}/analytics", headers=ORG_HEADERS)
    assert r.status_code == 200
    body = r.json()
    assert body["total_recipients"] == 3
    assert body["delivered"] == 1 and body["sent"] == 1 and body["failed"] == 1
    assert body["replies"] == 1
    # reached = sent + delivered = 2 → 1/2
    assert body["reply_rate"] == 0.5


def test_reply_ignores_pre_send_inbound(client, db, org):
    camp = _campaign(db)
    contact = _contact(db, "Early")
    _recipient(db, camp, contact, "delivered")
    # inbound BEFORE the campaign went out must not count as a reply
    _inbound_msg(db, contact, camp.sent_at - timedelta(hours=1))
    body = client.get(f"/v1/campaigns/{camp.id}/analytics", headers=ORG_HEADERS).json()
    assert body["replies"] == 0
    assert body["reply_rate"] == 0.0


def test_voice_connect_and_dispositions(client, db, org):
    camp = _campaign(db)
    contact = _contact(db, "Callee")
    rcpt = _recipient(db, camp, contact, "sent")
    session = CampaignSession(
        organization_id=TEST_ORG_ID,
        campaign_id=camp.id,
        agent_user_id=_seed_agent(db).id,
        started_at=datetime.now(UTC),
        last_active_at=datetime.now(UTC),
    )
    db.add(session)
    db.flush()
    done = Call(
        organization_id=TEST_ORG_ID,
        direction="outbound",
        call_type="pstn",
        status="completed",
        duration_seconds=90,
    )
    missed = Call(
        organization_id=TEST_ORG_ID,
        direction="outbound",
        call_type="pstn",
        status="no-answer",
    )
    db.add_all([done, missed])
    db.flush()
    db.add_all(
        [
            CampaignCall(
                organization_id=TEST_ORG_ID,
                campaign_id=camp.id,
                session_id=session.id,
                campaign_recipient_id=rcpt.id,
                call_id=done.id,
                disposition_code="interested",
            ),
            CampaignCall(
                organization_id=TEST_ORG_ID,
                campaign_id=camp.id,
                session_id=session.id,
                campaign_recipient_id=rcpt.id,
                call_id=missed.id,
                disposition_code="no_answer",
            ),
        ]
    )
    db.commit()

    body = client.get(f"/v1/campaigns/{camp.id}/analytics", headers=ORG_HEADERS).json()
    assert body["calls_attempted"] == 2
    assert body["calls_connected"] == 1
    assert body["connect_rate"] == 0.5
    assert body["total_talk_seconds"] == 90
    codes = {d["code"]: d["count"] for d in body["dispositions"]}
    assert codes == {"interested": 1, "no_answer": 1}


def test_analytics_requires_supervisor(client, db, org):
    camp = _campaign(db)
    agent = _seed_agent(db, role="agent")
    token = create_access_token(user_id=str(agent.id), org_id=str(TEST_ORG_ID), role="agent")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(f"/v1/campaigns/{camp.id}/analytics", headers=headers).status_code == 403


def test_analytics_404_for_missing(client, db, org):
    import uuid

    assert (
        client.get(f"/v1/campaigns/{uuid.uuid4()}/analytics", headers=ORG_HEADERS).status_code
        == 404
    )


def _seed_agent(db, role="agent"):
    u = User(
        email=f"ca-{role}-{id(db)}@t.example",
        full_name="CA Agent",
        password_hash=hash_password("x" * 10),
    )
    db.add(u)
    db.flush()
    db.add(Membership(organization_id=TEST_ORG_ID, user_id=u.id, role=role, status="active"))
    db.commit()
    return u
