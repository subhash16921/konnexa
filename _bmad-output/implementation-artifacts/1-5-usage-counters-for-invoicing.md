---
baseline_commit: 8d262fe
---
# Story 1.5: Usage counters for invoicing

Status: done

## Story

As Konnexa staff,
I want month-to-date and last-month usage per org,
So that manual invoices are accurate without touching the database (FR-17).

## Acceptance Criteria

1. **Given** the platform-admin org detail page, **when** staff opens the Usage panel, **then** it shows MTD and last-month: outbound messages by channel, inbound messages by channel, call minutes by direction, and active seats.
2. **Given** `GET /internal/platform/orgs/{org_id}/usage` (staff: sales or admin), **then** the response is `{"active_seats": n, "mtd": <period>, "last_month": <period>}` where `<period>` = `{"messages": {channel: {"inbound": n, "outbound": n}}, "call_minutes": {"inbound": x, "outbound": y}}`; counts come from aggregation queries over `messages`/`calls` (AD-9 — no event pipeline).
3. **Given** a repeat request within 24h, **then** the summary is served from a daily Redis rollup (`usage:{org_id}:{YYYY-MM-DD}` key, 24h TTL); `?refresh=true` busts the key and recomputes (staff wants fresh numbers on invoice day). Redis failure degrades to direct queries (fail-open for reads — this is display, not policy).
4. Month boundaries are computed in UTC; message bucketing uses `created_at`, call minutes use `sum(duration_seconds)/60` bucketed on `created_at`, rounded to 1 decimal; NULL durations count as 0. Active seats = current active memberships (point-in-time, not per-period).
5. **Given** a month of known test traffic (unit fixtures), **then** counters equal the seeded rows exactly (the ±2%-vs-Twilio check is a manual DEV/PRD verification, out of CI scope — noted for the runbook).
6. pr-validate green: ruff, pytest (fixtures spanning both months + channel/direction mix + cache-hit behavior), coverage floor holds; `tsc --noEmit` + `npm run lint` clean.

## Tasks / Subtasks

- [x] Task 1: Usage service (AC: 2, 3, 4)
  - [x] New `apps/api/app/services/usage.py`: `org_usage_summary(db, org_id, *, refresh: bool = False) -> dict`.
    - Month math: `mtd_start = now.replace(day=1, ...)` UTC; `last_month_start` via month rollback (no dateutil — stdlib only).
    - Two grouped queries per period: `messages` count grouped by (channel_type, direction) filtered on created_at range; `calls` `func.coalesce(func.sum(duration_seconds), 0)` grouped by direction.
    - Seats: count Memberships where status='active'.
    - Redis read-through on `usage:{org_id}:{date.today().isoformat()}` with `ex=86400`; `refresh=True` deletes first; all Redis errors swallowed → compute from DB (reuse the try/except style of `check_entitlement`, but fail-OPEN here — display data).
- [x] Task 2: Endpoint (AC: 1, 2, 3)
  - [x] `platform_admin.py`: `GET /orgs/{org_id}/usage` with `refresh: bool = False` query param, `require_sales_or_admin`, `_org_or_404`, one service call, response_model with typed schema (`UsagePeriod`, `OrgUsageRead`). No audit (read-only).
- [x] Task 3: Web — Usage panel (AC: 1)
  - [x] Proxy route `apps/web/app/api/platform-admin/orgs/[id]/usage/route.ts` (GET, forward `?refresh=`).
  - [x] Org detail page: "Usage" section under Entitlements — table with MTD / Last month columns: rows for each channel × direction with nonzero data (always show voice minutes rows + seats), a Refresh button (busy state, calls `?refresh=true`), and a "for invoicing — UTC months" caption. Handle fetch failure with an honest error line (1.3/1.4 review lesson: no permanent "Loading…").
- [x] Task 4: Tests + gate (AC: 5, 6)
  - [x] New `apps/api/tests/test_usage.py`: seed messages (mixed channels/directions, some last month, some this month, one older) + calls (durations incl. NULL, both directions, both months) + members; assert exact counts per period; cache-hit test (second call → no recompute; fakeredis autouse patches `app.services.entitlements.get_redis` only — patch `app.services.usage.get_redis` similarly per-test or add an autouse fixture); refresh busts; Redis-down still answers.
  - [x] Full pytest, ruff, tsc, lint.

## Dev Notes

### Architecture guardrails (binding)

