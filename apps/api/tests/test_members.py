"""Tests for member management: single patch, bulk deactivate, and bulk CSV invite."""

from __future__ import annotations

OWNER = {
    "org_name": "Acme Corp",
    "org_slug": "acme-corp",
    "full_name": "Alice Owner",
    "email": "alice@acme.com",
    "password": "str0ng-test-pw",
}


# ── helpers ────────────────────────────────────────────────────────────────────


def _register(client, payload=OWNER, seats=50):
    """Register an org and lift it off the self-serve trial seat limit (2).

    Member tests need room to invite; in production staff raise seat_limit
    after a sale (Story 1.3), so the DB bump here mirrors the real flow.
    """
    r = client.post("/v1/auth/register", json=payload)
    assert r.status_code == 201, r.text
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models.identity import Organization

    with SessionLocal() as s:
        org = s.scalar(select(Organization).where(Organization.slug == payload["org_slug"]))
        org.seat_limit = seats
        s.commit()
    return r.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _create_invite(client, token, email, role="agent"):
    r = client.post(
        "/v1/invites",
        json={"email": email, "role": role},
        headers=_auth(token),
    )
    assert r.status_code == 201, r.text
    return r.json()["token"]


def _accept_invite(client, invite_token, full_name, password="str0ng-test-pw"):
    r = client.post(
        "/v1/auth/accept-invite",
        json={"token": invite_token, "full_name": full_name, "password": password},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _member_id(client, token, email):
    """Return the membership id for a given user email."""
    members = client.get("/v1/members", headers=_auth(token)).json()
    return next(m["id"] for m in members if m["email"] == email)


# ── single PATCH /members/{id} ─────────────────────────────────────────────────


class TestPatchMember:
    def test_owner_can_deactivate_agent(self, client):
        owner_token = _register(client)
        invite_token = _create_invite(client, owner_token, "bob@acme.com")
        _accept_invite(client, invite_token, "Bob Agent")

        mid = _member_id(client, owner_token, "bob@acme.com")
        r = client.patch(
            f"/v1/members/{mid}",
            json={"status": "inactive"},
            headers=_auth(owner_token),
        )
        assert r.status_code == 200
        assert r.json()["status"] == "inactive"

    def test_owner_can_reactivate(self, client):
        owner_token = _register(client)
        invite_token = _create_invite(client, owner_token, "bob@acme.com")
        _accept_invite(client, invite_token, "Bob Agent")
        mid = _member_id(client, owner_token, "bob@acme.com")

        client.patch(f"/v1/members/{mid}", json={"status": "inactive"}, headers=_auth(owner_token))
        r = client.patch(
            f"/v1/members/{mid}",
            json={"status": "active"},
            headers=_auth(owner_token),
        )
        assert r.status_code == 200
        assert r.json()["status"] == "active"

    def test_agent_cannot_patch_members(self, client):
        owner_token = _register(client)
        invite_token = _create_invite(client, owner_token, "bob@acme.com")
        agent_token = _accept_invite(client, invite_token, "Bob Agent")

        invite_token2 = _create_invite(client, owner_token, "carol@acme.com")
        _accept_invite(client, invite_token2, "Carol Agent")
        mid = _member_id(client, owner_token, "carol@acme.com")

        r = client.patch(
            f"/v1/members/{mid}",
            json={"status": "inactive"},
            headers=_auth(agent_token),
        )
        assert r.status_code == 403

    def test_cannot_change_sole_owner_role(self, client):
        owner_token = _register(client)
        owner_mid = _member_id(client, owner_token, OWNER["email"])
        r = client.patch(
            f"/v1/members/{owner_mid}",
            json={"role": "agent"},
            headers=_auth(owner_token),
        )
        assert r.status_code == 400

    def test_cross_org_member_not_found(self, client):
        owner_token = _register(client)

        other = {
            **OWNER,
            "org_name": "Other Co",
            "org_slug": "other-co",
            "email": "other@other.com",
        }
        other_token = _register(client, other)
        invite_token = _create_invite(client, other_token, "victim@other.com")
        _accept_invite(client, invite_token, "Victim")
        victim_mid = _member_id(client, other_token, "victim@other.com")

        r = client.patch(
            f"/v1/members/{victim_mid}",
            json={"status": "inactive"},
            headers=_auth(owner_token),
        )
        assert r.status_code == 404


# ── POST /members/bulk-deactivate ─────────────────────────────────────────────


class TestBulkDeactivate:
    def _setup_two_agents(self, client, owner_token):
        t1 = _create_invite(client, owner_token, "agent1@acme.com")
        t2 = _create_invite(client, owner_token, "agent2@acme.com")
        _accept_invite(client, t1, "Agent One")
        _accept_invite(client, t2, "Agent Two")
        mid1 = _member_id(client, owner_token, "agent1@acme.com")
        mid2 = _member_id(client, owner_token, "agent2@acme.com")
        return mid1, mid2

    def test_deactivates_multiple_members(self, client):
        owner_token = _register(client)
        mid1, mid2 = self._setup_two_agents(client, owner_token)

        r = client.post(
            "/v1/members/bulk-deactivate",
            json={"member_ids": [mid1, mid2]},
            headers=_auth(owner_token),
        )
        assert r.status_code == 200
        assert r.json()["deactivated"] == 2

        members = client.get("/v1/members", headers=_auth(owner_token)).json()
        statuses = {m["email"]: m["status"] for m in members}
        assert statuses["agent1@acme.com"] == "inactive"
        assert statuses["agent2@acme.com"] == "inactive"

    def test_skips_owner(self, client):
        owner_token = _register(client)
        owner_mid = _member_id(client, owner_token, OWNER["email"])

        r = client.post(
            "/v1/members/bulk-deactivate",
            json={"member_ids": [owner_mid]},
            headers=_auth(owner_token),
        )
        assert r.status_code == 200
        assert r.json()["deactivated"] == 0

        members = client.get("/v1/members", headers=_auth(owner_token)).json()
        owner = next(m for m in members if m["email"] == OWNER["email"])
        assert owner["status"] == "active"

    def test_agent_forbidden(self, client):
        owner_token = _register(client)
        mid1, mid2 = self._setup_two_agents(client, owner_token)
        agent1_token = client.post(
            "/v1/auth/login",
            json={"email": "agent1@acme.com", "password": "str0ng-test-pw"},
        ).json()["access_token"]

        r = client.post(
            "/v1/members/bulk-deactivate",
            json={"member_ids": [mid2]},
            headers=_auth(agent1_token),
        )
        assert r.status_code == 403

    def test_ignores_cross_org_ids(self, client):
        owner_token = _register(client)

        other = {
            **OWNER,
            "org_name": "Other Co",
            "org_slug": "other-co",
            "email": "other@other.com",
        }
        other_token = _register(client, other)
        invite_token = _create_invite(client, other_token, "victim@other.com")
        _accept_invite(client, invite_token, "Victim")
        victim_mid = _member_id(client, other_token, "victim@other.com")

        r = client.post(
            "/v1/members/bulk-deactivate",
            json={"member_ids": [victim_mid]},
            headers=_auth(owner_token),
        )
        assert r.status_code == 200
        assert r.json()["deactivated"] == 0  # silently skipped — wrong org


# ── POST /invites/bulk ────────────────────────────────────────────────────────


class TestBulkInvite:
    def test_invites_multiple_members(self, client):
        owner_token = _register(client)
        rows = [
            {"email": "bob@acme.com", "full_name": "Bob", "role": "agent"},
            {"email": "carol@acme.com", "full_name": "Carol", "role": "supervisor"},
        ]
        r = client.post("/v1/invites/bulk", json=rows, headers=_auth(owner_token))
        assert r.status_code == 201
        data = r.json()
        assert len(data["invited"]) == 2
        assert len(data["failed"]) == 0
        assert all(i["success"] for i in data["invited"])
        assert all(i["token"] for i in data["invited"])

    def test_seat_limit_stops_excess_rows(self, client, db):
        """Org has seat_limit=3 (default 5, override to 3). Owner fills 1 seat.
        Bulk import of 4 rows → 2 invited, 2 fail."""
        from sqlalchemy import select as sa_select  # noqa: PLC0415

        from app.models.identity import Organization  # noqa: PLC0415

        owner_token = _register(client)
        org = db.scalar(sa_select(Organization).where(Organization.slug == OWNER["org_slug"]))
        org.seat_limit = 3
        db.commit()

        rows = [
            {"email": f"user{i}@acme.com", "full_name": f"User {i}", "role": "agent"}
            for i in range(4)
        ]
        r = client.post("/v1/invites/bulk", json=rows, headers=_auth(owner_token))
        assert r.status_code == 201
        data = r.json()
        assert len(data["invited"]) == 2  # 1 owner + 2 invites = 3 seats used
        assert len(data["failed"]) == 2
        assert all("Seat limit" in f["error"] for f in data["failed"])

    def test_duplicate_invite_fails(self, client):
        owner_token = _register(client)
        rows = [
            {"email": "bob@acme.com", "full_name": "Bob", "role": "agent"},
            {"email": "bob@acme.com", "full_name": "Bob Duplicate", "role": "agent"},
        ]
        r = client.post("/v1/invites/bulk", json=rows, headers=_auth(owner_token))
        assert r.status_code == 201
        data = r.json()
        assert len(data["invited"]) == 1
        assert len(data["failed"]) == 1
        assert "already exists" in data["failed"][0]["error"]

    def test_role_escalation_blocked(self, client):
        """Admin inviting another admin via bulk should fail (equal rank)."""
        owner_token = _register(client)
        admin_invite = _create_invite(client, owner_token, "admin@acme.com", role="admin")
        admin_token = _accept_invite(client, admin_invite, "Admin User")

        rows = [{"email": "newadmin@acme.com", "full_name": "New Admin", "role": "admin"}]
        r = client.post("/v1/invites/bulk", json=rows, headers=_auth(admin_token))
        assert r.status_code == 201
        data = r.json()
        assert len(data["failed"]) == 1
        assert "role" in data["failed"][0]["error"].lower()

    def test_agent_cannot_bulk_invite(self, client):
        owner_token = _register(client)
        invite_token = _create_invite(client, owner_token, "bob@acme.com")
        agent_token = _accept_invite(client, invite_token, "Bob Agent")

        rows = [{"email": "carol@acme.com", "full_name": "Carol", "role": "agent"}]
        r = client.post("/v1/invites/bulk", json=rows, headers=_auth(agent_token))
        assert r.status_code == 403

    def test_empty_body_rejected(self, client):
        owner_token = _register(client)
        r = client.post("/v1/invites/bulk", json=[], headers=_auth(owner_token))
        assert r.status_code == 422


# ── seat count only counts active members ──────────────────────────────────────


class TestActiveSeatsCount:
    def test_deactivated_member_frees_seat(self, client, db):
        """Deactivating a member should allow a new invite to succeed even at seat limit."""
        from sqlalchemy import select as sa_select  # noqa: PLC0415

        from app.models.identity import Organization  # noqa: PLC0415

        owner_token = _register(client)
        org = db.scalar(sa_select(Organization).where(Organization.slug == OWNER["org_slug"]))
        org.seat_limit = 2
        db.commit()

        # Fill the one remaining seat
        invite_token = _create_invite(client, owner_token, "bob@acme.com")
        _accept_invite(client, invite_token, "Bob Agent")

        # Seat limit hit — single invite should fail
        r = client.post(
            "/v1/invites",
            json={"email": "carol@acme.com", "role": "agent"},
            headers=_auth(owner_token),
        )
        assert r.status_code == 422

        # Deactivate Bob → seat freed
        mid = _member_id(client, owner_token, "bob@acme.com")
        client.patch(f"/v1/members/{mid}", json={"status": "inactive"}, headers=_auth(owner_token))

        # Now Carol's invite should succeed
        r = client.post(
            "/v1/invites",
            json={"email": "carol@acme.com", "role": "agent"},
            headers=_auth(owner_token),
        )
        assert r.status_code == 201


def test_invite_tokens_stored_hashed(client, db):
    """The raw invite token appears only in the creation response — at rest only
    the sha256 hash is stored, and list endpoints never expose a usable token."""
    from sqlalchemy import select

    from app.models.identity import Invite

    owner_token = _register(client)
    raw = _create_invite(client, owner_token, "hashcheck@example.com")

    invite = db.scalar(select(Invite).where(Invite.email == "hashcheck@example.com"))
    assert invite.token_hash != raw
    assert len(invite.token_hash) == 64

    listed = client.get("/v1/invites", headers=_auth(owner_token)).json()
    assert all(i["token"] is None for i in listed)

    # The raw token still accepts (lookup by hash)
    _accept_invite(client, raw, "Hash Check")
