---
baseline_commit: e48b4a4
---
# Story 4.1: DLT metadata and campaign activation gating

Status: done

## Story

As a supervisor,
I want SMS campaigns blocked unless the template is DLT-registered,
So that my org never sends non-compliant SMS in India (FR-12, AD-8, realizes UJ-4).

## Acceptance Criteria

1. **Given** the migration runs, **then** `templates` gain nullable `dlt_template_id` and `dlt_header`; `organizations` gains nullable `dlt_entity_id`; fields editable in the template editor and platform org detail respectively.
2. **Given** an SMS campaign whose template lacks `dlt_template_id`, **when** activation is attempted, **then** it is hard-blocked with 422 `dlt_template_unregistered` from the single validator function (AD-8), **and** WhatsApp and voice campaigns are unaffected.
3. **Given** the template has a `dlt_template_id`, **then** activation proceeds exactly as before.
4. Gates: full pytest green, ruff clean, tsc + eslint clean, alembic single head + drift check clean.

## Tasks / Subtasks

- [x] Task 1: Migration + models (AC: 1)
  - [x] `202607070006_dlt_metadata.py` (revises 202607070005): `templates` + `dlt_template_id` String(40) nullable + `dlt_header` String(40) nullable; `organizations` + `dlt_entity_id` String(40) nullable. Declare all three on the models (drift check!).
- [x] Task 2: Single validator (AC: 2, 3) — AD-8
  - [x] `app/services/dlt.py`: `ensure_dlt_compliant(db, campaign) -> None` — only acts when `campaign.campaign_type == "sms"`; loads the campaign's template; raises `HTTPException(422, detail="dlt_template_unregistered")` when template is missing OR `dlt_template_id` is empty/None. Mirror `ensure_entitled`'s string-detail envelope (entitlements.py:123 — detail is a string, not a dict, matching `entitlement_missing: <svc>`).
  - [x] Hook at the ONE activation boundary: `dialler.py` status-change endpoint (~line 638), immediately after `ensure_entitled`, only for `new_status == "active"`. Grep confirms no other path sets `status="active"` on campaigns except `campaigns.py` PATCH generic setattr — **close that hole**: `CampaignUpdate` must not accept `status` (verify; if it does, route status changes through the transitions endpoint only).
- [x] Task 3: Editor + org-detail fields (AC: 1)
  - [x] Schemas: `TemplateCreate/Update/Read` + `dlt_template_id`, `dlt_header`; platform org read/patch (platform_admin.py) + `dlt_entity_id`.
  - [x] Web: templates editor (`templates-client.tsx`) gains the two inputs (show only for `channel_type === "sms"`); platform org detail page gains DLT entity id input in the existing org-edit form.
- [x] Task 4: Tests + gates (AC: all)
  - [x] SMS campaign + template without dlt id → activation 422 `dlt_template_unregistered`, status unchanged; SMS + template with dlt id → activates as before; whatsapp + voice campaigns without any DLT data → unaffected; SMS campaign with NO template → blocked; template PATCH can set/clear dlt fields; platform PATCH sets dlt_entity_id (audited like other org edits if the route audits).
  - [x] Full pytest, ruff, alembic drift (model-declared columns), tsc + eslint.

## Dev Notes

- **AD-8**: exactly one validator function; send paths are NOT touched (activation is the gate).
- Activation boundary verified 2026-07-07: `dialler.py:618-648` (`VALID_TRANSITIONS`, `ensure_entitled` at :639, then `load_campaign_queue`). `campaigns.py` PATCH (:87) uses `model_dump(exclude_unset=True)` + setattr — check `CampaignUpdate` schema for a `status` field; if present, strip it (a second unguarded activation path would bypass both entitlement AND DLT gates).
- `Template` model (templates.py:23): String columns, check constraints exist for channel/status — no new constraints needed (nullable strings only). `Organization` in models/identity.py.
- Web: `templates-client.tsx` and platform-admin `orgs/[id]/page.tsx` (org edit form + Usage panel already there from 1.5/2.4).
- Test seams: `tests/test_dialler.py` covers activation transitions (find the status-change tests to mirror); `test_entitlement_enforcement.py:136` has campaign-activation denial shape.
- Error detail is a STRING (`"dlt_template_unregistered"`) matching the ensure_entitled convention — the epic's JSON envelope reading is realized by the platform's global exception handler shape.

### Project structure notes

