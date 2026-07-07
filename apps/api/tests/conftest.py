from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.limiter import limiter
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.identity import Organization

TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@postgres:5432/konnexa_test",
)

# Fixed UUID so tests can reference the org without querying for it
TEST_ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
ORG_HEADERS = {"X-Organization-Id": str(TEST_ORG_ID)}


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_DB_URL, pool_pre_ping=True)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    # Webhook handlers (and other background paths) open their own session via
    # SessionLocal() rather than the get_db dependency, so the dependency override
    # doesn't reach them. Bind SessionLocal to the test engine so those writes land
    # in the test schema instead of the real app database.
    from app.db import session as _db_session

    _db_session.SessionLocal.configure(bind=eng)
    yield eng
    Base.metadata.drop_all(eng)


@pytest.fixture(autouse=True)
def disable_rate_limiting():
    """Disable SlowAPI in tests so rate limits don't cause flakiness."""
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture(autouse=True)
def _no_live_twilio(monkeypatch):
    """Ensure tests never trigger real Twilio provisioning.

    A local .env can carry real Twilio creds; without this, register's async
    provisioning background task would run against the non-test SessionLocal.
    Tests that exercise provisioning mock the Twilio client directly.
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "twilio_account_sid", None)
    monkeypatch.setattr(settings, "twilio_auth_token", None)


@pytest.fixture(autouse=True)
def reset_db(engine):
    """Delete all rows after every test so each test starts from an empty state."""
    yield
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())


@pytest.fixture(autouse=True)
def _entitlement_fake_redis(monkeypatch):
    """Per-test in-memory Redis for the entitlement cache.

    The real Redis would leak cached grants across tests (fixed TEST_ORG_ID +
    300s TTL); a fresh FakeRedis per test keeps entitlement state hermetic.
    """
    import fakeredis

    from app.services import entitlements as _ent

    r = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(_ent, "get_redis", lambda: r)


@pytest.fixture
def db(engine):
    with Session(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def org(db):
    """Always-available test organization with ALL services granted.

    Enforcement (Story 1.2) would otherwise 403 every existing endpoint test;
    denial tests build their own orgs without grants (see test_entitlement_enforcement).
    """
    from app.models.entitlements import OrgEntitlement
    from app.services.entitlements import SERVICES

    o = Organization(id=TEST_ORG_ID, name="Test Org", slug="test-org")
    db.add(o)
    db.flush()  # parent row must exist before FK'd grants (no ORM relationship)
    for service in sorted(SERVICES):
        db.add(OrgEntitlement(organization_id=o.id, service=service, granted=True))
    db.commit()
    return o


@pytest.fixture
def client(db, org):
    """TestClient with get_db overridden to use the test session."""

    def _get_db_override():
        yield db

    app.dependency_overrides[get_db] = _get_db_override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
