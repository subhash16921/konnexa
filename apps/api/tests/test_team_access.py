"""RBAC audit batch (2026-07-16): viewer write-blocks, org team-access policy
(inbox shared/personal + unassigned-task claiming), management role floors,
and the dialler ownership / cross-tenant fixes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.crm import Contact, Task
from app.models.identity import Membership, User
from app.models.messaging import Conversation

from .conftest import ORG_HEADERS


def _role_user(db, org, role, name):
    user = User(
        email=f"{name}@{org.slug}.example",
        full_name=name,
        password_hash=hash_password("x" * 10),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=role, status="active"))
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role=role)
    return user, {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def viewer(db, org):
    return _role_user(db, org, "viewer", "viewer-ta")


@pytest.fixture()
def agent(db, org):
    return _role_user(db, org, "agent", "agent-ta")


@pytest.fixture()
def supervisor(db, org):
    return _role_user(db, org, "supervisor", "super-ta")


@pytest.fixture()
def contact(db, org):
    c = Contact(organization_id=org.id, display_name="TA Contact")
    db.add(c)
    db.commit()
    return c


@pytest.fixture()
def conversation(db, org, contact):
    conv = Conversation(
        organization_id=org.id, contact_id=contact.id, channel_type="whatsapp", status="open"
    )
    db.add(conv)
    db.commit()
    return conv


# ── Viewer is read-only everywhere ───────────────────────────────────────────


def test_viewer_cannot_write_conversations(client, viewer, conversation, contact):
    _, h = viewer
    assert (
        client.post(
            "/v1/conversations/messages",
            json={"conversation_id": str(conversation.id), "body": "hi"},
            headers=h,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/v1/conversations/{conversation.id}", json={"status": "resolved"}, headers=h
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/conversations",
            json={"contact_id": str(contact.id), "channel_type": "sms"},
            headers=h,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/conversations/{conversation.id}/notes", json={"body": "note"}, headers=h
        ).status_code
        == 403
    )


def test_viewer_cannot_write_contacts_or_tasks(client, viewer, contact):
    _, h = viewer
    assert client.post("/v1/contacts", json={"display_name": "X"}, headers=h).status_code == 403
    assert (
        client.patch(
            f"/v1/contacts/{contact.id}", json={"display_name": "Y"}, headers=h
        ).status_code
        == 403
    )
    assert client.delete(f"/v1/contacts/{contact.id}", headers=h).status_code == 403
    assert client.post("/v1/tasks", json={"title": "t"}, headers=h).status_code == 403


def test_viewer_gets_no_softphone(client, viewer):
    _, h = viewer
    # An "available" viewer would be routed live customer calls.
    assert (
        client.patch("/v1/voice/availability", json={"status": "available"}, headers=h).status_code
        == 403
    )
    assert client.get("/v1/voice/token", headers=h).status_code == 403
    assert (
        client.post("/v1/voice/calls", json={"to_number": "+911234500000"}, headers=h).status_code
        == 403
    )


def test_viewer_can_still_read(client, viewer, conversation):
    _, h = viewer
    assert client.get("/v1/conversations", headers=h).status_code == 200
    assert client.get("/v1/contacts", headers=h).status_code == 200
    assert client.get(f"/v1/conversations/{conversation.id}/messages", headers=h).status_code == 200


# ── Inbound message forgery is closed ────────────────────────────────────────


def test_agent_cannot_forge_inbound_message(client, agent, conversation):
    _, h = agent
    r = client.post(
        "/v1/conversations/messages",
        json={"conversation_id": str(conversation.id), "body": "fake", "direction": "inbound"},
        headers=h,
    )
    assert r.status_code == 422


# ── Notes carry their author ─────────────────────────────────────────────────


def test_conversation_note_is_attributed(client, agent, conversation):
    user, h = agent
    r = client.post(
        f"/v1/conversations/{conversation.id}/notes", json={"body": "context"}, headers=h
    )
    assert r.status_code == 201
    assert r.json()["author_user_id"] == str(user.id)


# ── Org setting: inbox shared (default) vs personal ──────────────────────────


def _second_conversation(db, org, assignee_id):
    c = Contact(organization_id=org.id, display_name="Other Customer")
    db.add(c)
    db.flush()
    conv = Conversation(
        organization_id=org.id,
        contact_id=c.id,
        channel_type="sms",
        status="open",
        assigned_to_user_id=assignee_id,
    )
    db.add(conv)
    db.commit()
    return conv


def test_inbox_shared_by_default_personal_when_configured(
    client, db, org, agent, supervisor, conversation
):
    agent_user, agent_h = agent
    sup_user, sup_h = supervisor
    foreign = _second_conversation(db, org, sup_user.id)  # assigned to the supervisor

    # Default (shared): agent sees both threads — Freshdesk/Front team-inbox norm.
    # (?status=open bypasses the org-wide list cache, which DB-seeded fixtures
    # never bust.)
    ids = {c["id"] for c in client.get("/v1/conversations?status=open", headers=agent_h).json()}
    assert {str(conversation.id), str(foreign.id)} <= ids

    # Owner flips the org to personal mode.
    r = client.patch(
        "/v1/organizations/me", json={"inbox_visibility": "personal"}, headers=ORG_HEADERS
    )
    assert r.status_code == 200 and r.json()["inbox_visibility"] == "personal"

    # Agent now sees unassigned + own only; the supervisor's thread is walled
    # off on EVERY surface (list, item, messages, notes, PATCH, message POST).
    ids = {c["id"] for c in client.get("/v1/conversations?status=open", headers=agent_h).json()}
    assert str(conversation.id) in ids  # unassigned stays visible
    assert str(foreign.id) not in ids
    assert client.get(f"/v1/conversations/{foreign.id}", headers=agent_h).status_code == 404
    assert (
        client.get(f"/v1/conversations/{foreign.id}/messages", headers=agent_h).status_code == 404
    )
    assert client.get(f"/v1/conversations/{foreign.id}/notes", headers=agent_h).status_code == 404
    assert (
        client.patch(
            f"/v1/conversations/{foreign.id}", json={"status": "resolved"}, headers=agent_h
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/v1/conversations/messages",
            json={"conversation_id": str(foreign.id), "body": "hi"},
            headers=agent_h,
        ).status_code
        == 404
    )

    # Supervisor keeps the org-wide inbox regardless of the setting.
    sup_ids = {c["id"] for c in client.get("/v1/conversations?status=open", headers=sup_h).json()}
    assert {str(conversation.id), str(foreign.id)} <= sup_ids


def test_mine_filter(client, db, org, agent, conversation):
    agent_user, agent_h = agent
    mine = _second_conversation(db, org, agent_user.id)

    rows = client.get("/v1/conversations?assigned_to=me", headers=agent_h).json()
    assert [c["id"] for c in rows] == [str(mine.id)]


# ── Org setting: unassigned-task pool + claim/release ────────────────────────


def _task(db, org, assignee_id=None, title="t"):
    t = Task(
        organization_id=org.id,
        title=title,
        status="open",
        assigned_to_user_id=assignee_id,
        due_at=datetime.now(UTC),
    )
    db.add(t)
    db.commit()
    return t


def test_agent_task_scope_and_claiming(client, db, org, agent, supervisor):
    agent_user, agent_h = agent
    sup_user, sup_h = supervisor
    mine = _task(db, org, agent_user.id, "mine")
    pool = _task(db, org, None, "pool")
    theirs = _task(db, org, sup_user.id, "theirs")

    titles = {t["title"] for t in client.get("/v1/tasks", headers=agent_h).json()}
    assert titles == {"mine", "pool"}  # never a colleague's task

    # Claim from the pool, then release.
    r = client.patch(
        f"/v1/tasks/{pool.id}", json={"assigned_to_user_id": str(agent_user.id)}, headers=agent_h
    )
    assert r.status_code == 200
    # Arbitrary reassignment is a supervisor action.
    r = client.patch(
        f"/v1/tasks/{pool.id}", json={"assigned_to_user_id": str(sup_user.id)}, headers=agent_h
    )
    assert r.status_code == 403
    # A colleague's task is invisible AND untouchable.
    assert client.get(f"/v1/tasks/{theirs.id}", headers=agent_h).status_code == 404
    assert (
        client.patch(f"/v1/tasks/{theirs.id}", json={"title": "x"}, headers=agent_h).status_code
        == 404
    )
    # Delete is supervisor+ even on their own task.
    assert client.delete(f"/v1/tasks/{mine.id}", headers=agent_h).status_code == 403
    assert client.delete(f"/v1/tasks/{mine.id}", headers=sup_h).status_code == 204


def test_unassigned_pool_hidden_when_org_disables_claiming(client, db, org, agent):
    agent_user, agent_h = agent
    _task(db, org, agent_user.id, "mine")
    pool = _task(db, org, None, "pool")

    r = client.patch(
        "/v1/organizations/me", json={"agents_claim_unassigned": False}, headers=ORG_HEADERS
    )
    assert r.status_code == 200 and r.json()["agents_claim_unassigned"] is False

    titles = {t["title"] for t in client.get("/v1/tasks", headers=agent_h).json()}
    assert titles == {"mine"}
    # ...and the pool task can't be claimed either.
    assert (
        client.patch(
            f"/v1/tasks/{pool.id}",
            json={"assigned_to_user_id": str(agent_user.id)},
            headers=agent_h,
        ).status_code
        == 404
    )


# ── Management floors ────────────────────────────────────────────────────────


def test_campaign_management_is_supervisor_plus(client, agent, supervisor):
    _, agent_h = agent
    _, sup_h = supervisor
    payload = {"name": "Diwali blast", "campaign_type": "sms"}
    assert client.post("/v1/campaigns", json=payload, headers=agent_h).status_code == 403
    created = client.post("/v1/campaigns", json=payload, headers=sup_h)
    assert created.status_code == 201
    cid = created.json()["id"]
    assert (
        client.patch(f"/v1/campaigns/{cid}", json={"name": "Renamed"}, headers=agent_h).status_code
        == 403
    )
    assert client.get(f"/v1/campaigns/{cid}/recipients", headers=agent_h).status_code == 403
    # Agents still read campaign list/detail (they work the queue).
    assert client.get("/v1/campaigns", headers=agent_h).status_code == 200
    assert client.get(f"/v1/campaigns/{cid}", headers=agent_h).status_code == 200


def test_template_and_tag_management_is_supervisor_plus(client, agent, supervisor):
    _, agent_h = agent
    _, sup_h = supervisor
    tpl = {"name": "Greeting", "kind": "canned", "body": "Hello {{name}}"}
    assert client.post("/v1/templates", json=tpl, headers=agent_h).status_code == 403
    created = client.post("/v1/templates", json=tpl, headers=sup_h)
    assert created.status_code == 201
    tid = created.json()["id"]
    assert (
        client.patch(f"/v1/templates/{tid}", json={"body": "pwned"}, headers=agent_h).status_code
        == 403
    )
    assert client.delete(f"/v1/templates/{tid}", headers=agent_h).status_code == 403
    # Agents still read (the inbox picker).
    assert client.get("/v1/templates", headers=agent_h).status_code == 200

    assert client.post("/v1/tags", json={"name": "hotlist"}, headers=agent_h).status_code == 403
    tag = client.post("/v1/tags", json={"name": "hotlist"}, headers=sup_h)
    assert tag.status_code == 201
    assert client.delete(f"/v1/tags/{tag.json()['id']}", headers=agent_h).status_code == 403


def test_contact_delete_is_supervisor_plus_but_edit_stays_agent(client, agent, contact):
    _, agent_h = agent
    assert (
        client.patch(
            f"/v1/contacts/{contact.id}", json={"display_name": "Renamed"}, headers=agent_h
        ).status_code
        == 200
    )
    assert client.delete(f"/v1/contacts/{contact.id}", headers=agent_h).status_code == 403


# ── Dialler: cross-tenant stats + colleague-session hijack are closed ────────


def test_campaign_stats_reject_foreign_org(client, db, agent):
    from app.models.identity import Organization
    from app.models.templates import Campaign

    other = Organization(id=uuid.uuid4(), name="Other", slug=f"o-{uuid.uuid4().hex[:6]}")
    db.add(other)
    db.flush()
    foreign = Campaign(
        organization_id=other.id, name="Foreign", campaign_type="voice", status="active"
    )
    db.add(foreign)
    db.commit()

    _, agent_h = agent
    assert (
        client.get(f"/v1/dialler/campaigns/{foreign.id}/stats", headers=agent_h).status_code == 404
    )


def test_agent_cannot_manage_colleagues_dialler_session(
    client, db, org, agent, supervisor, monkeypatch
):
    import fakeredis

    from app.core.redis import get_redis
    from app.main import app
    from app.models.dialler import CampaignSession
    from app.models.templates import Campaign

    # Session PATCH publishes agent-state to Redis — fake it (CI's api job
    # runs without a Redis service; same seam as tests/test_dialler.py).
    app.dependency_overrides[get_redis] = lambda: fakeredis.FakeRedis(decode_responses=True)

    agent_user, agent_h = agent
    sup_user, sup_h = supervisor
    campaign = Campaign(organization_id=org.id, name="Dial", campaign_type="voice", status="active")
    db.add(campaign)
    db.flush()
    session = CampaignSession(
        organization_id=org.id,
        campaign_id=campaign.id,
        agent_user_id=sup_user.id,
        status="active",
        started_at=datetime.now(UTC),
        last_active_at=datetime.now(UTC),
    )
    db.add(session)
    db.commit()

    # Was dead code (`rank < 2` with agent rank == 2): any agent could pause
    # a colleague's session. Now 403 for agents, allowed for supervisor+.
    r = client.patch(
        f"/v1/dialler/sessions/{session.id}", json={"action": "pause"}, headers=agent_h
    )
    assert r.status_code == 403
    r = client.patch(f"/v1/dialler/sessions/{session.id}", json={"action": "pause"}, headers=sup_h)
    assert r.status_code == 200


# ── P1 train: export, member slimming, reports scope ─────────────────────────


def test_contacts_export_supervisor_plus_and_audited(client, db, org, agent, supervisor, contact):
    from app.models.ops import AuditLog

    _, agent_h = agent
    _, sup_h = supervisor
    assert client.get("/v1/contacts/export", headers=agent_h).status_code == 403

    r = client.get("/v1/contacts/export", headers=sup_h)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "TA Contact" in r.text

    entry = db.scalar(select(AuditLog).where(AuditLog.action == "contacts.export"))
    assert entry is not None and entry.payload["rows"] == 1


def test_members_list_slims_for_agents(client, agent):
    _, agent_h = agent
    rows = client.get("/v1/members", headers=agent_h).json()
    assert rows, "list stays open for assignment dropdowns"
    assert all(r["email"] == "" for r in rows)
    assert all(r["billing_access"] is False for r in rows)
    # Owner keeps the full shape.
    full = client.get("/v1/members", headers=ORG_HEADERS).json()
    assert any(r["email"] for r in full)


def test_reports_summary_declares_scope(client, agent):
    _, agent_h = agent
    assert client.get("/v1/reports/summary", headers=agent_h).json()["scope"] == "personal"
    assert client.get("/v1/reports/summary", headers=ORG_HEADERS).json()["scope"] == "org"


def test_numbers_webhooks_blank_for_agents(client, agent):
    _, agent_h = agent
    body = client.get("/v1/numbers", headers=agent_h).json()
    assert body["sms_webhook"] == "" and body["voice_webhook"] == ""


# ── P1 train 2: revoked tokens, consent audit, template lock ─────────────────


def test_revoked_member_token_loses_org_reads(client, db, org, agent):
    agent_user, agent_h = agent
    # Live token works on an org-id route...
    assert client.get("/v1/campaigns", headers=agent_h).status_code == 200

    m = db.scalar(select(Membership).where(Membership.user_id == agent_user.id))
    m.status = "inactive"
    db.commit()

    # ...but dies the moment the membership is suspended — not 8 h later
    # when the JWT expires (get_organization_id re-checks per request now).
    assert client.get("/v1/campaigns", headers=agent_h).status_code == 403
    assert client.get("/v1/contacts", headers=agent_h).status_code == 403


def test_consent_flip_is_audited(client, db, org, agent, contact):
    from app.models.ops import AuditLog

    user, agent_h = agent
    r = client.patch(
        f"/v1/contacts/{contact.id}", json={"consent_status": "opted_in"}, headers=agent_h
    )
    assert r.status_code == 200

    entry = db.scalar(select(AuditLog).where(AuditLog.action == "contacts.consent_change"))
    assert entry is not None
    assert entry.actor_user_id == user.id
    assert entry.payload == {"from": "unknown", "to": "opted_in"}

    # Non-consent edits write no audit noise.
    client.patch(f"/v1/contacts/{contact.id}", json={"display_name": "Renamed"}, headers=agent_h)
    rows = db.scalars(select(AuditLog).where(AuditLog.action == "contacts.consent_change")).all()
    assert len(rows) == 1


def test_channel_delete_is_audited(client, db, org, agent, contact):
    from app.models.crm import ContactChannel
    from app.models.ops import AuditLog

    _, agent_h = agent
    ch = ContactChannel(
        organization_id=org.id,
        contact_id=contact.id,
        channel_type="voice",
        channel_value="+919812340000",
        is_primary=True,
    )
    db.add(ch)
    db.commit()

    r = client.delete(f"/v1/contacts/{contact.id}/channels/{ch.id}", headers=agent_h)
    assert r.status_code == 204
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "contacts.channel_delete"))
    assert entry is not None and entry.payload["channel_value"] == "+919812340000"


def test_template_locked_while_campaign_active(client, db, org, supervisor):
    from app.models.templates import Campaign, Template

    _, sup_h = supervisor
    template = Template(
        organization_id=org.id, name="Blast", kind="sms", body="Hi {{name}}", status="draft"
    )
    db.add(template)
    db.flush()
    campaign = Campaign(
        organization_id=org.id,
        name="Live blast",
        campaign_type="sms",
        status="active",
        template_id=template.id,
    )
    db.add(campaign)
    db.commit()

    # Mid-send edits/deletes would rewrite or pause the in-flight blast → 409.
    r = client.patch(f"/v1/templates/{template.id}", json={"body": "pwned"}, headers=sup_h)
    assert r.status_code == 409
    assert "pause" in r.json()["detail"].lower()
    assert client.delete(f"/v1/templates/{template.id}", headers=sup_h).status_code == 409

    campaign.status = "paused"
    db.commit()
    assert (
        client.patch(
            f"/v1/templates/{template.id}", json={"body": "Hello {{name}}"}, headers=sup_h
        ).status_code
        == 200
    )


def test_cache_set_discards_stale_read_after_bust():
    """The grouped-inbox e2e race: a list read that started before a write
    commits must not re-poison the cache after that write busted it."""
    import fakeredis

    from app.core.cache import cache_bust, cache_epoch, cache_get, cache_set

    r = fakeredis.FakeRedis(decode_responses=True)
    key = "cache:convos:test"

    epoch = cache_epoch(r, key)  # read starts…
    cache_bust(r, key)  # …a write lands mid-read
    cache_set(r, key, [{"id": "stale"}], epoch=epoch)  # late write-back
    assert cache_get(r, key) is None  # stale snapshot rejected

    epoch = cache_epoch(r, key)
    cache_set(r, key, [{"id": "fresh"}], epoch=epoch)  # clean read caches fine
    assert cache_get(r, key) == [{"id": "fresh"}]


# ── P2 polish: in-app password change ────────────────────────────────────────


def test_change_password_flow(client, db, org):
    from app.core.security import create_access_token, hash_password, verify_password
    from app.models.identity import Membership, User

    user = User(
        email=f"pw@{org.slug}.example",
        full_name="PW User",
        password_hash=hash_password("OldPass123!"),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role="agent", status="active"))
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role="agent")
    h = {"Authorization": f"Bearer {token}"}

    # Wrong current password → 400, nothing changes.
    assert (
        client.post(
            "/v1/auth/change-password",
            json={"current_password": "nope", "new_password": "BrandNew456!"},
            headers=h,
        ).status_code
        == 400
    )
    # Same as current → 400.
    assert (
        client.post(
            "/v1/auth/change-password",
            json={"current_password": "OldPass123!", "new_password": "OldPass123!"},
            headers=h,
        ).status_code
        == 400
    )
    # Correct current → 204 and the hash actually changes.
    assert (
        client.post(
            "/v1/auth/change-password",
            json={"current_password": "OldPass123!", "new_password": "BrandNew456!"},
            headers=h,
        ).status_code
        == 204
    )
    db.refresh(user)
    assert verify_password("BrandNew456!", user.password_hash)


def test_change_password_requires_auth(client):
    assert (
        client.post(
            "/v1/auth/change-password",
            json={"current_password": "x", "new_password": "BrandNew456!"},
        ).status_code
        in (401, 403)
    )
