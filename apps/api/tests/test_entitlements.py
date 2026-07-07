"""Entitlement storage and the single check function (Story 1.1).

Covers: org_entitlements storage defaults on both org-creation paths, the
check_entitlement() cache/DB/fail-closed contract, trial grants, and
invalidation. Enforcement at action boundaries is Story 1.2.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import fakeredis
import pytest
from sqlalchemy import select

from app.core.security import create_platform_token, hash_platform_password
from app.models.entitlements import OrgEntitlement
from app.models.identity import Organization, PlatformUser
from app.services import entitlements as ent
from app.services.entitlements import (
    SERVICES,
    check_entitlement,
    grant_trial_entitlements,
    invalidate_entitlements,
)

TRIAL_SERVICES = {"whatsapp:inbound", "whatsapp:outbound", "voice:outbound"}


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    """Route the entitlement service at an in-memory Redis for every test."""
    r = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(ent, "get_redis", lambda: r)
    return r


@pytest.fixture
def plain_org(db):
    """An org with no grants — the shared `org` fixture is fully granted (Story 1.2)."""
    o = Organization(name="Plain Org", slug="plain-org")
    db.add(o)
    db.commit()
    return o


class _ExplodingDB:
    """Sentinel session — any attribute access means an unwanted DB hit."""

    def __getattr__(self, name):  # pragma: no cover - failure path
        raise AssertionError(f"unexpected DB access: {name}")


# ── Storage defaults on creation paths (AC-2, AC-3) ─────────────────────────


def test_register_grants_trial_entitlements_and_forces_seat_limit(client, db):
    resp = client.post(
        "/v1/auth/register",
        json={
            "org_name": "Trial Org",
            "org_slug": "trial-org",
            "full_name": "Owner One",
            "email": "owner@trial.example",
            "password": "a-strong-password",
            "seat_limit": 50,
        },
    )
    assert resp.status_code == 201, resp.text
    org = db.scalar(select(Organization).where(Organization.slug == "trial-org"))
    assert org.seat_limit == 2  # payload value ignored on self-serve

    rows = db.scalars(select(OrgEntitlement).where(OrgEntitlement.organization_id == org.id)).all()
    assert {r.service for r in rows} == TRIAL_SERVICES
    for r in rows:
        assert r.granted is True
        remaining = r.expires_at - datetime.now(UTC)
        assert timedelta(days=13) < remaining <= timedelta(days=14)


def test_console_created_org_has_no_entitlements(client, db):
    admin = PlatformUser(
        email="admin@konnexa.example",
        full_name="Admin",
        password_hash=hash_platform_password("admin-password-123"),
        platform_role="platform_admin",
    )
    db.add(admin)
    db.commit()
    token = create_platform_token(
        user_id=str(admin.id), role=admin.platform_role, email=admin.email
    )
    resp = client.post(
        "/internal/platform/orgs",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "org_name": "Console Org",
            "org_slug": "console-org",
            "owner_full_name": "Console Owner",
            "owner_email": "owner@console.example",
        },
    )
    assert resp.status_code == 201, resp.text
    org = db.scalar(select(Organization).where(Organization.slug == "console-org"))
    rows = db.scalars(select(OrgEntitlement).where(OrgEntitlement.organization_id == org.id)).all()
    assert rows == []  # absence = deny; staff grants explicitly (Story 1.3)


# ── check_entitlement contract (AC-4) ───────────────────────────────────────


def test_unknown_service_raises_value_error(db, org):
    with pytest.raises(ValueError):
        check_entitlement(db, org.id, "email:outbound")


def test_cache_hit_serves_without_db_read(fake_redis, org):
    fake_redis.set(f"ent:{org.id}", json.dumps({"sms:outbound": True}))
    assert check_entitlement(_ExplodingDB(), org.id, "sms:outbound") is True
    assert check_entitlement(_ExplodingDB(), org.id, "voice:outbound") is False


def test_db_fallback_computes_and_caches(db, plain_org, fake_redis):
    db.add(OrgEntitlement(organization_id=plain_org.id, service="sms:outbound", granted=True))
    db.commit()
    assert check_entitlement(db, plain_org.id, "sms:outbound") is True
    assert check_entitlement(db, plain_org.id, "whatsapp:inbound") is False
    cached = json.loads(fake_redis.get(f"ent:{plain_org.id}"))
    assert cached["sms:outbound"] is True
    assert fake_redis.ttl(f"ent:{plain_org.id}") > 0


def test_expired_grant_is_not_granted(db, plain_org):
    db.add(
        OrgEntitlement(
            organization_id=plain_org.id,
            service="voice:outbound",
            granted=True,
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
    )
    db.commit()
    assert check_entitlement(db, plain_org.id, "voice:outbound") is False


def test_future_effective_at_is_not_yet_granted(db, plain_org):
    db.add(
        OrgEntitlement(
            organization_id=plain_org.id,
            service="sms:outbound",
            granted=True,
            effective_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )
    db.commit()
    assert check_entitlement(db, plain_org.id, "sms:outbound") is False


def test_cache_ttl_capped_at_nearest_expiry(db, plain_org, fake_redis):
    db.add(
        OrgEntitlement(
            organization_id=plain_org.id,
            service="voice:outbound",
            granted=True,
            expires_at=datetime.now(UTC) + timedelta(seconds=60),
        )
    )
    db.commit()
    assert check_entitlement(db, plain_org.id, "voice:outbound") is True
    assert 0 < fake_redis.ttl(f"ent:{plain_org.id}") <= 60  # never honored past expiry


def test_poisoned_cache_value_denies(fake_redis, org):
    fake_redis.set(f"ent:{org.id}", json.dumps({"sms:outbound": "yes"}))
    assert check_entitlement(_ExplodingDB(), org.id, "sms:outbound") is False


def test_db_failure_rolls_back_session(monkeypatch):
    def _broken_redis():
        raise ConnectionError("redis down")

    monkeypatch.setattr(ent, "get_redis", _broken_redis)

    class _BrokenDB:
        rolled_back = False

        def scalars(self, *_a, **_k):
            raise RuntimeError("db down")

        def rollback(self):
            self.rolled_back = True

    broken = _BrokenDB()
    assert check_entitlement(broken, uuid.uuid4(), "sms:outbound") is False
    assert broken.rolled_back  # shared request session left usable (no aborted tx)


def test_redis_down_falls_through_to_db(db, plain_org, monkeypatch):
    db.add(OrgEntitlement(organization_id=plain_org.id, service="ai_assist", granted=True))
    db.commit()

    def _broken_redis():
        raise ConnectionError("redis down")

    monkeypatch.setattr(ent, "get_redis", _broken_redis)
    assert check_entitlement(db, plain_org.id, "ai_assist") is True


def test_fail_closed_when_redis_and_db_both_fail(monkeypatch, caplog):
    def _broken_redis():
        raise ConnectionError("redis down")

    monkeypatch.setattr(ent, "get_redis", _broken_redis)

    class _BrokenDB:
        def scalars(self, *_a, **_k):
            raise RuntimeError("db down")

    org_id = uuid.uuid4()
    assert check_entitlement(_BrokenDB(), org_id, "sms:outbound") is False
    assert any("entitlement" in r.message.lower() for r in caplog.records)


# ── invalidation + trial helper (AC-5, AC-3) ────────────────────────────────


def test_invalidate_deletes_cache_key(fake_redis, org):
    fake_redis.set(f"ent:{org.id}", json.dumps({"sms:outbound": True}))
    invalidate_entitlements(org.id)
    assert fake_redis.get(f"ent:{org.id}") is None


def test_invalidate_swallows_redis_errors(monkeypatch, org):
    def _broken_redis():
        raise ConnectionError("redis down")

    monkeypatch.setattr(ent, "get_redis", _broken_redis)
    invalidate_entitlements(org.id)  # must not raise


def test_grant_trial_entitlements_does_not_commit(db, plain_org):
    grant_trial_entitlements(db, plain_org.id)
    db.flush()
    rows = db.scalars(
        select(OrgEntitlement).where(OrgEntitlement.organization_id == plain_org.id)
    ).all()
    assert {r.service for r in rows} == TRIAL_SERVICES
    db.rollback()  # caller owns the transaction — rollback must erase the grants
    rows = db.scalars(
        select(OrgEntitlement).where(OrgEntitlement.organization_id == plain_org.id)
    ).all()
    assert rows == []


def test_services_constant_is_the_seven_ids():
    assert SERVICES == frozenset(
        {
            "voice:inbound",
            "voice:outbound",
            "sms:inbound",
            "sms:outbound",
            "whatsapp:inbound",
            "whatsapp:outbound",
            "ai_assist",
        }
    )
