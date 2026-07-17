"""Skills-based inbound routing: skill assignment API (role-gated), the org
skill catalogue, per-number required-skill config, and the routing algorithm
in services/call_routing.pick_inbound_agent."""

from __future__ import annotations

from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.identity import Membership, MemberSkill, User
from app.models.messaging import ChannelAccount
from app.services.call_routing import pick_inbound_agent

from .conftest import ORG_HEADERS


def _agent(db, org, name, available=True, role="agent"):
    u = User(
        email=f"{name}@{org.slug}.example", full_name=name, password_hash=hash_password("x" * 10)
    )
    db.add(u)
    db.flush()
    m = Membership(
        organization_id=org.id,
        user_id=u.id,
        role=role,
        status="active",
        availability_status="available" if available else "offline",
    )
    db.add(m)
    db.commit()
    token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
    return m, {"Authorization": f"Bearer {token}"}


def _add_skill(db, org, membership, skill):
    db.add(MemberSkill(organization_id=org.id, membership_id=membership.id, skill=skill))
    db.commit()


# ── Skill assignment API ─────────────────────────────────────────────────────


def test_set_and_get_member_skills(client, db, org):
    m, _ = _agent(db, org, "sam")
    r = client.put(
        f"/v1/members/{m.id}/skills",
        json={"skills": ["Spanish", "billing", "spanish"]},  # dup + case
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    assert sorted(r.json()) == ["billing", "spanish"]  # normalised + deduped
    got = client.get(f"/v1/members/{m.id}/skills", headers=ORG_HEADERS)
    assert sorted(got.json()) == ["billing", "spanish"]


def test_set_skills_replaces_existing(client, db, org):
    m, _ = _agent(db, org, "rita")
    _add_skill(db, org, m, "voice")
    r = client.put(
        f"/v1/members/{m.id}/skills", json={"skills": ["enterprise"]}, headers=ORG_HEADERS
    )
    assert r.status_code == 200 and r.json() == ["enterprise"]
    assert db.scalars(select(MemberSkill.skill).where(MemberSkill.membership_id == m.id)).all() == [
        "enterprise"
    ]


def test_skills_write_requires_supervisor(client, db, org):
    m, agent_h = _agent(db, org, "junior")
    assert (
        client.put(
            f"/v1/members/{m.id}/skills", json={"skills": ["x"]}, headers=agent_h
        ).status_code
        == 403
    )
    sup, sup_h = _agent(db, org, "lead", role="supervisor")
    assert (
        client.put(f"/v1/members/{m.id}/skills", json={"skills": ["x"]}, headers=sup_h).status_code
        == 200
    )


def test_invalid_skill_rejected(client, db, org):
    m, _ = _agent(db, org, "bad")
    r = client.put(
        f"/v1/members/{m.id}/skills", json={"skills": ["no/slashes!"]}, headers=ORG_HEADERS
    )
    assert r.status_code == 422


def test_org_skill_catalogue(client, db, org):
    a, _ = _agent(db, org, "a")
    b, _ = _agent(db, org, "b")
    _add_skill(db, org, a, "spanish")
    _add_skill(db, org, b, "spanish")
    _add_skill(db, org, b, "billing")
    r = client.get("/v1/members/skills", headers=ORG_HEADERS)
    assert r.json() == ["billing", "spanish"]  # distinct + sorted


# ── Per-number required skill ────────────────────────────────────────────────


def test_set_required_skill_on_number(client, db, org):
    acct = ChannelAccount(
        organization_id=org.id,
        channel_type="voice",
        provider="twilio",
        provider_account_id="+16165551234",
        status="active",
    )
    db.add(acct)
    db.commit()
    r = client.patch(
        f"/v1/numbers/accounts/{acct.id}/skill",
        json={"required_skill": "Spanish"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200 and r.json()["required_skill"] == "spanish"
    # clearing
    r = client.patch(
        f"/v1/numbers/accounts/{acct.id}/skill", json={"required_skill": None}, headers=ORG_HEADERS
    )
    assert r.json()["required_skill"] is None


# ── Routing algorithm ────────────────────────────────────────────────────────


def test_routing_prefers_skilled_agent(db, org):
    _plain, _ = _agent(db, org, "plain")
    skilled, _ = _agent(db, org, "skilled")
    _add_skill(db, org, skilled, "spanish")
    picked = pick_inbound_agent(db, org.id, required_skill="spanish")
    assert picked is not None and picked.id == skilled.id


def test_routing_falls_back_when_no_skilled_available(db, org):
    plain, _ = _agent(db, org, "onlyplain")
    skilled, _ = _agent(db, org, "busyskilled", available=False)
    _add_skill(db, org, skilled, "spanish")
    # Skilled agent exists but is offline → route to the available plain agent
    # rather than dropping the call.
    picked = pick_inbound_agent(db, org.id, required_skill="spanish")
    assert picked is not None and picked.id == plain.id


def test_routing_ignores_unknown_skill(db, org):
    a, _ = _agent(db, org, "someone")
    # No agent has "mandarin" → skill can't bias; still routes to an available agent.
    picked = pick_inbound_agent(db, org.id, required_skill="mandarin")
    assert picked is not None and picked.id == a.id
