---
baseline_commit: e48b4a4
---
# Story 5.2: Seed content for new sales-team orgs

Status: done

## Story

As an org owner,
I want my new org pre-loaded with sales templates, dispositions, and tags,
So that my team sends its first follow-up within minutes (FR-15).

## Acceptance Criteria

1. **Given** org creation (console or self-serve), **when** provisioning completes, **then** the org owns editable copies of: a WhatsApp/SMS sales template pack (intro, follow-up, site-visit/demo confirmation, re-engagement), sales disposition codes (interested / callback / not interested / wrong number / DNC — DNC-flagged code triggers DNC), and 2–3 default tags ✅
2. **And** seeding is idempotent (re-provisioning never duplicates) and covered by tests ✅
3. **And** existing orgs are not retroactively seeded ✅ (creation-path only; no backfill)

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

### Completion Notes List

- `app/services/seeds.py` `seed_org_defaults(db, org_id)`: 8 templates (4 intents × whatsapp+sms, `{{variable}}` placeholders, org-owned drafts), 5 disposition codes (`dnc` has `triggers_dnc=True` → existing dialler flow adds to DNC list; `interested` default; `callback` retry 60min×3), 3 tags (Hot lead/Follow up/Customer). Flushes only — caller's transaction owns the commit, so a failed org create can never leave orphan seeds.
- Idempotency: per-category guards (templates/dispositions seeded only when the org has none; tags insert only missing pack names under uq_tags_org_name) — re-provisioning never duplicates, customised orgs never touched.
- Wired into BOTH creation paths: `auth.register` (after trial grants) and platform console `POST /internal/platform/orgs` (after membership).
- Tests (5): full pack shape incl. dnc/default/retry semantics, idempotent re-run, custom-content preservation, no retroactive seeding, console-path seeding via platform login.
- Existing `test_dialler.py` auth fixture now strips seeded codes (those tests exercise disposition CRUD from empty; seeding behavior lives in test_seeds.py).
- Gates: 399 passed (394 + 5), ruff/format, tsc + eslint clean.

### File List

- apps/api/app/services/seeds.py (new)
- apps/api/tests/test_seeds.py (new)
- apps/api/app/api/routes/auth.py (seed call)
- apps/api/app/api/routes/platform_admin.py (seed call)
- apps/api/tests/test_dialler.py (fixture strips seeds)

## Change Log

- 2026-07-07: Org seeding implemented on both creation paths with idempotency guards. Suite 399 green.
