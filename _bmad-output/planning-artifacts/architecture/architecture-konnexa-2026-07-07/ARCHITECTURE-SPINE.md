---
name: 'Konnexa MVP — Built to Billable'
type: architecture-spine
purpose: build-substrate
altitude: feature
paradigm: 'layered monolith (routes → services → models) with async side-band workers'
scope: 'PRD FR-1..FR-17 delta on the existing deployed Konnexa platform'
status: final
created: '2026-07-07'
updated: '2026-07-07'
binds: [FR-1, FR-2, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-17]
sources: ['../../prds/prd-konnexa-2026-07-07/prd.md', 'docs/index.md']
companions: []
---

# Architecture Spine — Konnexa MVP (Built to Billable)

## Design Paradigm

**Layered monolith, ratified from the existing codebase** `[ADOPTED]`: `apps/api/app/api/routes/` (HTTP) → `app/services/` (domain logic) → `app/models/` (SQLAlchemy) with `app/workers/` as the async side-band (Service Bus consumers; dev fallback = FastAPI BackgroundTasks). All MVP features are new modules inside this structure — no new services, repos, or runtimes.

```mermaid
graph TD
  R[routes/*] --> S[services/*]
  S --> M[models/*]
  R --> D[api/deps.py<br/>auth + entitlement deps]
  S --> W[workers/* via Service Bus]
  W --> S
  S -.never.-> R
  M -.never.-> S
```

## Invariants & Rules

### AD-1 — One monolith, existing layering `[ADOPTED]`
- **Binds:** all
- **Prevents:** feature-shaped microservices; logic leaking into route handlers
- **Rule:** every FR lands as routes + service + models inside `apps/api/app`; route handlers stay thin (validate → call service → shape response).

### AD-2 — Entitlements: one table, one dependency, fail-closed
- **Binds:** FR-1..FR-4, and every enforced endpoint
- **Prevents:** each endpoint inventing its own check; fail-open billing leaks
- **Rule:** `org_entitlements` table (org_id, `service`, granted, effective_at). Service ids are exactly `voice:inbound | voice:outbound | sms:inbound | sms:outbound | whatsapp:inbound | whatsapp:outbound | ai_assist`. One service-level function `check_entitlement(org_id, service)` is the sole implementation; the FastAPI dependency `require_entitlement(service)` wraps it for HTTP boundaries, and internal callers (worker pipelines, lead auto-enrolment) call it directly. Reads served from Redis key `ent:{org_id}` invalidated on every platform-admin write; any read failure ⇒ deny.

### AD-3 — Enforcement boundary enumeration
- **Binds:** FR-2, FR-4, FR-10
- **Prevents:** gaps (an unenforced path) and double-enforcement drift
- **Rule:** the enforced actions are exactly: outbound message create, outbound call create, voice token mint, campaign activation, dialler session start, lead auto-enrolment. Denial envelope: HTTP 403 `{"error": "entitlement_missing", "service": "<id>"}`. The web UI never enforces — it renders state read from the `entitlements` field added to `GET /v1/organizations/me`.

### AD-4 — AI call notes: async, event-driven, fail-silent
- **Binds:** FR-5..FR-8, NFR-2
- **Prevents:** AI latency blocking ACW; two hydration mechanisms
- **Rule:** pipeline triggers from the existing call-completion callback paths by enqueuing message type `ai_call_notes` on the workflows queue (dev: BackgroundTask). Worker: recording → `TranscriptionProvider` → LLM → one `call_ai_notes` row (call_id PK/FK, summary, suggested_disposition, task_draft JSONB, status, language, latency_ms). ACW hydrates only by polling `GET /v1/calls/{id}/ai-notes`. **The worker writes only `call_ai_notes` — it never creates Tasks, sets dispositions, or touches Calls**; the ACW confirm action is the sole writer of those, identical to the manual flow. Every failure path degrades to "no AI notes" — never an error surfaced into the call flow.

### AD-5 — Provider bindings: STT open, LLM fixed-but-configurable
- **Binds:** FR-5, FR-6
- **Prevents:** blocking the build on a provider bake-off; hard-coded model ids
- **Rule:** STT is called only through the `TranscriptionProvider` interface; the concrete provider is selected by a bake-off story (criteria: Hinglish accuracy, ₹/min, ≤20s for 5-min call) — this spine does not bind it. Summarization uses the official Anthropic Python SDK; model id comes from settings (default `claude-haiku-4-5` per the approved cost envelope); stable prompt prefix is cache-marked; disposition/task extraction uses structured output.

### AD-6 — AI tenant isolation and metering
- **Binds:** FR-6, FR-8, NFR-1, NFR-5
- **Prevents:** cross-org data in prompts; unmetered spend
- **Rule:** the prompt assembly function accepts exactly two inputs — one call's transcript and that org's disposition codes — and has no other data access. Every pipeline run writes one `ai_usage` row (org_id, call_id, stt_seconds, input_tokens, output_tokens, cost_estimate). `ai_assist` entitlement is checked at pipeline entry, not at ACW render.

