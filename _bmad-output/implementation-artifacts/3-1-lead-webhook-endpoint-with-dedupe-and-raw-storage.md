---
baseline_commit: 6593f72
---
# Story 3.1: Lead webhook endpoint with dedupe and raw storage

Status: done

## Story

As an org admin,
I want an authenticated URL that turns any external POST into a contact,
So that my website forms and Zapier/Pabbly flows feed my CRM without CSV (FR-9, realizes UJ-3).

## Acceptance Criteria

1. **Given** the migration runs, **then** a `lead_webhooks` table exists (org_id + RLS, name, token_hash sha256, field_mapping JSONB, automation JSONB, timestamps); creating a config returns the raw token exactly once.
2. **Given** `POST /v1/leads/inbound` with a valid bearer token and a new phone, **when** processed, **then** RLS context is set from the resolved org; a Contact + channel rows are created (phone recorded as both `voice` and `whatsapp` channel values); Lead Source recorded as `webhook:<name>`; response 201 with contact id. **And** the raw body is stored in `webhook_events` (provider `lead_webhook`) with idempotency on caller event id, else body hash — a replay returns the original result without duplicating.
3. **Given** an existing phone, **when** the same endpoint receives it, **then** the existing Contact is updated (mapped fields merged into metadata), response 200, no duplicate (uq_contact_channel respected).
4. **Given** an invalid token / malformed payload, **then** 401 / 422 with field errors respectively, and the raw body is still stored for debugging.
5. Gates: full pytest green (baseline at 6593f72), ruff check + format clean.

## Tasks / Subtasks

