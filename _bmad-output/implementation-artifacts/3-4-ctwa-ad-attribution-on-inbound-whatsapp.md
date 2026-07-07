---
baseline_commit: 6593f72
---
# Story 3.4: CTWA ad attribution on inbound WhatsApp

Status: done

## Story

As a sales manager,
I want leads from click-to-WhatsApp ads attributed to the ad automatically,
So that I know which ads produce conversations (FR-11, realizes UJ-3).

## Acceptance Criteria

1. **Given** an inbound WhatsApp message carrying Twilio referral parameters, **when** the existing inbound handler processes it, **then** the created/updated Contact gets Lead Source `ctwa` and the referral payload (ad id, headline, source URL) persisted in Contact and Conversation metadata.
2. **Given** a CTWA-originated contact, **when** viewed in contact detail, **then** the ad attribution is displayed.
3. **Given** inbound messages without referral data, **then** behavior is unchanged (regression tests green).
4. Gates: full pytest green, ruff clean, `tsc --noEmit` + `next lint` clean.

## Tasks / Subtasks

- [x] Task 1: Conversation metadata column (AC: 1)
  - [x] Migration `202607070005_conversation_metadata.py` (revises `202607070004`): `conversations` gains `metadata` JSONB NOT NULL server_default `'{}'::jsonb`. No RLS change (table already covered). Model: `Conversation.metadata_` mapped to column "metadata" (mirror `Contact.metadata_` in crm.py:32).
- [x] Task 2: Referral parse step in the existing inbound handler (AC: 1, 3) — AD-7: "a parse step inside the existing inbound WhatsApp handler — not a new pipeline"
  - [x] In `webhooks.py` `twilio_messaging` (~line 216, after `_find_or_create_contact` / `_find_or_open_conversation`): collect referral fields generically — `referral = {k.removeprefix("Referral").lower(): v for k, v in form.items() if k.startswith("Referral") and v}` (Twilio sends `ReferralSourceId` ad id, `ReferralHeadline`, `ReferralSourceUrl`, `ReferralSourceType`, `ReferralBody`, `ReferralCtwaClid`, media fields — capture whatever arrives; the raw form is already in webhook_events).
  - [x] Only when `is_whatsapp` and `referral` non-empty: stamp `contact.source = "ctwa"` **only if contact.source is empty/None** (first-touch attribution — never overwrite `webhook:<name>`/`csv`/manual); merge `{"ctwa": referral}` into `contact.metadata_` and `conversation.metadata_` (dict-reassign, not in-place — JSONB change tracking). A repeat referral message updates the metadata (latest ad wins) but source stays first-touch.
  - [x] No referral params → zero behavior change (guard the whole block).
- [x] Task 3: Contact detail attribution display (AC: 2)
  - [x] Contacts API read schema: confirm `metadata` is returned by GET /v1/contacts/{id} (`schemas/contacts.py`) — add it if absent (it feeds the display).
  - [x] `contacts-client.tsx` ContactDetail (~line 841; source row ~937): when `contact.source === "ctwa"` and `contact.metadata?.ctwa`, render an "Ad attribution" block under Source: headline, ad/source id, source URL (clickable, `rel="noopener"`), source type. Muted styling per existing detail rows.
- [x] Task 4: Tests + gates (AC: all)
  - [x] `tests/test_webhooks.py`: inbound WhatsApp POST with `ReferralSourceId/ReferralHeadline/ReferralSourceUrl` → contact.source == "ctwa", `contact.metadata_["ctwa"]` carries the three fields, conversation.metadata_ too; same message WITHOUT referral fields → source stays None, metadata untouched (regression); referral on a contact that already has `source="webhook:x"` → source unchanged, metadata still stamped; SMS (non-whatsapp) with stray Referral params → ignored.
  - [x] Full pytest, ruff (incl. alembic/), `cd apps/web && npx tsc --noEmit && npm run lint`.

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context; combined 3.3+3.4 batch). Auditor verdict: ACCEPT (incl. independent smoke test of the metadata API seam) — post-fix suite 388.

### Action Items

- [x] [HIGH][blind+edge] `ReferralSourceUrl` rendered as a clickable href with no scheme check — `javascript:`/`data:` URLs (ad-creative-controlled; unsigned in DEV) executed in the agent's session on click. Fix: only `http(s)://` values are rendered as links; plus capture-side hardening below.
- [x] [HIGH][edge] Contacts list cache-hit responses silently blanked `metadata` — the cache stores dumps keyed "metadata" but re-validation only accepted `validation_alias="metadata_"`, so attribution vanished on every second list load. Fix: `AliasChoices("metadata_", "metadata")` + a cache-hit round-trip test (hermetic FakeRedis override).
- [x] [MED][blind+edge] Attribution was invisible for exactly the contacts the backend deliberately stamps (gate required `source === "ctwa"`, but webhook/CSV-sourced contacts keep their source while metadata is stamped). Fix: gate on `metadata.ctwa` alone.
- [x] [MED][blind+edge] Metadata was last-touch under a first-touch source — a second ad click silently rewrote which ad acquired the lead/thread. Fix: `ctwa` block is now first-touch on both Contact and Conversation (+ test).
- [x] [LOW][edge+blind] Referral capture hardened: allowlisted param set (bare `Referral` key and unknown params dropped), values capped at 512 chars, `source == ""` (deliberately blanked) no longer reclassified to `ctwa` (+ tests for all three).

### Dismissed (by-design)

- Existing open conversation receives the (first) ad's attribution — the ad-referred message genuinely landed in that thread; with first-touch semantics nothing is ever swapped.
- `conversations.metadata` is write-only this story (no inbox display) — the column exists for FR-11 persistence; surfacing is future UI work.
- `server_default` on the migration vs client-side model default — matches the platform's existing contacts.metadata posture.
- `ContactRead.metadata` in list responses visible to all org roles — org-internal data, needed by the detail panel which hydrates from the list payload.

