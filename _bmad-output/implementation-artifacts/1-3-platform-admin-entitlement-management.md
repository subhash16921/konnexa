---
baseline_commit: bd6882905897c75bc0d1f0095ee8a1a02e9440ab
---
# Story 1.3: Platform-admin entitlement management

Status: done

## Story

As Konnexa staff,
I want to toggle any org's Services and seat limit from the org detail page,
So that I can make an org billable in minutes and every change is auditable (realizes UJ-1).

## Acceptance Criteria

1. **Given** the platform-admin org detail page, **when** staff (admin or sales) views it, **then** an Entitlements panel shows all seven services with granted state, effective/expiry dates, and the org's seat limit.
2. **Given** staff toggles a service, **when** the change is saved, **then** `PATCH /internal/platform/orgs/{id}/entitlements` persists it (upsert — create row if absent, update if present), invalidates the Redis key `ent:{org_id}` **after commit**, and the org's next enforced action reflects the change without re-login (endpoint-level round-trip test: entitled action 403s after revoke via the PATCH).
3. **Given** any entitlement change, **then** one `platform_audit_logs` entry records actor, org, and per-service before → after in `meta` (action `update_entitlements`, resource_type `organization`, resource_id = org id).
4. **Given** a staff member with the `sales` role, **when** they attempt `PATCH .../entitlements`, **then** 403 "platform_admin role required"; sales CAN still read the panel (GET allowed for sales_or_admin).
5. Staff-granted services are paid grants: `granted=True, effective_at=now, expires_at=None` (granting overwrites any trial expiry — this is the "convert trial to paid" path). Revoking sets `granted=False` on the existing row (never delete — row history feeds the audit story; decided in 1.1 review deferral).
6. Invalid service ids in the payload → 422 (schema-level validation against the seven ids); unknown org → 404; empty change set → 422 or no-op 200 with no audit row (pick one, test it — recommended: reject empty with 422).
7. pr-validate green: ruff, bandit, pytest with new tests per AC, coverage floor (65%) holds; `npm run lint` and `tsc --noEmit` green for the web change.

## Tasks / Subtasks

- [x] Task 1: Service-layer functions (AC: 2, 5) — keep routes thin (AD-1) and honor the "never query org_entitlements directly from routes" rule in the model docstring
  - [x] In `apps/api/app/services/entitlements.py` add:
    - `list_entitlements(db, org_id) -> list[OrgEntitlement]` — all rows for the org (the GET panel needs raw rows incl. dates, not just effective booleans).
    - `set_entitlements(db, org_id, changes: dict[str, bool]) -> dict[str, dict]` — per service: load-or-create the row; before = *effective* grant (via the same effective logic as `_effective_grants`, so audit reflects what enforcement actually saw); apply AC-5 semantics; return `{service: {"before": bool, "after": bool}}`. No commit — caller owns the transaction (same contract as `grant_trial_entitlements`).
  - [x] Do NOT touch `check_entitlement` — it stays the sole policy reader.
- [x] Task 2: API endpoints in `apps/api/app/api/routes/platform_admin.py` (AC: 1, 2, 3, 4, 6)
  - [x] `GET /orgs/{org_id}/entitlements` (require_sales_or_admin): `_org_or_404`, return all seven services — merge stored rows over defaults so absent services appear as `granted=false` with null dates. Response item: `{service, granted, effective, effective_at, expires_at}` where `granted` = raw flag and `effective` = what enforcement computes now (UI shows both: a trial grant past expiry is granted-but-not-effective).
  - [x] `PATCH /orgs/{org_id}/entitlements` (require_admin): body `{"changes": {"sms:outbound": true, ...}}` with schema validating keys ⊆ SERVICES and non-empty; `_org_or_404`; call `set_entitlements`; `_audit(db, current, "update_entitlements", request, resource_type="organization", resource_id=org_id, meta={"changes": before_after_map})`; `db.commit()`; **then** `invalidate_entitlements(uid)` (post-commit, matching register() in auth.py); return the same shape as GET.
- [x] Task 3: Web proxy route (AC: 1, 2)
  - [x] `apps/web/app/api/platform-admin/orgs/[id]/entitlements/route.ts` — GET + PATCH via `platformProxy` (copy `orgs/[id]/audit/route.ts` shape; PATCH forwards JSON body).
