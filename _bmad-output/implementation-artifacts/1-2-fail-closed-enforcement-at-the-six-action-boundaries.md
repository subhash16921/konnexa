---
baseline_commit: f3e1198
---
# Story 1.2: Fail-closed enforcement at the six action boundaries

Status: review

## Story

As a Konnexa operator,
I want the API to reject actions an org hasn't paid for,
So that entitlements have teeth and nothing unpaid ever reaches Twilio.

## Acceptance Criteria

1. An org without `sms:outbound` calling `POST /v1/conversations/messages` with an outbound SMS payload gets 403 with a machine-readable `entitlement_missing` + service in the RFC 9457 body; no Twilio call is made; nothing persisted.
2. Each enforced boundary denies the same way, one explicit test per boundary: outbound message create (`POST /v1/conversations/messages`, service from conversation channel × outbound), outbound call create (`POST /v1/calls` with direction=outbound and `POST /v1/voice/calls` → `voice:outbound`), voice token mint (`GET /v1/voice/token` → any of `voice:inbound`/`voice:outbound`), campaign activation (`PATCH /v1/campaigns/{id}/status` → active → `{campaign_type}:outbound`), dialler session start (`POST /v1/dialler/sessions` → `voice:outbound`).
3. Entitled orgs behave byte-identically to before (full regression suite green with the test org granted all services).
4. Enforcement is fail-closed and flows through `check_entitlement()` only — `require_entitlement()` dependency (fixed-service endpoints) and `ensure_entitled()` helper (payload-dependent endpoints) both wrap it; grep shows no ad-hoc checks.
5. Toggling a service off takes effect on the org's next action without restart (cache invalidation; covered by service-level test from 1.1 + one endpoint-level test).
6. pr-validate green; coverage floor holds.

## Tasks / Subtasks

- [x] Task 1: `ensure_entitled(db, org_id, service)` raise-helper in services/entitlements.py + `require_entitlement(service)` dependency factory in api/deps.py (AC: 4)
- [x] Task 2: Wire the six boundaries (AC: 1, 2) — enforcement BEFORE any persistence/dispatch
- [x] Task 3: conftest — grant all seven services to the TEST_ORG fixture; autouse fakeredis patch for `app.services.entitlements.get_redis` (test isolation from cross-test cache) (AC: 3)
- [x] Task 4: tests/test_entitlement_enforcement.py — per-boundary deny + envelope; voice-token any-voice rule; toggle-takes-effect test (AC: 1, 2, 5)
- [x] Task 5: Quality gate — ruff, bandit, full pytest, alembic check (no schema changes expected) (AC: 6)

## Dev Notes

### Boundary → service mapping (AD-3, decided during analysis)

| Endpoint | Service | Notes |
|---|---|---|
| `POST /v1/conversations/messages` (conversations.py:349) | `{conversation.channel_type or "sms"}:outbound` | only when `payload.direction == "outbound"`; check BEFORE `db.add` and `_dispatch_outbound` |
| `POST /v1/calls` (calls.py:87) | `voice:outbound` | only when `payload.direction == "outbound"` (inbound rows come from webhooks) |
| `POST /v1/voice/calls` (voice.py:400) | `voice:outbound` | softphone outbound record |
| `GET /v1/voice/token` (voice.py:64) | `voice:outbound` OR `voice:inbound` | token serves both directions; trial orgs hold voice:outbound only — any voice service suffices |
| `PATCH /v1/campaigns/{id}/status` (dialler.py:603) | `{campaign.campaign_type}:outbound` | enforce only on transition to `active` (incl. resume); pause/end unaffected. **Sole activation path** — `CampaignUpdate` schema has no status field |
| `POST /v1/dialler/sessions` (dialler.py:467) | `voice:outbound` | |

Seventh boundary (lead auto-enrolment) ships with Story 3.2 — it will call `check_entitlement()` directly per AD-2; noted there.

### Error envelope (deviation from spine's literal shape, documented)

