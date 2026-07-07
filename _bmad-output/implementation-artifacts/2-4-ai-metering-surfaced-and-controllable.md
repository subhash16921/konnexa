---
baseline_commit: 21e7a3e
---
# Story 2.4: AI metering surfaced and controllable

Status: done

## Story

As Konnexa staff,
I want per-org AI usage and spend visible with an alert threshold,
So that AI costs stay inside the envelope (FR-8, NFR-5).

## Acceptance Criteria

1. **Given** the Usage panel from Story 1.5, **when** the org has AI activity, **then** it additionally shows MTD/last-month STT minutes, tokens, and estimated ₹ cost from `ai_usage`.
2. **Given** an org crosses ₹2,000 estimated AI spend in a calendar month, **then** a staff alert fires (App Insights-visible WARNING log + email to the staff notification address) **once per org per month**. **Design note:** the epic says "when the daily rollup runs", but the 1.5 rollup is lazy (computed on panel request, cached 24h) — no scheduled job exists. The alert therefore hooks the pipeline's `ai_usage` write, the only place spend increases; strictly more timely than a daily job.
3. **Given** staff disables `ai_assist` for an org, **when** the next call completes (recording callback fires), **then** no pipeline message is enqueued — verified by an explicit revoke-then-webhook test (2.2's bare-org test covers never-entitled; this covers the toggle-off flow incl. cache invalidation).
4. Gates: pytest green (311 baseline + new), ruff/format, `tsc --noEmit` + lint clean.

## Tasks / Subtasks

- [x] Task 1: AI usage in the staff summary (AC: 1)
  - [x] `app/services/usage.py` `_period(...)`: add one grouped query over `AIUsage` (org + created_at range — `ix_ai_usage_org_created` exists for exactly this): `stt_minutes` = `round(coalesce(sum(stt_seconds),0)/60, 1)`, `tokens` = `coalesce(sum(input_tokens+output_tokens),0)`, `cost_inr` = `float(coalesce(sum(cost_estimate),0))` rounded 2dp. Return under `"ai": {...}` in the period dict.
  - [x] **Bump the rollup key to `usage:v2:`** — payload shape change; the versioned key exists precisely so a stale rollup can't fail response validation post-deploy (1.5 review lesson).
  - [x] `platform_admin.py`: `UsagePeriod` schema gains `ai: AIUsagePeriodRead` (`stt_minutes: float, tokens: int, cost_inr: float`).
- [x] Task 2: ₹2,000/month spend alert (AC: 2)
  - [x] `config.py`: `ai_spend_alert_inr: int = 2000` (threshold is policy — settings, not a constant).
  - [x] `app/services/ai_notes.py`: after the `finally` block's successful usage commit, call `_maybe_fire_spend_alert(db, org_uuid)` wrapped in its own try/except — alerting must NEVER affect the pipeline outcome (NFR-2).
  - [x] `_maybe_fire_spend_alert`: MTD sum of `ai_usage.cost_estimate` (UTC month start — reuse the month math shape from usage.py); if `>= settings.ai_spend_alert_inr`, claim the once-per-month flag via Redis `set(f"ai-spend-alert:{org_id}:{YYYY-MM}", 1, nx=True, ex=45*86400)` — NX makes exactly-once atomic; TTL outlives the month. If claimed: `log.warning("konnexa.ai.spend_alert org=%s mtd_inr=%s threshold=%s", ...)` (stable message = the App Insights alert-rule hook; the Azure-side alert rule itself is deploy-time config, note in PR) **and** best-effort email via a new `send_ai_spend_alert` in `app/services/email.py` (follow the `_send` pattern; to `settings.approval_notification_email`; `_send` already no-ops without SMTP config). Redis failure → skip silently (fail-open; a missed alert is tolerable, a broken pipeline is not).
- [x] Task 3: Web Usage panel AI rows (AC: 1)
  - [x] `orgs/[id]/page.tsx`: `UsagePeriod` interface gains `ai`; render three rows (AI · STT minutes / AI · tokens / AI · est. cost ₹) **only when either period has activity** (matches the panel's voice-row convention — orgs without AI see the 1.5 panel unchanged).
- [x] Task 4: Toggle-off test (AC: 3)
  - [x] `test_ai_notes.py`: entitled org (fixture) → revoke ai_assist the way staff PATCH does (`set_entitlements(db, org, {"ai_assist": False})` + commit + `invalidate_entitlements(org)`) → POST the recording webhook → assert nothing enqueued/queued.
- [x] Task 5: Tests + gates (AC: 1, 2, 4)
  - [x] Usage: seed `ai_usage` rows both months (+ cross-org decoy, 1.5 pattern) → exact `ai` numbers per period; rollup caches under v2.
  - [x] Alert: pipeline runs crossing the threshold → exactly one warning log + one email across repeated runs (mock `email.send_ai_spend_alert` at the ai_notes seam; fakeredis carries the NX flag); below threshold → nothing; Redis down → pipeline still succeeds.
  - [x] Full pytest, ruff/format, tsc, lint.

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context). Auditor verdict: ACCEPT — all 4 ACs, AD-9/NFR-2/AD-2 verified, gates independently re-run (317 pre-fix; baseline 311 confirmed via stash).

### Action Items

- [x] [HIGH][blind+auditor] Staff usage reads ran with an empty RLS GUC — platform tokens carry no org claim, `messages`/`calls`/`ai_usage` all have ENABLE+FORCE policies, and no BYPASSRLS grant exists anywhere in the repo, so the whole Usage panel (a latent 1.5 posture this story extends) likely reads zeros on migrated DBs. Fix: `get_org_usage` now calls `set_org_context(db, org.id)` after the 404 guard — staff is explicitly inspecting that org, so scoping the transaction to it is both correct and RLS-compliant. **Must be verified on DEV** (the standing "verify usage in DEV" item now has a concrete hypothesis + fix).
- [x] [MED][blind+edge] Tenant-controlled org names were interpolated unescaped into staff email HTML and the subject header (phishing + MIME header-injection vectors) — a pattern inherited from the older approval/invite/reject emails. Fix: `_safe()` sanitizer (html.escape + CR/LF strip) applied to the new alert email AND the three sibling emails; direct test proves escaping, header safety, recipient, and the org-detail URL.
- [x] [MED][blind+edge+auditor] Web panel dereferenced `usage.mtd.ai` unguarded — an old API build serving the new web build during a deploy window would white-screen the org detail page. Fix: `ai` optional in the type, zero-defaults at render; visibility condition now also includes `cost_inr > 0` (a failed run can carry STT cost with zero tokens and unknown duration — spend must never hide).
- [x] [LOW][blind] `ai_spend_alert_inr = 0` alerted every org at ₹0 instead of disabling. Fix: `<= 0` = explicit off switch (+ test).
- [x] [LOW][blind] The alert email linked to a panel served from a ≤24h rollup that could contradict the alert. Fix: email copy tells staff to hit Refresh.
- [x] [LOW][auditor] Test strength: toggle-off test now primes the entitlement cache before revoking (proves invalidation defeats the 300s cache, not just a cold one); the once-per-month test asserts exactly one `konnexa.ai.spend_alert` WARNING (the App Insights hook) alongside the single email; `send_ai_spend_alert` itself now has direct coverage.

### Deferred (logged, owned — deferred-work.md)

- Test harness cannot exercise RLS (schema via `create_all` — no policies; superuser connection bypasses FORCE) — tenancy is proven by policy review + explicit org filters, not tests. An alembic-driven test schema with a non-superuser role is a harness project; DEV verification is the practical check meanwhile.
- Month-boundary edge: a threshold crossing whose last spend-write lands seconds before midnight but whose alert check runs after computes the new month's MTD — that crossing never alerts. Rare; the panel still shows the spend; revisit only if observed.

### Dismissed (by-design)

- Redis NX claim consumed before delivery (SMTP down/unset → that month's email lost; log line survives): the documented at-most-once posture — the WARNING log is the primary channel, email is best-effort. A Redis flush can conversely re-alert once; equally tolerable for a staff notification.

## Dev Notes

### Architecture guardrails (binding)

- **AD-9**: aggregation queries + the existing daily rollup ONLY — no counter tables, no event stream, no scheduled job. The alert is a side-effect of the pipeline's own write, not new infrastructure.
- **NFR-2/NFR-5**: alerting is best-effort everywhere (Redis NX fail-open, email fail-soft, own try/except) — it can never fail a pipeline run.
- **AD-2**: the toggle-off path needs no new code — 2.2's enqueue gate calls `check_entitlement` which reads post-invalidation state; this story only proves it.

### Codebase facts (verified 2026-07-07 @ 21e7a3e)

- `usage.py`: `_period(db, org_id, start, end)` returns `{"messages", "call_minutes"}`; `_month_starts` does the UTC month math; cache key builder at `_cache_key` (`usage:v1:` — bump it); fail-open on all Redis trouble.
- `AIUsage` (`models/ai.py`): `stt_seconds Numeric(10,2) | None`, `input_tokens/output_tokens int`, `cost_estimate Numeric(10,2) | None`, `created_at`; index `ix_ai_usage_org_created`.
- Email: `app/services/email.py` `_send(to, subject, html)` — no-ops without `SMTP_PASSWORD`, logs success/failure; staff address = `settings.approval_notification_email`.
- Pipeline hook point: `ai_notes.py` `finally` block ends with `db.commit()` inside a try/except — the alert call goes after that commit, inside its own guard, so a failed usage write never double-fires and a failed alert never rolls anything back.
- Entitlement staff-revoke flow: `set_entitlements` + `invalidate_entitlements` (`services/entitlements.py:198,143`) — the test must invalidate like `platform_admin.py`'s PATCH does, or the 300s cache TTL masks the toggle.
- Web panel: `orgs/[id]/page.tsx` Usage section ~line 400; `UsagePeriod` interface ~line 57; voice-row conditional rendering pattern at ~line 418.
- Test seams: `test_usage.py` has the fakeredis-for-usage autouse pattern + exact-count fixtures; `test_ai_notes.py` has the webhook + pipeline fixtures (STT/LLM mocked). Suite baseline 311.

### Semantics decided during analysis (do not re-litigate)

- Alert on spend-write, not a scheduled job (AC-2 note) — no scheduler exists and AD-9 forbids inventing one for this.
- Exactly-once via Redis SET NX per `{org}:{YYYY-MM}`; fail-open. A restart/cache-flush could re-alert once — tolerable for a staff email.
- Alert compares against `ai_usage.cost_estimate` sums (metering estimates, same numbers the panel shows — one truth).
- Email recipient = the existing staff notification address; a dedicated alerts address is config, not code.
- Tokens shown as one combined number (input+output) — the panel is an invoicing aid, not an engineering dashboard; the split lives in the DB.

### Project structure notes

- Modified: `app/services/usage.py` · `app/services/ai_notes.py` · `app/services/email.py` · `app/core/config.py` · `app/api/routes/platform_admin.py` · web `orgs/[id]/page.tsx` · `tests/test_usage.py` · `tests/test_ai_notes.py`.
- No migration (index exists), no new routes, no new deps.

### References

- [Source: epics.md#Story 2.4] · [Source: prd.md#FR-8, #NFR-5] · [Source: ARCHITECTURE-SPINE.md#AD-9, #AD-6]
- [Source: story 1-5 (usage service/panel/rollup + versioned-key lesson)] · [Source: story 2-2 (ai_usage semantics, pipeline finally block)] · [Source: story 1-3 (set_entitlements + invalidation flow)]

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- One ruff import-sort fix; one test helper fix (Response vs json) — otherwise green on first runs.
- 1.5's existing usage tests pass unchanged (assertions are per-key); the schema's new required `ai` field is always produced by the service.

### Completion Notes List

- `usage.py` `_period` gains one aggregate over `ai_usage` (org+created_at range — `ix_ai_usage_org_created` serves it): `ai: {stt_minutes (1dp), tokens (in+out), cost_inr (2dp)}`. Rollup key bumped to `usage:v2:` (payload shape change — the versioned-key lesson from the 1.5 review, applied).
- `UsagePeriod` schema + web panel: three AI rows (STT minutes / tokens / est. ₹) rendered only when either period has activity — orgs without AI see the 1.5 panel unchanged.
- Spend alert: `settings.ai_spend_alert_inr = 2000`; `_maybe_fire_spend_alert` runs after a successful usage commit inside its own guard (alerting can never affect the pipeline). MTD sum over `ai_usage.cost_estimate` (UTC month); once-per-org-per-month via Redis `SET NX` (`ai-spend-alert:{org}:{YYYY-MM}`, 45d TTL); on claim: stable WARNING log line `konnexa.ai.spend_alert ...` (the App Insights alert-rule hook — Azure-side rule is deploy config, noted for the PR) + best-effort email (`send_ai_spend_alert` → staff notification address; `_send` no-ops without SMTP config). Redis failure → skip silently.
- AC-3 toggle-off proven end-to-end: `set_entitlements(ai_assist=False)` + `invalidate_entitlements` (exactly the platform PATCH flow) → recording webhook → recording fields still land, nothing enqueued.
- Tests (6): exact AI sums per period with cross-org decoy; rollup key is v2; alert fires exactly once across two threshold-crossing runs; below threshold → nothing; Redis down → pipeline still completes, no alert crash; toggle-off webhook.
- Gate: 317 green (311 + 6), ruff/format clean, tsc + lint clean.
- Deploy note for the PR: create the App Insights alert rule keyed on `konnexa.ai.spend_alert` (email action group) — code-side hook is live either way via the email path.

### File List

- apps/api/app/services/usage.py (modified — ai aggregate, v2 key)
- apps/api/app/services/ai_notes.py (modified — spend-alert hook)
- apps/api/app/services/email.py (modified — send_ai_spend_alert)
- apps/api/app/core/config.py (modified — ai_spend_alert_inr)
- apps/api/app/api/routes/platform_admin.py (modified — AIUsagePeriodRead)
- apps/web/app/(platform-admin)/platform-admin/(app)/orgs/[id]/page.tsx (modified — AI rows)
- apps/api/tests/test_usage.py (modified — 2 tests)
- apps/api/tests/test_ai_notes.py (modified — 4 tests)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified)
- _bmad-output/implementation-artifacts/deferred-work.md (modified — review deferrals)

## Change Log

- 2026-07-07: Story 2.4 implemented — AI usage in the staff panel (MTD/last-month STT minutes, tokens, est. ₹ from ai_usage; rollup v2), ₹2,000/month spend alert (once per org per month, WARNING log + staff email, fires on spend-write), toggle-off proven end-to-end. Suite 317 green.
- 2026-07-07: Applied adversarial code-review findings — staff usage RLS scoping (the HIGH: platform tokens have no org context, panel would read zeros under FORCE RLS; fix must be DEV-verified), tenant-string sanitizer across all four org emails, deploy-skew-safe panel rendering + cost-row visibility, threshold-0 off switch, Refresh note in the alert email, strengthened tests (cache-primed toggle-off, single-WARNING assertion, direct email coverage). Suite 319 green.