- [x] Task 4: Entitlements panel on org detail page (AC: 1, 4)
  - [x] In `apps/web/app/(platform-admin)/platform-admin/(app)/orgs/[id]/page.tsx`: new `pa-card`/section listing the seven services (stable display order: voice in/out, sms in/out, whatsapp in/out, ai_assist) with a toggle per service. Admin (`isAdmin` already computed): toggles PATCH immediately (optimistic or busy-state, follow the page's existing `busy` pattern) then `load()`. Sales: read-only pills. Show effective/expiry dates when present ("expires 21 Jul 2026" via `formatDateTime`) and a "trial" hint when expires_at is set. Seat limit already shows in the Status card and is editable via the existing org edit form — reference it in the panel copy, don't duplicate the editor.
- [x] Task 5: API tests in `apps/api/tests/test_platform_admin.py` (or a new `test_platform_entitlements.py`) (AC: all)
  - [x] GET returns all seven with defaults for absent rows; sales can GET.
  - [x] PATCH grant: row upserted, expires_at cleared on previously-trial service, audit row with before/after, response reflects change.
  - [x] PATCH revoke: granted=False, row NOT deleted.
  - [x] Sales PATCH → 403 with "platform_admin role required".
  - [x] Invalid service key → 422; empty changes → 422; bad org id → 400; missing org → 404.
  - [x] **Round-trip (AC-2):** grant `sms:outbound` to a tenant org via PATCH, perform an outbound SMS action successfully (or assert check_entitlement true through the cache), revoke via PATCH, assert the next action 403s `entitlement_missing` — proves cache invalidation, no re-login.
- [x] Task 6: Quality gate (AC: 7) — `ruff check && ruff format --check`, bandit on changed files, full pytest, `npm run lint` + `npx tsc --noEmit` in apps/web. No migration in this story (schema unchanged) → alembic check trivially clean.

## Dev Notes

### Architecture guardrails (binding)

- **AD-2**: this story is the *writer* side; reads for enforcement still flow only through `check_entitlement()`. Every admin write must invalidate `ent:{org_id}` — after commit, so a failed commit can't leave a poisoned-empty cache window with uncommitted data.
- **AD-1**: route handlers thin — upsert/before-after logic lives in `services/entitlements.py`.
- **AD-3**: the web UI never enforces; the panel is state display + admin controls only.
- Platform norm: platform-admin endpoints live under `/internal/platform` (router prefix in platform_admin.py:52) — the epic's literal `PATCH /platform/orgs/{id}/entitlements` realizes as `PATCH /internal/platform/orgs/{org_id}/entitlements`. Same deviation-to-house-style precedent as 1.2's error envelope.

### Existing code you are extending (read before writing)

- `apps/api/app/api/routes/platform_admin.py` — has everything you need already: `require_admin` / `require_sales_or_admin` deps (lines 90–106), `_audit()` helper (line 112; writes PlatformAuditLog with actor/action/resource/meta/ip), `_org_or_404` (line 712; 400 on malformed uuid, 404 on missing), `update_org` (line 1284) as the canonical mutate-audit-commit pattern. Mirror `update_org` exactly for the PATCH flow.
- `apps/api/app/services/entitlements.py` — `SERVICES` frozenset, `_effective_grants` (reuse for before/after and the `effective` field), `invalidate_entitlements`, `grant_trial_entitlements` (no-commit contract to copy). See file docstring re AD-2.
- `apps/api/app/models/entitlements.py` — `OrgEntitlement`; **no RLS on this table** (1.1 review removed it — pre-auth writes + platform-console reads), so platform-admin reads/writes need no GUC dance; still always filter by organization_id.
- Org detail page `apps/web/app/(platform-admin)/platform-admin/(app)/orgs/[id]/page.tsx` — client component; `paFetch` wrapper, `load()` refresh pattern, `busy`/`error` state, `isAdmin` role gate already present (audit section renders only when the GET succeeds — same trick works if you ever gate the panel). Styles are a local `styles` template string — extend it, don't import CSS.
- Proxy: `apps/web/app/api/platform-admin/_proxy.ts` `platformProxy(method, path, req, {body})`; existing `[id]/audit/route.ts` and `[id]/route.ts` (PATCH example with body: `platformProxy("PATCH", `/orgs/${id}`, req, { body: await req.json() })` — check exact shape) are the copy sources.

### Semantics decided during analysis (do not re-litigate)

- **Grant = paid**: staff grant sets `expires_at=None, effective_at=now`. This intentionally converts trial grants to paid — UJ-1's whole point. Trial expiry information is lost on grant; that's correct (audit log keeps the history).
- **Revoke = granted=False, keep row** (1.1 review deferral resolved here). Absence and granted=False are equivalent to `check_entitlement` (absent = False in the grants map; `_effective_grants` gates on `row.granted`).
- **Before/after uses *effective* state**, not raw `granted` — so revoking an already-expired trial audits `true→false`? No: expired trial is effective=false, so it audits `false→false`. That is the honest record of what enforcement saw. Keep it.
- **seat_limit stays on the existing `PATCH /orgs/{org_id}`** (update_org) — already built, already audited, already in the edit form. The Entitlements panel *displays* seats (AC-1) but does not grow a second seat editor. Do not extend the entitlements PATCH schema with seat_limit.
- **`effective_at` in the past or future**: staff PATCH always sets effective_at=now on grant; no UI for scheduling future grants in v1 (PRD has no such requirement — YAGNI).

### Test-harness intelligence (from 1.1/1.2 — saves you an hour)

- `tests/conftest.py`: autouse fixture patches `app.services.entitlements.get_redis` → per-test `fakeredis.FakeRedis` (module-attr patch). Your invalidation tests get hermetic Redis for free — but note the patch target if you import `get_redis` differently (don't; call through the existing module-level import in entitlements.py).
- `tests/test_platform_admin.py`: `platform_admin` / `sales_user` fixtures + `_headers(user)` for Bearer auth + `_create_org(client, headers)` helper. New entitlement tests should use these, not invent fixtures.
- The shared `org` fixture is granted all seven services (1.2); for grant/revoke mutation tests prefer a console-created org via `_create_org` (zero rows — clean slate) or the `plain_org` fixture in test_entitlements.py.
- For the AC-2 round-trip you need a *tenant* action after admin PATCH: `test_entitlement_enforcement.py` shows how to call tenant endpoints with `ORG_HEADERS`/client fixture and what the 403 envelope looks like (`detail` starts with `"entitlement_missing"` — RFC 9457 house format, NOT the epic's literal JSON shape; established in 1.2).
- FK ordering gotcha from 1.1: creating OrgEntitlement rows for a just-created org needs the org flushed first.
- Full suite currently 237 green, coverage 71%.

### Project structure notes

- Modified: `app/services/entitlements.py`, `app/api/routes/platform_admin.py`, web org detail `page.tsx`.
- New: `apps/web/app/api/platform-admin/orgs/[id]/entitlements/route.ts`, API tests (new file or appended).
- No migration, no new models, no new dependencies, no settings changes.

### References

- [Source: epics.md#Story 1.3] · [Source: prd.md#FR-3, #UJ-1] · [Source: ARCHITECTURE-SPINE.md#AD-1, #AD-2, #AD-3]
- [Source: apps/api/app/api/routes/platform_admin.py#update_org, #_audit, #require_admin] · [Source: apps/api/app/services/entitlements.py]
- [Source: story 1.1 §Senior Developer Review (revoke-semantics deferral, RLS removal)] · [Source: story 1.2 §Dev Notes (error envelope, test harness)]

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context). Auditor verdict: all 7 ACs satisfied (independently re-ran the quality gates).

### Action Items

- [x] [MED][blind] Audit trail couldn't distinguish trial→paid conversion from a no-op — effective-only before/after audited `true→true` while the material change (expiry cleared, org permanently billable) went unrecorded. Fix: each audit side now records `{granted, effective, expires_at}` via `_audit_snapshot`; conversion shows the expiry before and `null` after. Tests updated to assert the distinction.
- [x] [MED][blind+edge] Concurrent grant of the same absent service → unhandled IntegrityError 500 (read-then-insert race on `uq_org_entitlements_org_service`). Fix: PATCH commit wrapped, rollback + 409 "changed concurrently — reload and retry" (house pattern from the other endpoints in the file). Test: monkeypatched-commit 409.
- [x] [MED][edge] Network failure in `toggleEntitlement` left the button on "Saving…" forever (no try/finally, unhandled rejection). Fix: try/catch/finally with connection-error banner.
- [x] [LOW][blind+edge] PATCH response (the fresh panel) was discarded; a failed follow-up GET silently showed pre-change state. Fix: apply the PATCH body to state immediately; `load()` still refreshes the audit trail.
- [x] [LOW][edge] Shared `busy` string allowed interleaved toggles (second click re-enabled the first mid-flight, duplicate PATCH possible). Fix: all Grant/Revoke buttons disable while any mutation is in flight.
- [x] [LOW][edge] FastAPI 422 `detail` is an array — rendering it crashed the page (React child error). Fix: string-typeof guard with fallback message.
- [x] [LOW][blind+edge] Future-dated grant (granted, not yet effective) rendered as "Expired" — the opposite of reality, inviting a Grant click that would destroy the scheduled start. Fix: "Scheduled" pill when `effective_at` is in the future.
- [x] [LOW][blind] Re-granting an already-active paid service rewrote `effective_at`, falsifying the org's paid-since date. Fix: no-op when the row is already granted+paid+effective. Test: re-grant preserves the original date.

### Deferred (logged, owned)

- **Cache-aside repopulation race**: a tenant request that read pre-commit DB state can re-cache the stale grant map right after the admin's post-commit invalidation, honoring a revoked grant for up to the 300s TTL. Pre-existing 1.1/1.2 design property (same family as the TOCTOU deferral in 1.2); bounded by TTL. Revisit with delayed double-delete or versioned keys if sub-5-min revocation becomes a requirement.
- **Stale `before` in audit under concurrent PATCHes**: two overlapping admin transactions can both record the same `before`. Needs row locking; disproportionate for a staff console with a handful of admins.

### Dismissed (false positives / by-design)

- Untracked new files "missing from the diff" — staging concern, not a code defect; all files are committed together.
- No org-lifecycle guard on entitlement PATCH (grants to pending/inactive orgs) — no spec constraint; granting before approval is legitimate staff prep, and org-inactive enforcement lives at the auth layer.
- No-op revoke writes an audit row (`false→false`) — honest record of a staff action; harmless.
- Revoked/expired rows keep their dates; expired trial offers only "Grant" — display of row history is intentional, and flipping the raw flag on an expired trial has no behavioral effect (both states deny).

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- RED confirmed: all new endpoint tests 404'd before implementation; 11/11 green after.
- `ruff check .` (CI scope) tripped on a pre-existing I001 import-sort in the Story 1.1 migration `202607070001_org_entitlements.py` — autofixed (one line, no behavior change) so the repo-wide gate is honest.
- bandit B110 (try/except/pass in check_entitlement's rollback guard) verified pre-existing on HEAD via stash — repo baseline, not introduced here.

### Completion Notes List

- Service layer (`app/services/entitlements.py`): `SERVICE_ORDER` canonical display tuple (SERVICES now derives from it), `list_entitlements`, `entitlement_panel` (seven services merged over defaults; raw `granted` + computed `effective` + dates), `set_entitlements` (grant = paid: effective now / never expires, converts trial; revoke = granted=False, row kept; returns effective before→after for audit; no commit). `check_entitlement` untouched — still the sole policy reader.
- Endpoints (`platform_admin.py`): `GET /internal/platform/orgs/{id}/entitlements` (sales_or_admin) and `PATCH` (admin only) — pydantic validator rejects unknown/empty change maps (422), `_org_or_404` gives 400/404, single `update_entitlements` audit row with per-service before/after, cache invalidated **after** commit, response returns the fresh panel.
- Web: proxy route `orgs/[id]/entitlements/route.ts` (GET+PATCH via platformProxy); Entitlements section on the org detail page — status pills (Active / Trial / Expired / Off), effective/expiry dates, seat usage in the header (editing stays in the existing org Edit form), Grant/Revoke buttons for platform_admin only (sales sees read-only), per-service busy state + `load()` refresh, matching the page's existing style system.
- Tests (`tests/test_platform_entitlements.py`, 11): GET defaults + trial/expired shapes, grant upsert+audit meta, trial→paid conversion (expires_at cleared, honest true→true audit), revoke keeps row, multi-service single audit row, sales 403, unknown-service/empty 422, bad-id 400 / missing-org 404, and the AC-2 round trip (deny → staff grant → tenant 201 → staff revoke → tenant 403, no re-login).
- Quality gate: full suite 248 green (was 237), coverage 71% (floor 65%), ruff + format clean repo-wide, bandit baseline only, `tsc --noEmit` clean, `next lint` only the pre-existing softphone warning. No schema changes.

### File List

- apps/api/app/services/entitlements.py (modified — SERVICE_ORDER, list_entitlements, entitlement_panel, set_entitlements)
- apps/api/app/api/routes/platform_admin.py (modified — GET/PATCH org entitlements + schemas)
- apps/api/tests/test_platform_entitlements.py (new — 11 tests)
- apps/api/alembic/versions/202607070001_org_entitlements.py (modified — pre-existing import-sort autofix, no behavior change)
- apps/web/app/api/platform-admin/orgs/[id]/entitlements/route.ts (new — GET/PATCH proxy)
- apps/web/app/(platform-admin)/platform-admin/(app)/orgs/[id]/page.tsx (modified — Entitlements panel)

## Change Log

- 2026-07-07: Story 1.3 implemented — staff entitlement management: panel GET, audited admin PATCH with post-commit cache invalidation, org-detail UI with Grant/Revoke. 11 new tests; full suite 248 green.
- 2026-07-07: Applied adversarial code-review findings — enriched audit meta (trial→paid distinguishable), 409 on concurrent-grant race, idempotent re-grant, resilient toggle handler (try/finally, PATCH-body state, serialized busy, string-safe errors), Scheduled pill. 2 new tests; full suite 250 green.