`app/core/errors.py` renders RFC 9457 Problem Details and stringifies detail. Realize AD-3's machine-readable envelope inside that house format: `HTTPException(403, detail=f"entitlement_missing: {service}")` → body carries `detail: "entitlement_missing: sms:outbound"` and `type: "/errors/entitlement_missing-..."`. Clients match `detail.startswith("entitlement_missing")`. Do NOT invent a parallel envelope.

### Test-harness implications (critical)

- `tests/conftest.py` `org` fixture must grant all seven services (insert `OrgEntitlement` rows) or every existing conversations/dialler/voice/campaigns test 403s.
- Real Redis reachable in this environment + fixed TEST_ORG_ID + 300s TTL = cross-test cache contamination. Add autouse conftest fixture patching `app.services.entitlements.get_redis` → per-test `fakeredis.FakeRedis` (module-scoped attr patch; does not touch other redis consumers).
- `test_entitlements.py` has its own local `fake_redis` fixture — compatible (same attr, per-test monkeypatch).

### Architecture guardrails

- AD-2: single implementation — both wrappers delegate to `check_entitlement()`; fail-closed inherited.
- AD-3: server is sole enforcer; UI state ships in Story 1.4. 403 semantics per above.
- NFR-3: check adds ≤10ms p95 (cached path; measured in 1.1).

### References

[Source: epics.md#Story 1.2] · [Source: ARCHITECTURE-SPINE.md#AD-2,#AD-3] · [Source: apps/api/app/core/errors.py] · [Source: story 1.1 Dev Agent Record]

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- FK-ordering repro: SQLAlchemy does not order parent inserts first across mappers without an ORM relationship — org fixture needed db.flush() before grant rows (matches register() pattern).
- 6 pre-existing test_entitlements tests collided with the now-fully-granted org fixture (unique constraint) — switched to an ungranted plain_org fixture.
- alembic check "FAILED" against konnexa_test is expected (create_all schema, no version table); verified clean against a fresh migrated DB: no drift.

### Completion Notes List

- ensure_entitled / ensure_any_entitled raise-helpers (403 "entitlement_missing: <service>" in RFC 9457 detail); require_entitlement dependency factory in deps.py.
- Six boundaries wired, enforcement before any persistence/dispatch: outbound message create (channel from conversation), outbound call create, softphone call, voice token (any voice service — trial-compatible), campaign activation (sole path, {campaign_type}:outbound, pause/archive untouched), dialler session start. Lead auto-enrolment lands with Story 3.2.
- conftest: TEST org granted all seven services; per-test FakeRedis for the entitlement cache (hermetic — real Redis would leak grants across tests via fixed org id + TTL).
- Dialler/voice test suites run on self-serve trial orgs and pass — live proof the trial grant set supports the dialler flow.
- 9 new enforcement tests incl. inbound-never-blocked, envelope shape, any-voice token rule, and toggle-takes-effect round-trip. Full suite 232 green; coverage 70%; lint/bandit clean; no schema changes (alembic no-drift).

### File List

- apps/api/app/services/entitlements.py (modified — ensure_entitled, ensure_any_entitled)
- apps/api/app/api/deps.py (modified — require_entitlement factory)
- apps/api/app/api/routes/conversations.py (modified — boundary 1)
- apps/api/app/api/routes/calls.py (modified — boundary 2)
- apps/api/app/api/routes/voice.py (modified — boundaries 3 + 2b)
- apps/api/app/api/routes/dialler.py (modified — boundaries 4 + 5)
- apps/api/tests/conftest.py (modified — full grants on org fixture, fakeredis autouse)
- apps/api/tests/test_entitlement_enforcement.py (new — 9 tests)
- apps/api/tests/test_entitlements.py (modified — plain_org fixture for grant-mutation tests)

## Change Log

- 2026-07-07: Story 1.2 implemented — fail-closed enforcement wired at all live action boundaries via the single check_entitlement implementation. 232 tests green.