### AD-7 — Lead webhook: token-authenticated, raw-stored, RLS-scoped
- **Binds:** FR-9..FR-11, NFR-1
- **Prevents:** a second auth scheme; silent lead loss; duplicate contacts
- **Rule:** `lead_webhooks` config table (org_id, name, token_hash — sha256, raw shown once — field_mapping JSONB, automation JSONB). `POST /v1/leads/inbound` authenticates by bearer-token lookup, sets the RLS org context from the resolved config, stores the raw body to `webhook_events` (`provider='lead_webhook'`; idempotency key = caller event id, else body hash), and upserts contacts through the existing `uq_contact_channel` constraint. CTWA attribution is a parse step inside the existing inbound WhatsApp handler (stamp `contact.source` + referral metadata) — not a new pipeline.

### AD-8 — DLT gating: one validator
- **Binds:** FR-12
- **Prevents:** compliance checks scattered across send paths
- **Rule:** `templates` gain `dlt_template_id` + `dlt_header` (nullable); `organizations` gain `dlt_entity_id`. Exactly one validator function in the campaigns service hard-blocks activating an `sms` campaign whose template lacks `dlt_template_id`.

### AD-9 — Usage counters: aggregation, not events
- **Binds:** FR-17, FR-8
- **Prevents:** premature event-pipeline build
- **Rule:** staff-facing usage = aggregation queries over `messages`/`calls`/`ai_usage`, cached as a daily rollup (Redis, 24h TTL). No new event stream in v1.

### AD-10 — Migration discipline `[ADOPTED]`
- **Binds:** all schema changes
- **Prevents:** the known `ck_` prefix-doubling break on fresh DBs
- **Rule:** one Alembic migration per feature area, `YYYYMMDDNNNN_description.py`; check-constraint drops use raw `DROP CONSTRAINT IF EXISTS` SQL.

## Consistency Conventions

| Concern | Convention |
| --- | --- |
| New tables | UUID PK (with `gen_random_uuid()` server default) + created/updated timestamps + `organization_id` FK + RLS policy — **except pre-auth/config-plane tables** (`org_entitlements` follows the `memberships`/`invites` exemption: written pre-auth, read without tenant GUC; its single reader filters by org id explicitly) |
| Entitlement service ids | `channel:direction` strings + `ai_assist`; never enums in Postgres — check constraints, per platform norm |
| Tokens/secrets | sha256 at rest, raw returned once (`lead_webhooks.token_hash` follows `invites`/`password_tokens`); provider keys in per-env Key Vault via pydantic-settings |
| Errors | existing `http_exception_handler` envelope; new machine-readable codes: `entitlement_missing`, `dlt_template_unregistered` |
| Async jobs | Service Bus workflows queue message types (`org_provision` exists; add `ai_call_notes`); dev fallback BackgroundTask — same as existing pattern |
| Telemetry | App Insights via existing OpenTelemetry setup; new pipelines log with correlation IDs; counters named `konnexa.ai.*`, `konnexa.leads.*` |
| Money | Cost estimates stored as numeric INR (`Numeric(10,2)`); token/second counts stored raw — ₹ conversion computed at display |
| Quality | ruff (line 100), bandit, pytest ≥65% floor; entitlement-denial paths get explicit tests; e2e harness keeps Twilio creds blanked |

## Stack

Seed — existing platform stack unchanged (FastAPI 0.115 / SQLAlchemy 2.0 / Next.js 15 / Azure per `docs/index.md`). Additions:

| Name | Version |
| --- | --- |
| anthropic (Python SDK) | latest at implementation (pin in pyproject) |
| Claude model (summarization) | `claude-haiku-4-5` via settings, swappable |
| STT provider | **deferred** — bake-off story (AD-5) |

## Structural Seed

New modules (cold-start truth; code owns it after):

```
apps/api/app/
  api/routes/  entitlements.py (staff), leads.py, ai_notes.py (GET only)
  services/    entitlements.py, ai_notes.py, transcription.py (interface + providers), lead_ingest.py, dlt.py
  models/      entitlements.py (OrgEntitlement), ai.py (CallAINote, AIUsage), leads.py (LeadWebhook)
  workers/     ai_notes_worker.py (consumer)
apps/web/      settings entitlement panel, ACW pre-fill hydration, lead-webhook config UI
apps/website/  pricing.html
docs/onboarding/  dlt-runbook.md, whatsapp-sender-runbook.md, number-procurement-india.md
```

## Deferred (named, not decided)

STT provider binding (bake-off story) · WhatsApp flow state machine (first post-MVP epic) · plan objects & payment gateway · event-based usage metering · email channel plumbing · multi-region · voice-AI anything (see brief addendum).
