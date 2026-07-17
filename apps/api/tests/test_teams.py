"""Teams: CRUD + role gating, member assignment, and team-scoped supervisor
visibility across call surfaces (list, detail via can_view_call, reports)."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.calls import Call
from app.models.identity import Membership, Team, User
from app.services.call_visibility import calls_scope_clause, can_view_call, team_user_ids

from .conftest import ORG_HEADERS


def _member(db, org, role, name, team_id=None):
    u = User(
        email=f"{name}@{org.slug}.example", full_name=name, password_hash=hash_password("x" * 10)
    )
    db.add(u)
    db.flush()
    m = Membership(
        organization_id=org.id, user_id=u.id, role=role, status="active", team_id=team_id
    )
    db.add(m)
    db.commit()
    token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
    return u, m, {"Authorization": f"Bearer {token}"}


def _team(db, org, name="Sales North"):
    t = Team(organization_id=org.id, name=name)
    db.add(t)
    db.commit()
    return t


def _call(db, org, agent_user_id=None, status="completed"):
    c = Call(
        organization_id=org.id,
        direction="inbound",
        call_type="pstn",
        status=status,
        agent_user_id=agent_user_id,
    )
    db.add(c)
    db.commit()
    return c


# ── CRUD ─────────────────────────────────────────────────────────────────────


def test_team_crud_and_role_gate(client, db, org):
    _u, _m, agent_h = _member(db, org, "agent", "t-agent")
    assert client.post("/v1/teams", json={"name": "X"}, headers=agent_h).status_code == 403

    r = client.post("/v1/teams", json={"name": "Sales North"}, headers=ORG_HEADERS)
    assert r.status_code == 201
    team_id = r.json()["id"]
    # dup (case-insensitive)
    assert (
        client.post("/v1/teams", json={"name": "sales north"}, headers=ORG_HEADERS).status_code
        == 409
    )
    # list readable by any member
    listed = client.get("/v1/teams", headers=agent_h)
    assert listed.status_code == 200 and listed.json()[0]["name"] == "Sales North"
    # rename
    r = client.patch(f"/v1/teams/{team_id}", json={"name": "Renewals"}, headers=ORG_HEADERS)
    assert r.json()["name"] == "Renewals"
    # delete
    assert client.delete(f"/v1/teams/{team_id}", headers=ORG_HEADERS).status_code == 204
    assert client.get("/v1/teams", headers=ORG_HEADERS).json() == []


def test_assign_member_to_team(client, db, org):
    team = _team(db, org)
    _u, m, _h = _member(db, org, "agent", "assignee")
    r = client.patch(f"/v1/members/{m.id}", json={"team_id": str(team.id)}, headers=ORG_HEADERS)
    assert r.status_code == 200 and r.json()["team_id"] == str(team.id)
    # foreign team id → 404, not attached
    assert (
        client.patch(
            f"/v1/members/{m.id}", json={"team_id": str(uuid.uuid4())}, headers=ORG_HEADERS
        ).status_code
        == 404
    )
    # explicit null detaches
    r = client.patch(f"/v1/members/{m.id}", json={"team_id": None}, headers=ORG_HEADERS)
    assert r.status_code == 200 and r.json()["team_id"] is None


# ── Visibility core ──────────────────────────────────────────────────────────


def test_team_user_ids_only_limits_teamed_supervisors(db, org):
    team = _team(db, org)
    _u1, sup_teamed, _ = _member(db, org, "supervisor", "sup-t", team_id=team.id)
    _u2, sup_free, _ = _member(db, org, "supervisor", "sup-f")
    _u3, admin_teamed, _ = _member(db, org, "admin", "adm-t", team_id=team.id)
    # The whole team is visible — including the teamed admin's calls.
    assert team_user_ids(db, sup_teamed) == {_u1.id, _u3.id}
    assert team_user_ids(db, sup_free) is None  # no team → org-wide
    assert team_user_ids(db, admin_teamed) is None  # admins never limited


def test_team_supervisor_call_list_and_detail_scoped(client, db, org):
    team = _team(db, org)
    sup_user, sup_m, sup_h = _member(db, org, "supervisor", "scoped-sup", team_id=team.id)
    mate_user, _mm, _ = _member(db, org, "agent", "teammate", team_id=team.id)
    outsider_user, _om, _ = _member(db, org, "agent", "outsider")

    c_team = _call(db, org, agent_user_id=mate_user.id)
    c_out = _call(db, org, agent_user_id=outsider_user.id)
    c_unattr = _call(db, org, agent_user_id=None)

    ids = {c["id"] for c in client.get("/v1/calls", headers=sup_h).json()}
    assert str(c_team.id) in ids and str(c_unattr.id) in ids
    assert str(c_out.id) not in ids

    # detail by direct object reference must match the list
    assert can_view_call(db, c_team, sup_user, sup_m) is True
    assert can_view_call(db, c_unattr, sup_user, sup_m) is True
    assert can_view_call(db, c_out, sup_user, sup_m) is False

    # an un-teamed supervisor still sees everything
    _su, _sm, free_h = _member(db, org, "supervisor", "free-sup")
    free_ids = {c["id"] for c in client.get("/v1/calls", headers=free_h).json()}
    assert {str(c_team.id), str(c_out.id), str(c_unattr.id)} <= free_ids


def test_scope_clause_is_none_for_org_wide(db, org):
    _u, m, _h = _member(db, org, "admin", "wide-admin")
    assert calls_scope_clause(db, _u, m) is None


def test_team_delete_restores_org_wide(client, db, org):
    team = _team(db, org)
    _u, sup_m, sup_h = _member(db, org, "supervisor", "detach-sup", team_id=team.id)
    _ou, _om, _ = _member(db, org, "agent", "other-agent")
    c_other = _call(db, org, agent_user_id=_ou.id)

    ids = {c["id"] for c in client.get("/v1/calls", headers=sup_h).json()}
    assert str(c_other.id) not in ids

    assert client.delete(f"/v1/teams/{team.id}", headers=ORG_HEADERS).status_code == 204
    db.expire_all()
    ids = {c["id"] for c in client.get("/v1/calls", headers=sup_h).json()}
    assert str(c_other.id) in ids  # SET NULL detached → org-wide again


# ── Reports ──────────────────────────────────────────────────────────────────


def test_agent_report_team_scoped_and_filterable(client, db, org):
    team = _team(db, org)
    _su, _sm, sup_h = _member(db, org, "supervisor", "rep-sup", team_id=team.id)
    mate_user, _mm, _ = _member(db, org, "agent", "rep-mate", team_id=team.id)
    out_user, _om, _ = _member(db, org, "agent", "rep-out")
    _call(db, org, agent_user_id=mate_user.id)
    _call(db, org, agent_user_id=out_user.id)

    rows = client.get("/v1/reports/agents", headers=sup_h).json()
    names = {r["full_name"] for r in rows}
    assert "rep-mate" in names and "rep-out" not in names

    # org-wide viewer narrows with ?team_id=
    rows = client.get(f"/v1/reports/agents?team_id={team.id}", headers=ORG_HEADERS).json()
    names = {r["full_name"] for r in rows}
    assert "rep-mate" in names and "rep-out" not in names


def test_summary_scope_label_for_team_supervisor(client, db, org):
    team = _team(db, org)
    _su, _sm, sup_h = _member(db, org, "supervisor", "sum-sup", team_id=team.id)
    body = client.get("/v1/reports/summary", headers=sup_h).json()
    assert body["scope"] == "team"
    body = client.get("/v1/reports/summary", headers=ORG_HEADERS).json()
    assert body["scope"] == "org"


def test_cross_org_team_isolation(client, db, org):
    """A team in another org is invisible: list, rename, delete, assignment."""
    from app.models.identity import Organization

    other = Organization(name="Other Teams", slug="other-teams")
    db.add(other)
    db.flush()
    foreign = Team(organization_id=other.id, name="Foreign")
    db.add(foreign)
    db.commit()

    assert all(t["name"] != "Foreign" for t in client.get("/v1/teams", headers=ORG_HEADERS).json())
    assert (
        client.patch(
            f"/v1/teams/{foreign.id}", json={"name": "Stolen"}, headers=ORG_HEADERS
        ).status_code
        == 404
    )
    assert client.delete(f"/v1/teams/{foreign.id}", headers=ORG_HEADERS).status_code == 404
    _u, m, _h = _member(db, org, "agent", "iso-agent")
    assert (
        client.patch(
            f"/v1/members/{m.id}", json={"team_id": str(foreign.id)}, headers=ORG_HEADERS
        ).status_code
        == 404
    )
    # the foreign team is untouched
    assert db.scalar(select(Team).where(Team.id == foreign.id)).name == "Foreign"