- **AD-9**: aggregation queries + daily Redis rollup ONLY — no event stream, no counter tables, no triggers. `ai_usage` is Epic 2; AI counters join this panel in Story 2.4 — do not stub them here.
- Fail-open on cache errors (unlike entitlements): usage is staff display data, not policy.
- Platform norm: endpoint under `/internal/platform`; reuse `require_sales_or_admin` (sales raise invoices per UJ-1), `_org_or_404`.

### Model facts (verified 2026-07-07)

- `Message` (`app/models/messaging.py:81`): `channel_type` CHECK voice|sms|whatsapp, `direction` CHECK inbound|outbound, `created_at` via TimestampMixin (always set), `sent_at` nullable — bucket on `created_at`.
- `Call` (`app/models/calls.py:13`): `direction` CHECK inbound|outbound, `duration_seconds: int | None`, `started_at` nullable, `created_at` always set — bucket on `created_at`, coalesce NULL durations to 0.
- `Membership` (`app/models/identity.py`): `status` CHECK active|inactive.
- Redis: `app/core/cache.py` helpers are list-typed (verified in 1.1 — wrong shape); use `app.core.redis.get_redis` directly with json dumps/loads like `services/entitlements.py` does.

### Existing patterns to reuse

- Endpoint + schema shape: `get_org_entitlements` / `EntitlementRead` in `platform_admin.py` (Story 1.3) — same dependency, 404 helper, thin-route style.
- Web: org detail page section pattern from the Entitlements panel (Story 1.3), `paFetch`, `busy`/`error` state, `pa-table` styles; proxy route copy source `orgs/[id]/entitlements/route.ts`.
- Tests: `test_platform_entitlements.py` fixtures (`platform_admin`, `sales_user`, `_headers`, `plain_org`-style org). Messages need a Contact + Conversation parent (see `test_entitlement_enforcement.py` for minimal setup); Calls need only org + direction/status.

### Semantics decided during analysis (do not re-litigate)

- UTC month boundaries (Twilio console default; org-timezone months deferred until a client asks).
- Call minutes = `sum(duration_seconds)/60` rounded to 1 decimal — not ceil-per-call billing math; invoicing applies its own rounding.
- Seats are point-in-time (memberships now), shown once, not per-period — matches how seat licenses bill.
- Zero-traffic channels may be omitted from `messages` maps (web renders absent as 0); voice minutes keys always present.
- `?refresh=true` exists because invoice-day staff must not wait out a 24h TTL.

### Test-harness intelligence

- conftest autouse fakeredis patches ONLY `app.services.entitlements.get_redis`; `services/usage.py` needs its own patch — add a small autouse fixture in test_usage.py (same FakeRedis instance trick, per-test isolation).
- Full suite currently 255 green, coverage 71%. FK ordering: flush org before children.

### Project structure notes

- New: `app/services/usage.py`, `tests/test_usage.py`, web proxy `orgs/[id]/usage/route.ts`.
- Modified: `app/api/routes/platform_admin.py`, platform-admin org detail `page.tsx`.
- No migration, no new deps.

### References

- [Source: epics.md#Story 1.5] · [Source: prd.md#FR-17] · [Source: ARCHITECTURE-SPINE.md#AD-9]
- [Source: story 1.3 §Dev Notes (endpoint/panel patterns)] · [Source: story 1.4 §Senior Developer Review (honest error states)]

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context; first run was cut off by a session limit and resumed — all three completed). Auditor verdict: PASS, all six ACs, gates independently re-run.

### Action Items