## Dev Notes

### Architecture guardrails (binding)

- **AD-7**: CTWA is a parse step in the EXISTING handler — no new endpoint, queue, or service; the raw webhook row (already stored by `_store_webhook`) is the audit trail.
- **AD-10**: one migration; additive nullable-with-default column only (no constraint drops — no raw SQL needed).
- **AC 3 is a hard regression gate**: the referral block must be strictly additive; existing `test_webhooks.py` inbound tests must pass untouched.

### Codebase facts (verified 2026-07-07, working tree)

- Handler: `app/api/routes/webhooks.py::twilio_messaging` lines ~171-251 — form parsed at top; `is_whatsapp` flag exists (line ~189); contact + conversation objects in scope after lines 216-225; single `db.commit()` at line ~242 covers the added stamps.
- `Contact.metadata_` exists (crm.py:32, column "metadata"); `Contact.source` String(80) nullable. `Conversation` has NO metadata column yet (verified messaging.py:50-78) — Task 1 adds it.
- JSONB mutation rule (3.1 lesson): reassign `obj.metadata_ = {**(obj.metadata_ or {}), ...}` — in-place mutation is not change-tracked.
- Contact read schema: check `app/schemas/contacts.py` for a `metadata` field before assuming the UI gets it.
- Web: `contacts-client.tsx` (1833 lines) — ContactDetail component ~841, source row ~937; existing muted row styling to copy.
- Tests: `test_webhooks.py` has the inbound WhatsApp fixtures (channel account seeding + form POST to `/v1/webhooks/twilio`); signature validation is off in tests (`twilio_validate_webhooks` false locally).
- Migration heads: 202607070004 is current head (3.1). Test schema comes from `create_all` — the new model column is enough for tests; the migration is for real DBs.

### Semantics decided during analysis (do not re-litigate)

- `source = "ctwa"` is first-touch only — an existing webhook/csv/manual source is never overwritten; metadata.ctwa is always refreshed (latest ad wins for context, attribution stays honest).
- Referral fields captured generically (`Referral*` prefix) rather than a hard-coded trio — Twilio's exact set varies; the AC's three fields are asserted in tests, extras ride along.
- Voice/SMS legs never stamp ctwa (WhatsApp-only guard).

### Project structure notes

- NEW: `apps/api/alembic/versions/202607070005_conversation_metadata.py`.
- MODIFIED: `apps/api/app/models/messaging.py` (+metadata_) · `apps/api/app/api/routes/webhooks.py` (parse step) · maybe `apps/api/app/schemas/contacts.py` (+metadata) · `apps/web/app/(app)/contacts/contacts-client.tsx` (attribution block) · `apps/api/tests/test_webhooks.py`.

### References

- [Source: epics.md#Story 3.4] · [Source: prd.md#FR-11] · [Source: ARCHITECTURE-SPINE.md#AD-7, #AD-10]
- [Source: story 3-1 (JSONB reassign lesson, first-touch source semantics)] · [Source: webhooks.py twilio_messaging (insertion point)]

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- All gates green on first run (26 webhook+contact tests, then full suite).

### Completion Notes List

- Migration `202607070005_conversation_metadata`: additive `conversations.metadata` JSONB NOT NULL default `{}`; `Conversation.metadata_` mapped in messaging.py (Contact pattern). Single head confirmed.
- Parse step inside `twilio_messaging` (AD-7 — no new pipeline): WhatsApp-only guard; `Referral*` form params captured generically (lowercased, prefix-stripped keys under `metadata.ctwa`); `contact.source = "ctwa"` first-touch only (webhook:/csv/manual never overwritten; metadata always refreshed); dict-reassign for JSONB change tracking; covered by the handler's existing single commit. No referral → byte-identical behavior.
- `ContactRead` now exposes `metadata` (validation_alias `metadata_` — SQLAlchemy reserves `.metadata`; JSON key unchanged).
- Web: `AdAttribution` block in the contact-detail info grid (renders only when `source === "ctwa"` and `metadata.ctwa` present): headline, source type + ad id, clickable source URL (`rel="noopener noreferrer"`). `Contact` type gains optional `metadata`.
- Tests (4): referral stamps contact + conversation (ad id/headline/url asserted); no-referral inbound unchanged (source None, empty metadata, message stored — AC 3 regression); existing `webhook:website` source preserved while metadata stamps; SMS with stray Referral params ignored.
- Gates: 383 passed (379 + 4), alembic single head, ruff clean, `tsc --noEmit` + `next lint` clean.

### File List

- apps/api/alembic/versions/202607070005_conversation_metadata.py (new)
- apps/api/app/models/messaging.py (modified — Conversation.metadata_)
- apps/api/app/api/routes/webhooks.py (modified — CTWA parse step)
- apps/api/app/schemas/contacts.py (modified — ContactRead.metadata)
- apps/api/tests/test_webhooks.py (modified — 4 CTWA tests)
- apps/web/lib/api.ts (modified — Contact.metadata)
- apps/web/app/(app)/contacts/contacts-client.tsx (modified — AdAttribution block)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified)

## Change Log

- 2026-07-07: Story 3.4 implemented — conversations.metadata migration, generic Referral* capture in the existing inbound WhatsApp handler (first-touch ctwa source, metadata on Contact + Conversation), contact-detail Ad attribution display. Suite 383 green; tsc+lint clean.

- 2026-07-07: Applied code-review findings — http(s)-only attribution links, referral param allowlist + value caps, first-touch ctwa metadata, cache-alias fix (AliasChoices) with round-trip test, blank-source preservation. Suite 388 green.
