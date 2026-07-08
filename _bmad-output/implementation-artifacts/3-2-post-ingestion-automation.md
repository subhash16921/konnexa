---
baseline_commit: 6593f72
---
# Story 3.2: Post-ingestion automation (task + campaign enrolment)

Status: done

## Story

As a sales manager,
I want new leads to automatically become assigned follow-up tasks or campaign recipients,
So that no lead waits for a human to notice it (FR-10, NFR-2).

## Acceptance Criteria

1. **Given** a webhook config with auto-task enabled (title template), **when** a lead is ingested, **then** a Task exists within 5s, assigned round-robin among the org's active agents, linked to the Contact.
2. **Given** a webhook config with campaign enrolment set, **when** a lead is ingested, **then** the Contact becomes a campaign recipient unless (a) its phone is on the org's DNC list or (b) the org lacks the campaign channel's outbound entitlement — checked via `check_entitlement()` — in which case enrolment is skipped and the skip reason is recorded on the stored webhook event.
3. **Given** automation fails (e.g. campaign deleted), **then** the contact is still created and the failure is recorded — ingestion never rolls back on automation errors (NFR-2).
4. Gates: full pytest green, ruff check + format clean.

## Tasks / Subtasks

- [x] Task 1: Automation config schema (AC: 1, 2)
  - [x] Define the `automation` JSONB contract (validated at config create in `schemas/leads.py`, replacing the opaque dict): `{"task": {"enabled": bool, "title": str ≤200}, "campaign_id": uuid-string|null}` — all keys optional; empty dict = no automation. Validate `campaign_id` parses as UUID; title template placeholders `{name}` `{phone}` `{source}` substituted at run time (use safe substitution — unknown placeholders left literal, never KeyError).
  - [x] `POST /v1/leads/webhooks` validates and normalises `automation` through the new model (`LeadAutomation`); stored shape unchanged (3.1 rows with `{}` stay valid).
- [x] Task 2: Automation runner in `services/lead_ingest.py` (AC: 1, 2, 3)
  - [x] `run_automation(db, config, contact, event, e164) -> None`, called from `routes/leads.py` AFTER the ingest commit, wrapped in its own try/except — any failure logs `konnexa.leads.automation_failed`, appends the reason to `event.error`, commits, and never affects the already-returned ingestion result (NFR-2). Runs synchronously in-request (trivially <5s; no queue — AD-9 spirit, no new infra).
  - [x] **Run only when the contact was newly created** (`created=True`): repeat deliveries of a known phone must not spam tasks or re-enrol. Replays never reach automation (3.1 short-circuits before it).
  - [x] Auto-task: `Task(organization_id, contact_id=contact.id, title=rendered ≤220, status="open", priority="normal", assigned_to_user_id=<round-robin>)`. Round-robin: active memberships (`status='active'`, role != 'viewer') ordered by `created_at, id`; pointer = Redis `INCR leads:rr:{org_id}` mod len (fail-open: Redis down → first member; no members → task created unassigned).
  - [x] Campaign enrolment guards, in order: campaign exists in this org and `deleted_at IS NULL` (else record `enrolment_skipped: campaign_missing`); DNC — `dnc_entries` row for (org, e164) (record `enrolment_skipped: dnc`); entitlement — `check_entitlement(db, org_id, f"{campaign.campaign_type}:outbound")` (record `enrolment_skipped: entitlement_missing <service>`); already-recipient — existing `CampaignRecipient` for (campaign, contact) (record `enrolment_skipped: already_enrolled`). All guards pass → insert `CampaignRecipient(status="pending")`.
  - [x] Skip reasons: append to `event.error` (semicolon-joined if multiple), leave `event.status='processed'` and `last_delivery_status='ok'` — ingestion succeeded; the event row is the audit trail (AC 2 wording).