- [x] [HIGH][blind] No index served the messages aggregate — `messages` (the platform's highest-volume table) had no `organization_id` index at all, so every cache miss and every Refresh click ran two full-table scans. Fix: migration `202607070002_usage_indexes` adds `ix_messages_org_created` + `ix_calls_org_created` (models updated to match; verified on a clean DB, alembic check no-drift).
- [x] [MED][blind+edge+auditor] Cache key used server-local `date.today()` while month math and the UI label are UTC — a non-UTC container would serve last month's MTD hours into a new UTC month. Fix: `datetime.now(UTC).date()`.
- [x] [MED][blind+edge+auditor] Failed Refresh was invisible once the table had rendered (`usage ? table : error` — the error branch was unreachable), so invoice-day staff could trust stale numbers. Fix: independent "Refresh failed — numbers may be stale" line.
- [x] [MED][blind] No staleness indicator on invoicing data that can be 24h old. Fix: `generated_at` in the payload + "as of <time>" in the panel footer (+ test).
- [x] [LOW][blind+edge+auditor] Voice-channel messages were counted by the API but silently dropped by the panel (and the service's `CHANNELS` constant was dead code). Fix: voice message rows render when nonzero; dead constant removed.
- [x] [LOW][blind+edge] Cached rollup returned verbatim into response validation — a payload-shape deploy would 500 for up to 24h. Fix: versioned key `usage:v1:{org}:{date}`.
- [x] [LOW][edge] Refresh button used its own busy check while every other action serializes on `busy !== null` — interleaved mutations could clobber the shared busy label. Fix: aligned.
- [x] [LOW][blind] Test gaps: cross-org isolation unproven (decoy traffic now seeded in the shared org — exact counts double as isolation proof) and no auth test (401-without-token added).
- [x] [LOW][blind] Call-status billing rule was implicit. Decision recorded in code: all recorded durations count regardless of status — Twilio bills connected legs and unconnected calls carry no duration; mirroring that is the honest pass-through rule.

### Deferred (logged, owned)

- **Compute stampede**: concurrent cache misses each run the aggregation (no single-flight lock). Bounded by the new indexes and the staff-only audience; in deferred-work.md.

### Dismissed (false positives / by-design)

- Malformed `?refresh=` → 422: FastAPI bool parsing; the panel always sends `refresh=true`; only hand-crafted URLs hit it.
- Refresh with Redis fully down doesn't invalidate the old rollup: accepted consequence of the documented fail-open posture; the daily key + TTL self-heal.
- Stale-response race between initial load and an instant Refresh click: serialized buttons close the practical path.
- Coverage floor "trivially" satisfied (no `--cov-fail-under` in CI): pre-existing CI posture, not this story's scope.

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- RED: 4 usage tests failed on missing module/endpoint; GREEN after service + endpoint.
- Review subagents were killed mid-run by an API session limit; resumed via SendMessage with transcripts intact — all three layers delivered full reports.
- Migration verified against a scratch DB: upgrade head clean, alembic check no drift, both indexes present in pg_indexes.

### Completion Notes List

- `app/services/usage.py`: `org_usage_summary` — two grouped aggregation queries per period (messages by channel×direction on created_at; call minutes = coalesced sum/60 rounded 1dp) + point-in-time active seats + `generated_at`; daily Redis rollup `usage:v1:{org}:{UTC-date}` (24h TTL), `refresh=True` busts first, every Redis failure falls through to the DB (fail-open — display data, not policy; AD-9: no event pipeline).
- `GET /internal/platform/orgs/{org_id}/usage` (sales or admin) with typed `OrgUsageRead`/`UsagePeriod`; no audit (read-only).
- Migration `202607070002_usage_indexes`: `(organization_id, created_at)` on messages and calls.
- Web: Usage panel on the platform-admin org detail page — MTD/Last-month table (WhatsApp/SMS always, Voice messages when nonzero, call minutes both directions, seats), "as of" footer, Refresh with visible-failure line, UTC-months caption.
- Tests (5): exact counts vs seeded two-month traffic with cross-org decoys, rollup caching + refresh bust, Redis-down fail-open, 400/404 guards, 401 without staff token.
- Gate: 260 green (5 new), ruff/format clean, tsc clean, lint clean, migration verified.

### File List

- apps/api/app/services/usage.py (new)
- apps/api/app/api/routes/platform_admin.py (modified — usage endpoint + schemas)
- apps/api/alembic/versions/202607070002_usage_indexes.py (new)
- apps/api/app/models/messaging.py (modified — ix_messages_org_created)
- apps/api/app/models/calls.py (modified — ix_calls_org_created)
- apps/api/tests/test_usage.py (new — 5 tests)
- apps/web/app/api/platform-admin/orgs/[id]/usage/route.ts (new — GET proxy, forwards ?refresh=)
- apps/web/app/(platform-admin)/platform-admin/(app)/orgs/[id]/page.tsx (modified — Usage panel)

## Change Log

- 2026-07-07: Story 1.5 implemented — per-org MTD/last-month usage counters (messages, call minutes, seats) with daily Redis rollup and staff Usage panel. 4 new tests; suite 259 green.
- 2026-07-07: Applied adversarial code-review findings — aggregation indexes (migration), UTC+versioned cache key, visible refresh failure, generated_at staleness indicator, voice message rows, busy-state alignment, isolation/auth tests, billing-rule comment. Suite 260 green; migration verified on clean DB.