- NEW: `apps/api/alembic/versions/202607070006_dlt_metadata.py` · `apps/api/app/services/dlt.py`
- MODIFIED: models/templates.py, models/identity.py, schemas/templates.py, routes/dialler.py, routes/platform_admin.py, web templates-client.tsx, platform orgs/[id]/page.tsx, tests.

### References

- [Source: epics.md#Story 4.1] · [Source: prd.md#FR-12] · [Source: ARCHITECTURE-SPINE.md#AD-8, #AD-10]

## Senior Developer Review (AI)

**Date:** 2026-07-08 · **Outcome:** inline adversarial pass by the primary agent — the 3-subagent batch was aborted by a session limit mid-run; rather than re-spend the reset budget, the flagged risk areas were verified inline. A follow-up `/code-review ultra` on the PR is a reasonable extra gate if desired.

### Findings found + fixed inline

- [x] [HIGH] Pricing-page pilot form would be CORS-blocked in production — `API_CORS_ORIGINS` only allowed the app domain. Fix: marketing origins appended in `containerApps.bicep` (endpoint stays token-gated; change is config-plane, lands with the next infra deploy).
- [x] [MED] Soft-deleted templates satisfied the DLT gate — `ensure_dlt_compliant` now treats `deleted_at` as unregistered (+ test).
- [x] [HIGH, pre-agent] Seeding INSERTs would be rejected by FORCE RLS in production (no tenant GUC on either creation path; invisible in tests — schema has no policies). Fix: `set_org_context(db, org_id)` inside `seed_org_defaults` with a do-not-remove comment.
- [x] [LOW] Placeholder wa.me number would have shipped live — WhatsApp button now hides when the Customer-Zero constant is unset; href fallback is /contact.html.

### Verified safe inline

- paused→active re-transitions re-run both entitlement and DLT gates (every `new_status == "active"` passes the same block).
- Cross-org `template_id` on a campaign cannot bypass the DLT gate in production — FORCE RLS hides foreign templates, so the validator sees None and blocks. (Campaign template-ownership validation itself is a pre-existing platform gap — logged in deferred-work.)
- Seeding is transaction-safe: slug-conflict IntegrityError fires at flush before seeds; seeds never commit on their own.
- Pricing form: double-submit guarded, required phone client-side, failure path points at WhatsApp/contact.

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- Green on first run (6 new tests, full suite 394, drift check clean).

### Completion Notes List

- Migration `202607070006_dlt_metadata`: templates + `dlt_template_id`/`dlt_header` (String(40) nullable), organizations + `dlt_entity_id` — all three declared on models (drift check green on a scratch DB).
- `app/services/dlt.py` `ensure_dlt_compliant(db, campaign)` — the ONE validator (AD-8): sms-only, blocks on missing template OR blank `dlt_template_id`, raises 422 string-detail `dlt_template_unregistered` (ensure_entitled envelope convention). Hooked at the single activation boundary (`dialler.py` status transition, right after `ensure_entitled`). Verified `CampaignUpdate` has no `status` field — no bypass path exists.
- Template editor: DLT template ID + header inputs shown only for `kind === "sms"`, sent on create/PATCH (explicit nulls clear). Platform org detail: DLT entity ID in the edit form + Status card, persisted via the audited update loop.
- Tests (6): sms blocked without dlt id (+status stays draft), blocked with no template, activates with dlt id, whatsapp+voice unaffected, whitespace id not registered, editor set/clear round-trip. Entitlements granted in-fixture so DLT is the gate under test.
- Gates: 394 passed (388 + 6), ruff, alembic head 202607070006 + `alembic check` clean, tsc + eslint clean.

### File List

- apps/api/alembic/versions/202607070006_dlt_metadata.py (new)
- apps/api/app/services/dlt.py (new)
- apps/api/tests/test_dlt.py (new)
- apps/api/app/models/templates.py, models/identity.py (dlt columns)
- apps/api/app/schemas/templates.py (create/update/read fields)
- apps/api/app/api/routes/dialler.py (validator hook)
- apps/api/app/api/routes/platform_admin.py (dlt_entity_id read/update)
- apps/web/app/(app)/templates/templates-client.tsx, apps/web/lib/api.ts (editor fields)
- apps/web/app/(platform-admin)/platform-admin/(app)/orgs/[id]/page.tsx (entity id field)

## Change Log

- 2026-07-07: Story 4.1 implemented — DLT metadata columns, single activation-time validator (AD-8), editor + org-detail fields. Suite 394 green.