- [x] Task 3: Tests in `tests/test_leads.py` (AC: all)
  - [x] Auto-task: config `automation={"task":{"enabled":true,"title":"Follow up {name}"}}` → new lead → Task exists, title rendered, contact linked, assigned to an active member; two leads → assignments alternate (round-robin proven with 2 members); org with no members → task unassigned; existing-phone delivery → no second task.
  - [x] Enrolment: campaign in org + entitled (org fixture has all grants) → recipient row `pending`; DNC-listed phone → skipped, `event.error` contains `dnc`, contact still created; **entitlement boundary test** (the sixth AD-3 boundary, deferred from 1.2): bare org without `whatsapp:outbound` + whatsapp campaign → no recipient, reason `entitlement_missing whatsapp:outbound` recorded, contact still created; deleted/foreign campaign_id → skipped `campaign_missing`; duplicate delivery of new phone Y after enrolment of X → no duplicate recipient for X.
  - [x] NFR-2: monkeypatch the runner's task-creation to raise → POST still returns 201 with contact id; `event.error` records the failure.
  - [x] Config validation: bad `campaign_id` string → 422 at create; unknown placeholder `{bogus}` in title → stays literal at run time.
- [x] Task 4: Gates (AC: 4)
  - [x] Full pytest, `ruff check app/ alembic/ tests/`, `ruff format --check`.

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context). Auditor verdict: ACCEPT — gates independently re-run (365 pre-fix; post-fix 374).

### Action Items

- [x] [HIGH][blind+edge] Title templates rendered with full `str.format` semantics — `{name:>2000000000}` allocated ~2GB per delivery (admin-settable DoS; truncation ran after the render), `{0}`/`{name!x}`/unbalanced braces raised on every delivery and took campaign enrolment down with them. Fix: regex renderer substituting exactly `{name}/{phone}/{source}` (never raises, no specs, no attribute access) + create-time validator rejecting any other brace token (+ literal-render and 422 tests).
- [x] [MED][edge] `check_entitlement`'s internal failure rollback destroyed the just-added (unflushed) Task and misattributed the note. Fix: task and enrolment steps are isolated — each commits independently inside its own try/except; proven by a test whose fake entitlement check rolls the session back.
- [x] [MED][blind] Synchronous in-request automation meant a Redis outage (3 retries × 5s per command, ×3 commands) pushed webhook responses past vendor timeouts. Fix: `run_automation` now runs as a FastAPI BackgroundTask after the response, opening its own session (ids passed, not ORM objects).
- [x] [MED][blind+edge] Campaign lifecycle ignored: enrolment into completed/cancelled/archived campaigns created forever-pending recipients with NO skip note. Fix: status guard with `enrolment_skipped: campaign_status <s>` (+ test); create endpoint also rejects terminal-status campaigns.
- [x] [MED][blind+edge] `campaign_id` never validated against the org at create — a wrong-org/nonexistent UUID returned 201 and silently bricked enrolment forever. Fix: create endpoint verifies the campaign exists in this org, isn't deleted, isn't finished → 422 (+ test).
- [x] [MED][edge] Junk `campaign_id` shapes in stored rows (int/list) raised DataError and rolled back the whole automation incl. the task. Fix: UUID-parse guard returning `campaign_missing` (+ test proving the task survives).
- [x] [MED][blind] `LeadAutomation`/`LeadAutomationTask` accepted unknown keys — `{"enable": true}` silently disabled automation. Fix: `extra="forbid"` (+ 422 test).
- [x] [LOW][blind] Round-robin: Redis key now expires (90d), outage fallback logs `konnexa.leads.rr_fallback`; [edge] string `"false"` enabled-flag no longer truthy (`is True` gate, + test); [blind] future 4th campaign_type skips with `unknown_service` instead of raising.
- [x] [LOW][auditor] Test nits: direct `already_enrolled` guard test (unreachable via created-gate), skip-path now asserts `processed`/`ok` explicitly, `_tasks` helper ordered.

### Deferred (logged in deferred-work.md)