- [x] Task 1: Migration + model (AC: 1)
  - [x] `alembic/versions/202607070004_lead_webhooks.py` (revises `202607070003`): create `lead_webhooks` — `id` UUID PK `gen_random_uuid()`, `organization_id` FK organizations CASCADE not null, `name` String(120) not null, `token_hash` String(64) not null UNIQUE (`uq_lead_webhooks_token_hash` — it's the auth lookup key), `field_mapping` JSONB not null server_default `'{}'`, `automation` JSONB not null server_default `'{}'`, `last_delivery_at` DateTime(tz) nullable, `last_delivery_status` String(40) nullable, created/updated timestamps. Index on `organization_id`. Unique `(organization_id, name)` = `uq_lead_webhooks_org_name`.
  - [x] RLS in the same migration, **channel_accounts split-policy pattern** (see Dev Notes — a plain FOR ALL policy breaks token resolution): ENABLE+FORCE; `FOR SELECT USING (true)`; INSERT/UPDATE/DELETE tenant-scoped with the standard `_POLICY_EXPR`.
  - [x] `app/models/leads.py`: `LeadWebhook` (UUIDPrimaryKeyMixin, TimestampMixin, Base) mirroring the DDL (JSONB defaults `dict`, metadata-style naming not needed here). Import it in `app/models/__init__.py` so `Base.metadata.create_all` in conftest sees it.
- [x] Task 2: Config-create endpoint (AC: 1)
  - [x] `app/api/routes/leads.py`, router `prefix="/leads", tags=["leads"]`; register in `main.py` with `prefix="/v1"` next to the other routers.
  - [x] `POST /v1/leads/webhooks` — deps: `require_role("owner", "admin")` + `get_organization_id` + `get_db`. Body: `name` (1–120 chars), optional `field_mapping` dict, optional `automation` dict (opaque passthrough this story — validated/used by 3.2). Generate token via `generate_url_token()` (core/security.py); persist hash only; 201 response: `{id, name, url, token, field_mapping, automation, created_at}` where `url` = `settings.api_base_url.rstrip("/") + "/v1/leads/inbound"` and `token` is the raw value — returned exactly once, never retrievable again. Duplicate (org, name) → 409.
- [x] Task 3: Ingestion service (AC: 2, 3, 4)
  - [x] `app/services/lead_ingest.py`. Public entry `ingest_lead(db, config: LeadWebhook, payload: dict) -> tuple[int, dict]` (status_code, response body) plus a resolver `resolve_webhook(db, raw_token) -> LeadWebhook | None` doing `hash_url_token(raw)` → lookup by `token_hash` (works pre-tenant-context thanks to the open SELECT policy).
  - [x] Field mapping semantics: `field_mapping` maps **payload key → target**, targets: `phone`, `name`, `given_name`, `family_name`, `email`, anything else → `contact.metadata[target]`. Empty mapping = identity defaults: accept payload keys `phone`/`mobile`/`phone_number` for phone, `name`/`full_name` for name, `email` for email. Unmapped extra payload keys are NOT copied (raw body is already stored — metadata stays curated).
  - [x] Phone: required. Normalise with `normalise_phone(raw, "IN")` from `app/services/contact_import.py` (E164). Missing/unparseable → 422 `{"detail": [{"loc": ["phone"], "msg": ...}]}`-shaped field errors (match FastAPI validation envelope via HTTPException detail list).
  - [x] Contact upsert: look up `ContactChannel` by (org, `voice`, e164) **or** (org, `whatsapp`, e164) — first hit wins. Miss → create Contact (`display_name` = mapped name or e164, `lifecycle_stage="lead"`, `source=f"webhook:{config.name}"`, email + custom fields into `metadata_`) + **two** ContactChannel rows (`voice` primary, `whatsapp` non-primary) → 201 `{"contact_id": ..., "created": true}`. Hit → merge mapped fields into `metadata_` (email included; do NOT overwrite `display_name` or `source` on existing contacts; JSONB mutation: reassign a new dict — `contact.metadata_ = {**contact.metadata_, **updates}` — in-place mutation is not change-tracked), and if only one of the two channel rows exists, add the missing one guarded by IntegrityError-tolerant flush → 200 `{"contact_id": ..., "created": false}`.
  - [x] Update `config.last_delivery_at`/`last_delivery_status` on every delivery (success/`invalid`/`error`) — 3.3's list UI reads these.
- [x] Task 4: Inbound endpoint (AC: 2, 3, 4)
  - [x] `POST /leads/inbound` in `routes/leads.py`, **no auth deps** — bearer token IS the auth. Read `Authorization: Bearer <raw>` (also accept `?token=` query param fallback for form vendors that can't set headers). Parse JSON body; non-JSON/undecodable → 422 (still store raw text under `{"_raw": <text>}`).
  - [x] Flow (mirror `webhooks.py` `twilio_messaging` structure, `SessionLocal()` not `get_db` — conftest rebinds it): resolve config → if none: store `webhook_events` row (provider=`lead_webhook`, `event_type="lead.inbound"`, `organization_id=None`, event id = body hash) then 401. If resolved: `set_org_context(db, config.organization_id)` **before any tenant-scoped write**, store raw body with `organization_id=config.organization_id`, then `ingest_lead(...)`, commit once.
  - [x] Idempotency: `provider_event_id` = `str(payload.get("event_id") or payload.get("id"))` if present, else `sha256(canonical_json(body)).hexdigest()` (sort_keys, separators). Scope it per-config: prefix with `f"{config.id}:"` so two orgs posting identical bodies never collide on `uq_webhook_provider_event` (provider is fixed `lead_webhook`). Duplicate (IntegrityError on flush → rollback, re-select the stored event): re-run the pure mapping on the request payload and return the existing contact via the same channel lookup — 200, same contact id, nothing written (replay returns the original result without duplicating).
  - [x] 422 path stores the raw body first (status stays `received`, set `error` text), then raises — AC 4 demands the debug trail. Wrap ingest in try/except: unexpected errors → mark event `failed` + error text, 500; never lose the raw row (flush the event before ingest so the later rollback can't discard it — commit event separately if needed).
- [x] Task 5: Tests — new `tests/test_leads.py` (AC: all)
  - [x] Config create: 201 returns raw token once + URL; token_hash (not raw) in DB; second create same name → 409; agent role → 403; GET-again impossibility is structural (no read endpoint returns token).
  - [x] New phone: 201, contact + exactly 2 channel rows (`voice` + `whatsapp`, same e164), `source == "webhook:<name>"`, metadata carries mapped email/custom fields, webhook_events row provider=`lead_webhook` with org id.
  - [x] Existing phone (seed contact with a `whatsapp` channel only): 200, no new contact, metadata merged, missing `voice` channel row added, uq respected.
  - [x] Replay: same body twice → second response 200 with same contact id, exactly one webhook_events row, exactly one contact; distinct `event_id` values → two events.
  - [x] Invalid token → 401 + raw row stored with NULL org; missing phone → 422 field error + raw row stored; malformed JSON → 422.
  - [x] Phone normalisation: `"098765 43210"` posted → channel_value `+919876543210`.
  - [x] Cross-org isolation: config of org A cannot ingest into org B (token resolves to A; contact lands in A only).
- [x] Task 6: Gates (AC: 5)
  - [x] `cd apps/api && ruff check . && ruff format --check . && pytest -q` — full suite green (baseline 319 at 6593f72 + new), no regressions in test_webhooks/test_contacts.

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context). Auditor verdict: ACCEPT — all ACs verified, gates independently re-run (339 pre-fix; post-fix 352).

### Action Items

- [x] [HIGH][blind+edge] Failed delivery permanently poisoned its idempotency key — the raw event row commits before ingest, so a transient 500/422 followed by a vendor retry (same event_id/body) hit the unique constraint and was answered with a fabricated 422; the lead was lost forever. Fix: status-aware duplicates — `processed` → true replay (zero writes); `failed` → retry re-runs ingestion against the existing event row. Covered by an explicit retry-after-422-then-succeed test.
- [x] [HIGH][blind+edge] Generic payload `id` hijacked the idempotency key — vendors send constant form/page ids, so every lead after the first was dropped as a replay (and the replay answer leaked the first submitter's contact_id). Fix: only the explicit `event_id` key is honored; `id` is ignored. Falsy-`event_id` handling now `is None`-based.
- [x] [HIGH][blind+edge] Unauthenticated unbounded raw storage — no rate limit or size cap while the invalid-token path persists attacker bodies. Fix: 256KB body cap (413, nothing stored) + `@limiter.limit("120/minute")` (matching auth.py's public-endpoint pattern).
- [x] [HIGH][blind+edge] Concurrent first-time deliveries for one phone left a committed zero-channel orphan contact invisible to future dedupe. Fix: `_ensure_channels` reports ownership; a created contact that lost every channel race is deleted and the delivery merges onto the winning contact (test simulates the stale-read race).
- [x] [MED][blind] Anonymous catch-all `POST /v1/webhooks/{provider}` could pre-squat `lead_webhook` idempotency keys, swallowing future genuine deliveries as replays. Fix: catch-all rejects `provider='lead_webhook'` with 404 (+ test).
- [x] [MED][blind] Leads merged into soft-deleted contacts and vanished (200 to the vendor, invisible in the UI). Fix: matching a soft-deleted contact revives it (`deleted_at=NULL`, logged `konnexa.leads.contact_revived`) — re-submission is re-engagement (+ test).
- [x] [MED][edge] Contacts known only via an `sms` channel row produced duplicates — lookup now spans voice/whatsapp/sms (+ test).
- [x] [MED][edge] A `field_mapping` with no `phone` target passed create then 422'd every delivery. Fix: config-create validator requires a phone target in non-empty mappings and rejects duplicate targets (+ tests).
- [x] [MED][edge] A foreign `Authorization: Bearer` header (vendor-injected) blocked the `?token=` fallback. Fix: header token tried first, query token second; `bearer` scheme match now case-insensitive (+ tests).
- [x] [MED][edge] Caller event ids >143 chars were truncated into collision range — ids >120 chars are sha256-hashed instead (+ collision test).
- [x] [LOW][blind] `lead_webhooks` SELECT policy narrowed from `USING (true)` to `org-match OR no-tenant-context` — tenant-context sessions can no longer read other orgs' configs (migration amended pre-deploy).
- [x] [LOW][blind+edge] 422 deliveries stayed `status='received'` forever — `invalid` and `error` both mark the event `failed` now (a future sweeper must not re-chew known-bad payloads); success clears `error`.
- [x] [LOW][blind] Create route mislabeled any IntegrityError as a name conflict — 409 now only for `uq_lead_webhooks_org_name` (via psycopg diag), everything else surfaces as 500.
- [x] [LOW][edge] Non-object JSON bodies (arrays) got a misleading "phone is required" — explicit "body must be a JSON object" error (+ test).

### Deferred (logged in deferred-work.md)

- Token lifecycle (revoke/rotate/list) — Story 3.3 scope by plan; until then a leaked token needs DB surgery.
- `?token=` query credential appears in ingress/App Insights URL logs — mitigate in 3.3 (docs prefer header; consider rotation).
- Form-encoded (`application/x-www-form-urlencoded`) bodies are stored raw but rejected — revisit if a real vendor needs it (3.3 setup snippets are JSON).

### Dismissed (by-design)

- `default_region="IN"` phone parsing — identical to CSV import; India-first product norm.
- `given_name`/`family_name` not updated on existing contacts — metadata-only merge is the AC 3 contract (first-touch attribution stays stable).

## Dev Notes

### Architecture guardrails (binding)

- **AD-7**: bearer-token lookup → RLS context from resolved config → raw body to `webhook_events` (`provider='lead_webhook'`, idempotency = caller event id else body hash) → upsert through existing `uq_contact_channel`. No second auth scheme, no new pipeline.
- **AD-1**: route stays thin (parse/auth-resolve/respond); mapping+upsert logic lives in `services/lead_ingest.py`.
- **AD-10**: ONE migration for this feature area (`202607070004_lead_webhooks.py`), table + RLS policies together.
- **NFR-1**: token sha256 at rest, raw shown once (`generate_url_token` in `core/security.py:16` is the existing invites/password_tokens pattern — reuse, don't reinvent).
- **NFR-6**: log ingest outcomes with the config id; counter naming `konnexa.leads.*` (a `log.info("konnexa.leads.ingested ...")`-style stable line suffices — no new telemetry infra).
- **Scope fence**: automation JSONB is stored but NOT executed — task/campaign automation is Story 3.2; config list/revoke/deliveries UI+API is 3.3; CTWA is 3.4. Do not build ahead.

### Critical RLS decision (do not "simplify" this)

The epic AC says "org_id + RLS", but a naive FOR ALL policy (202606290001 pattern) **breaks the endpoint**: token resolution happens *before* any org context exists, so the SELECT would return zero rows and every request would 401. Use the **channel_accounts split-policy precedent** (`202606290003`): `FOR SELECT USING (true)` + tenant-scoped INSERT/UPDATE/DELETE. Token hashes are not sensitive routing data (sha256, unreversible), matching the channel_accounts rationale. `webhook_events` itself has NO RLS (deliberate, per 202606290001 header comment) — inserting the raw row with `organization_id=None` on the 401 path works today; keep using `_store_webhook`-style flush-with-IntegrityError-catch semantics but write your own small helper in lead_ingest (webhooks.py's `_store_webhook` hardcodes `provider="twilio"`; do not modify shared Twilio code for this).

### Codebase facts (verified 2026-07-07 @ 6593f72)

- `webhook_events` (models/ops.py:13): unique `(provider, provider_event_id)` = `uq_webhook_provider_event`; `provider_event_id` String(180) — sha256 hex (64) + UUID prefix (37) fits; status check constraint `received|processed|failed`; `raw_payload` JSONB not null.
- `Contact` (models/crm.py:13): `display_name` required String(180); `source` String(80) nullable — `webhook:<name>` with name ≤120 could overflow 80 chars → **cap config name impact: truncate source to 80** or validate name ≤ 72; choose validate-at-create (name ≤ 72 chars) and note it in the schema description. `metadata_` maps to column "metadata". No email column — email lives in metadata (platform norm).
- `ContactChannel` (crm.py:39): check constraint `channel_type IN ('voice','sms','whatsapp')`; `uq_contact_channel` = (organization_id, channel_type, channel_value).
- `normalise_phone(raw, default_region="IN")` (services/contact_import.py:138) → E164 or None. Reuse it — CSV import and webhook must agree on normalisation or dedupe silently breaks.
- RLS plumbing: `set_org_context(db, org_id)` (db/session.py:112) mid-transaction; webhooks.py:194-242 (`twilio_messaging`) is the canonical resolve-then-scope flow to mirror.
- Auth deps: `get_organization_id`, `get_current_user` (api/deps.py); `require_role(*roles)` (core/permissions.py:20) — roles here are `owner|admin|supervisor|agent|viewer`.
- `settings.api_base_url` exists (used at webhooks.py:157) for building the public URL.
- Router registration: main.py:156-176; add `leads.router` with `prefix="/v1"`.
- Tests: conftest binds `SessionLocal` to the test engine (conftest.py:33-38) — endpoint code using `SessionLocal()` directly is test-visible; `TEST_ORG_ID`/`ORG_HEADERS` fixtures; per-test truncation autouse; rate limiter disabled autouse; suite baseline **319**. Auth'd-user fixtures: see `tests/test_tags.py`/`test_members.py` for the login/token pattern to drive `require_role` endpoints.
- Test DB has no RLS policies (`create_all`, superuser) — tenancy is proven by explicit org filters + the policy DDL in the migration; the cross-org test asserts behaviour, not RLS (known harness limitation, deferred-work.md).

### Semantics decided during analysis (do not re-litigate)

- Replay result: recompute the contact from the duplicate request's own payload (deterministic mapping) — no result-storage column added to `webhook_events`.
- Idempotency key is scoped per-config (`{config.id}:{event-id-or-body-hash}`) — global scoping would let one org's delivery shadow another's.
- Both `voice` + `whatsapp` channel rows per PRD assumption (§FR-9); `voice` is primary.
- Existing-contact updates merge into `metadata` only — display_name/source are first-touch attribution and stay stable (epic AC: "mapped fields merged into metadata").
- `automation` accepted and stored now (schema stability for 3.3 UI + 3.2 executor) but inert.
- Query-param token fallback accepted (form vendors without header support); document header as primary.
- `last_delivery_at/_status` columns land now (cheap, avoids a second migration in 3.3).

### Project structure notes

- NEW: `alembic/versions/202607070004_lead_webhooks.py` · `app/models/leads.py` · `app/api/routes/leads.py` · `app/services/lead_ingest.py` · `tests/test_leads.py` · (optional) `app/schemas/leads.py` for the create/response models — schemas dir is the platform norm for request/response bodies.
- MODIFIED: `app/models/__init__.py` (import LeadWebhook) · `app/main.py` (router).
- No web changes (3.3), no new deps (`phonenumbers` already in pyproject via contact_import).

### Previous story intelligence (Epic 1/2 carry-overs)

- Migration lint: CI lints `alembic/` — run ruff on the new migration file locally (e83ecd2 was a fix for exactly this miss).
- Fresh-DB check-constraint gotcha (AD-10): naming_convention doubles `ck_` prefixes — this migration adds CHECKs via `sa.UniqueConstraint`/inline only; no constraint drops, so no raw SQL needed.
- Tenant-controlled strings into staff-facing HTML must be escaped (2.4 review) — not applicable this story (no email/HTML), but webhook `name` will reach the 3.3 UI: keep server-side length/charset validation now (name: 1–72 chars, strip control chars).
- Route handlers opening `SessionLocal()` directly (webhook pattern) bypass the `get_db` override but conftest rebinds SessionLocal — safe, verified by existing test_webhooks.py.
- Commit style: `feat(leads): <summary> (Story 3.1)` matching 21e7a3e/3f47876.

### References

- [Source: epics.md#Story 3.1, #Additional Requirements (AD-7 line)] · [Source: prd.md#FR-9, #NFR-1, #NFR-2] · [Source: ARCHITECTURE-SPINE.md#AD-7, #Consistency Conventions, #Structural Seed]
- [Source: apps/api/app/api/routes/webhooks.py (resolve→scope→store flow)] · [Source: alembic/versions/202606290003 (split RLS policy)] · [Source: app/core/security.py (token pattern)] · [Source: app/services/contact_import.py (normalise_phone)]

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- One ruff import-sort fix on `models/leads.py`; otherwise 20/20 new tests green on first run, full suite green on first run.
- Design fix during implementation: `_ensure_channels` uses a `begin_nested()` savepoint (not `db.rollback()`) around the channel insert — a mid-transaction rollback on a uq_contact_channel race would have discarded the freshly created contact.

### Completion Notes List

- Migration `202607070004_lead_webhooks`: table (UUID PK, org FK, name, token_hash sha256 UNIQUE, field_mapping/automation JSONB, last_delivery_at/_status, timestamps, uq (org,name)) + split RLS policies (open SELECT for pre-tenant-context token resolution — the channel_accounts precedent; tenant-scoped writes). Single alembic head confirmed.
- `POST /v1/leads/webhooks` (owner/admin): creates config via `generate_url_token()`; raw token + inbound URL returned exactly once; (org,name) duplicate → 409. Name capped at 72 chars so `webhook:<name>` fits contacts.source(80).
- `POST /v1/leads/inbound` (bearer token IS the auth; `?token=` fallback): resolve config → `set_org_context` → raw body committed to `webhook_events` (provider `lead_webhook`) BEFORE ingest so no failure path can lose the debug trail → mapped upsert through uq_contact_channel. Per-config idempotency key (`{config.id}:{event_id|body-hash}`); replay recomputes the original result from the duplicate's own payload — 200, same contact id, zero writes. 401/422 paths still store raw. Delivery health (`last_delivery_at/_status`) stamped on every delivery for 3.3's UI.
- `services/lead_ingest.py`: field mapping (payload key → target; phone/name/given/family to columns, everything else to metadata; default key aliases when mapping empty), `normalise_phone` reuse (E164, IN), dual voice+whatsapp channel rows (voice primary), metadata-only merge on existing contacts (first-touch display_name/source preserved), savepoint-guarded channel insert.
- `automation` JSONB stored but inert (3.2 executes it) — scope fence respected.
- Tests (20): config create/409/403/name-length, new-lead full assertions (2 channels, source, metadata, processed event), default mapping, E164 normalisation, query-param token, existing-phone merge + missing-channel backfill, replay/idempotency (body-hash + caller event id ×2), 401-stores-raw, missing/unparseable phone 422 + raw kept, malformed JSON 422, delivery-health stamping, cross-org isolation ×2.
- Gates: 339 passed (319 baseline + 20), ruff check + format clean (incl. alembic/), alembic single head.

### File List

- apps/api/alembic/versions/202607070004_lead_webhooks.py (new)
- apps/api/app/models/leads.py (new)
- apps/api/app/schemas/leads.py (new)
- apps/api/app/services/lead_ingest.py (new)
- apps/api/app/api/routes/leads.py (new)
- apps/api/tests/test_leads.py (new)
- apps/api/app/db/base.py (modified — register LeadWebhook)
- apps/api/app/main.py (modified — leads router)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified)

## Change Log

- 2026-07-07: Story 3.1 implemented — lead_webhooks table + split RLS, config-create endpoint (raw token once), public inbound endpoint (bearer-token auth, raw-stored on every path, per-config idempotency, E164 dedupe via uq_contact_channel, dual voice+whatsapp channels, metadata-only merge on existing contacts). Suite 339 green.
- 2026-07-07: Applied adversarial code-review findings — status-aware retry (failed deliveries no longer poison their idempotency key), explicit-event_id-only dedupe, 256KB cap + rate limit on the public endpoint, zero-channel race self-heal, catch-all provider guard, soft-delete revival, sms-channel dedupe, mapping validation at create, header/query token precedence, narrowed SELECT RLS policy, terminal event statuses, precise 409. Suite 352 green (13 new tests).