- Automation is never retried once its event is `processed` — a transient post-commit failure is permanent (trace: `event.error`, visible in 3.3's deliveries view). A reprocess sweep is out of MVP scope.
- Enrolment into a mid-flight ACTIVE voice campaign is dormant (dialler loads its queue once at activation) — pre-existing dialler behavior, not a 3.2 defect.
- `campaign_recipients` lacks a unique (campaign_id, contact_id) constraint — the SELECT guard covers this writer; add the constraint when a second writer (manual enrolment UI) lands.

### Dismissed (by-design)

- Round-robin INCR consumed on rollback (skipped turn) and fairness drift across membership changes — self-healing, negligible at pilot scale.

## Dev Notes

### Architecture guardrails (binding)

- **AD-3**: lead auto-enrolment is the sixth enumerated enforcement boundary — internal caller, so it calls `check_entitlement()` directly (NOT the HTTP dependency); skip is silent-with-record, not a 403 (the external poster isn't the tenant).
- **AD-2**: no ad-hoc entitlement logic — exactly one `check_entitlement(db, org_id, service)` call.
- **NFR-2**: automation is fire-and-forget after ingest commit; its try/except must also guard its own commit (a failed automation commit must not surface).
- **Scope fence**: no queue/worker (in-request is fine), no UI (3.3), no CTWA (3.4). Actually sending campaign messages to the new recipient is the existing campaign engine's job — this story only inserts the recipient row.

### Codebase facts (verified 2026-07-07 @ 6593f72 + story 3.1 working tree)

- 3.1 landed: `LeadWebhook.automation` JSONB (default `{}`, stored opaque), `run` hook point is `routes/leads.py` success branch (after `_finalize_delivery(...,"ok",...)` + commit), `ingest_lead` returns `(201/200, {"contact_id", "created"})` — the route knows `created` and has `config`, `event`, and the payload in scope; `e164` is inside `ingest_lead` — either return it in the body dict internally or re-normalise in the runner (single source: extend `ingest_lead`'s return, don't re-parse).
- `Task` model (models/crm.py:89): title ≤220, status default open via explicit column default, `assigned_to_user_id` nullable FK users.
- `Membership` (models/identity.py): `organization_id`, `user_id`, `role`, `status`; roles owner/admin/supervisor/agent/viewer (core/permissions.py ROLE_HIERARCHY).
- `DNCEntry` (models/dialler.py:43): unique (organization_id, phone); dialler stores E164 phones — compare with the ingest e164 directly.
- `Campaign` (models/templates.py:51): `campaign_type ∈ whatsapp|sms|voice`, soft-delete via `deleted_at`; `CampaignRecipient` (templates.py:92): NO unique (campaign_id, contact_id) constraint — the already-recipient guard must be a SELECT, not an IntegrityError catch.
- Entitlement service ids: `f"{campaign_type}:outbound"` maps exactly onto SERVICE_* constants for all three campaign types.
- Redis: `app.core.redis.get_redis()`; tests use fakeredis via existing autouse pattern — check whether the entitlement fake covers `get_redis` used by lead_ingest (it patches `app.services.entitlements.get_redis` only; the runner needs its own patch or import-level indirection — import `get_redis` inside the function and monkeypatch `app.services.lead_ingest.get_redis` in tests, or add a fixture).
- Tests: `tests/test_leads.py` has `_make_config(db, ...)` + `_post_lead(client, raw, payload)` helpers and org fixture (TEST_ORG_ID, all services granted). For the bare-org entitlement test, mirror `tests/test_entitlement_enforcement.py`'s `bare_org` fixture pattern (org with zero grants).

### Semantics decided during analysis (do not re-litigate)

- Automation only for newly created contacts — dedupe updates and replays never re-trigger (spam prevention; PRD says "lead arrives", and a deduped update is not a new lead).
- Round-robin = all active non-viewer members ordered by (created_at, id); Redis INCR pointer, fail-open to first member; unassigned when org has no members (task still created — visibility beats assignment).
- Skip reasons live on `webhook_events.error`; delivery status stays `ok` (ingestion succeeded).
- In-request synchronous execution — 5s SLA is trivially met; queues are 3.x-scope creep.

### Project structure notes

- MODIFIED only: `app/schemas/leads.py` (LeadAutomation model) · `app/api/routes/leads.py` (call runner post-commit) · `app/services/lead_ingest.py` (runner + round-robin) · `tests/test_leads.py`. No migration (automation column exists), no new deps.

### References

- [Source: epics.md#Story 3.2] · [Source: prd.md#FR-10, #NFR-2] · [Source: ARCHITECTURE-SPINE.md#AD-2, #AD-3]
- [Source: story 3-1 (ingest flow, event.error, config.automation, test helpers)] · [Source: story 1-2 (boundary test shape, bare_org)]

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- Green on first full run after one self-caught fix during implementation (the {phone} placeholder was wired to a bogus expression before tests ran; corrected to the ingest e164).

### Completion Notes List

- `automation` JSONB now has a validated contract (`LeadAutomation` in schemas/leads.py): `{"task": {"enabled", "title"}, "campaign_id"}` — validated at config create (bad campaign_id → 422), normalised via `to_stored()`, 3.1's `{}` rows parse as all-off.
- `run_automation` (services/lead_ingest.py): called from the route AFTER the ingest commit, only for newly created contacts (dedupe updates and replays never re-trigger). Own try/except + own commits — failures log `konnexa.leads.automation_failed`, append to `event.error`, and can never affect the already-returned response (NFR-2). In-request synchronous: 5s SLA trivially met, no new infra.
- Auto-task: title template rendered with safe substitution ({name}/{phone}/{source}; unknown placeholders stay literal), ≤220, linked to contact, `open`/`normal`. Round-robin over active non-viewer memberships ordered (created_at, id) via Redis `INCR leads:rr:{org}` (fail-open to first member; no members → unassigned task).
- Campaign enrolment guards in order: campaign exists in org + not soft-deleted → DNC (org+e164) → `check_entitlement(org, f"{campaign_type}:outbound")` (AD-3's sixth boundary, internal caller, silent-with-record) → not already a recipient (SELECT guard — table has no unique pair constraint). Pass → `CampaignRecipient(status="pending")`. Skip reasons recorded on `webhook_events.error`; delivery status stays `ok`.
- `ingest_lead` now returns (status, body, contact, e164) so the route can hand automation its inputs without re-parsing.
- Tests (13): rendered+assigned task, round-robin alternation (viewer/inactive excluded), unassigned fallback, no-task-on-dedupe, literal unknown placeholder, pending recipient, DNC skip + reason, entitlement-missing skip on a bare org (`entitlement_missing whatsapp:outbound` recorded, ingestion unaffected), deleted-campaign skip, no duplicate recipient, automation crash → 201 + `automation_failed` recorded, create-time campaign_id validation, stored-contract normalisation.
- Gates: 365 passed (352 + 13), ruff check + format clean.

### File List

- apps/api/app/schemas/leads.py (modified — LeadAutomation/LeadAutomationTask contract)
- apps/api/app/services/lead_ingest.py (modified — run_automation, round-robin, enrolment guards, ingest_lead return)
- apps/api/app/api/routes/leads.py (modified — to_stored() at create, post-commit runner call)
- apps/api/tests/test_leads.py (modified — 13 automation tests + fakeredis fixture)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified)

## Change Log

- 2026-07-07: Story 3.2 implemented — validated automation contract, post-commit best-effort runner (auto-task with round-robin + safe title templates; campaign enrolment gated by campaign-exists/DNC/entitlement/already-enrolled with reasons recorded on the webhook event). Suite 365 green.
- 2026-07-07: Applied adversarial code-review findings — safe regex title renderer + placeholder validation (DoS + raise class killed), isolated task/enrolment steps with independent commits, BackgroundTask execution with own session, campaign lifecycle + create-time org validation, junk-shape guards, extra='forbid', round-robin hardening. Suite 374 green (9 net new tests).
