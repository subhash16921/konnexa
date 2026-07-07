---
stepsCompleted: [1, 2, 3]
inputDocuments:
  - _bmad-output/planning-artifacts/prds/prd-konnexa-2026-07-07/prd.md
  - _bmad-output/planning-artifacts/prds/prd-konnexa-2026-07-07/addendum.md
  - _bmad-output/planning-artifacts/architecture/architecture-konnexa-2026-07-07/ARCHITECTURE-SPINE.md
  - _bmad-output/planning-artifacts/briefs/brief-konnexa-2026-07-07/brief.md
---

# Konnexa MVP (Built to Billable) - Epic Breakdown

## Overview

This document provides the complete epic and story breakdown for the Konnexa MVP, decomposing the PRD (FR-1..17, NFR-1..7) and Architecture Spine (AD-1..10) into implementable stories. The platform core is already built and deployed; these epics cover only the built-to-billable delta.

## Requirements Inventory

### Functional Requirements

FR-1: Entitlement storage per Org — six Services (`channel:direction`) + AI Assist; console-created orgs default all-off; self-serve trial = whatsapp in+out + voice outbound, 14 days, 2 seats.
FR-2: Server-side enforcement at action boundaries — 403 `entitlement_missing`, fail-closed, no provider call on denial.
FR-3: Platform-admin entitlement management — org detail toggles, audited, effective immediately.
FR-4: Tenant-visible entitlement state — Settings display; disabled affordances explain; nav hidden when whole channel absent.
FR-5: Recording-to-transcript pipeline — provider-agnostic interface; Hindi/Hinglish/English; skip-silent when no recording.
FR-6: Summary + disposition suggestion + task draft — ≤4-line English summary; disposition only from org's codes; ≤20s target for 5-min call; single-org prompt isolation.
FR-7: ACW pre-fill UX — editable AI pre-fills, one-tap clear, identical save semantics, graceful absence.
FR-8: AI metering and controls — per-org STT minutes + tokens; staff-visible monthly cost; ai_assist toggle stops pipeline; alert at ₹2,000/org/month.
FR-9: Per-Org lead webhook endpoint — named configs, hashed token, field mapping, dedupe by phone, raw payload stored, idempotency.
FR-10: Post-ingestion automation — auto-task (round-robin) and/or campaign enrolment; respects DNC + entitlements.
FR-11: CTWA referral capture — inbound WhatsApp referral metadata → contact.source `ctwa` + metadata on Contact and Conversation.
FR-12: DLT metadata — dlt_template_id + dlt_header on templates, dlt_entity_id on orgs; hard-block unregistered SMS campaign activation.
FR-13: Onboarding runbooks — DLT, WhatsApp sender, India number procurement; in docs/onboarding/, linked from console.
FR-14: Pricing page — Starter ₹499 / Sales Pro ₹999 / Omni ₹1,499 per seat/month + usage pass-through; pilot CTA; no checkout.
FR-15: Seed templates and defaults — sales template pack, sales disposition codes, default tags; org-owned copies on creation.
FR-16: Customer Zero live — Konnexa org fully entitled, ≥1 real campaign end-to-end pre-launch, friction log.
FR-17: Per-Org usage summary for staff — MTD + last-month message/call/seat/AI counters, ±2% of provider numbers.

### NonFunctional Requirements

NFR-1: Tenancy isolation — RLS on all new tables; single-org AI prompts; org-scoped hashed webhook tokens.
NFR-2: Fail-safe degradation — AI and lead automation failures never block core flows.
NFR-3: Enforcement latency — entitlement checks ≤10ms p95.
NFR-4: Compliance posture — DLT gating; DNC regression-covered; existing recording-consent posture (review deferred).
NFR-5: Cost guardrails — ≤₹3/call AI target; ₹2,000/org/month alert.
NFR-6: Observability — App Insights telemetry + correlation IDs for new pipelines.
NFR-7: Quality bar — pr-validate green; entitlement-denial tests; e2e Twilio creds stay blanked.

### Additional Requirements

- Brownfield: no starter template — all work lands in the existing layered monolith (AD-1); routes thin, logic in services.
- Single `check_entitlement()` implementation; HTTP dependency wraps it; internal callers call it directly; Redis `ent:{org_id}` cache invalidated on admin write; fail-closed (AD-2/AD-3).
- Enforced actions enumerated: outbound message create, outbound call create, voice token mint, campaign activation, dialler session start, lead auto-enrolment (AD-3).
- AI pipeline async via Service Bus `ai_call_notes` message (dev: BackgroundTask); worker writes ONLY `call_ai_notes`; ACW confirm is sole Task/disposition writer; ACW hydrates by polling GET /v1/calls/{id}/ai-notes (AD-4).
- STT behind `TranscriptionProvider`; provider chosen by bake-off story (Hinglish accuracy, ₹/min, ≤20s); LLM = Anthropic SDK, model from settings (default claude-haiku-4-5), cached prompt prefix, structured output (AD-5).
- `ai_usage` row per pipeline run; prompt assembly takes exactly (transcript, org disposition codes) (AD-6).
- Lead webhook: `lead_webhooks` config table, bearer-token auth, RLS context from resolved org, raw body → webhook_events provider='lead_webhook', dedupe via uq_contact_channel; CTWA = parse step in existing inbound handler (AD-7).
- One DLT validator function in campaigns service (AD-8).
- Usage counters = aggregation queries + daily Redis rollup; no event pipeline (AD-9).
- One Alembic migration per feature area; raw DROP CONSTRAINT IF EXISTS for check-constraint drops (AD-10).
- Conventions: new tables UUID PK + timestamps + organization_id + RLS; tokens sha256 raw-once; money as Numeric(10,2) INR; error codes `entitlement_missing`, `dlt_template_unregistered`; counters `konnexa.ai.*` / `konnexa.leads.*`.

### UX Design Requirements

No standalone UX contract — existing product UI patterns govern. UI-bearing stories (Settings entitlement panel, ACW pre-fill, lead-webhook config, pricing page) follow existing shadcn/Tailwind component conventions in `apps/web`. The ACW pre-fill is the only novel interaction surface; its story carries explicit UX acceptance criteria.

### FR Coverage Map

FR-1: Epic 1 — Entitlement storage + trial defaults
FR-2: Epic 1 — Fail-closed enforcement at action boundaries
FR-3: Epic 1 — Platform-admin entitlement management
FR-4: Epic 1 — Tenant-visible entitlement state
FR-5: Epic 2 — Recording-to-transcript pipeline
FR-6: Epic 2 — Summary/disposition/task generation
FR-7: Epic 2 — ACW pre-fill UX
FR-8: Epic 2 — AI metering and controls
FR-9: Epic 3 — Lead webhook endpoint
FR-10: Epic 3 — Post-ingestion automation
FR-11: Epic 3 — CTWA referral capture
FR-12: Epic 4 — DLT metadata + activation gating
FR-13: Epic 4 — Onboarding runbooks
FR-14: Epic 5 — Pricing page
FR-15: Epic 5 — Seed templates and defaults
FR-16: Epic 5 — Customer Zero live
FR-17: Epic 1 — Per-Org usage summary for staff

## Epic List

### Epic 1: Sell What's Built — Entitlements & Billing Visibility
Konnexa staff can make any org billable in minutes: grant exactly the Services sold, the platform enforces them fail-closed, tenants see what they have, and staff see the usage numbers that drive each month's invoice.
**FRs covered:** FR-1, FR-2, FR-3, FR-4, FR-17

### Epic 2: AI Call Notes — Agents Stop Typing
Agents on AI-entitled orgs get their After-Call Work pre-filled: summary, suggested disposition, drafted follow-up task — from Hindi/Hinglish/English calls — with per-org metering and a pipeline that can never block a call.
**FRs covered:** FR-5, FR-6, FR-7, FR-8

### Epic 3: Leads Flow In — Webhook & Ad Attribution
Org admins connect any lead source (website forms, Zapier/Pabbly, Meta bridge) to a secure webhook that creates deduped contacts with automation (task/campaign), and click-to-WhatsApp ad leads arrive attributed automatically.
**FRs covered:** FR-9, FR-10, FR-11

### Epic 4: Compliant Channels in India
SMS campaigns are DLT-safe by construction (hard-block on unregistered templates) and every org can be taken from approved to live channels using tested runbooks.
**FRs covered:** FR-12, FR-13

### Epic 5: Go to Market — Pricing, Seeds & Customer Zero
The pricing page is live, a new sales-team org is productive in minutes from seeded content, and Konnexa itself has run a real campaign end-to-end on production.
**FRs covered:** FR-14, FR-15, FR-16

## Epic 1: Sell What's Built — Entitlements & Billing Visibility

Konnexa staff can make any org billable in minutes: grant exactly the Services sold, the platform enforces them fail-closed, tenants see what they have, and staff see the usage numbers that drive each month's invoice.

### Story 1.1: Entitlement storage and the single check function

As a platform operator,
I want every Org to carry a stored Entitlement matrix with one shared check function,
So that what an org is allowed to do is data, not code, and every enforcement point gives the same answer.

**Acceptance Criteria:**

**Given** a fresh database
**When** the Alembic migration runs
**Then** an `org_entitlements` table exists (UUID PK, organization_id FK + RLS policy, `service` string, `granted` bool, `effective_at`, timestamps) with a unique constraint on (organization_id, service)
**And** `service` values are constrained to `voice:inbound|voice:outbound|sms:inbound|sms:outbound|whatsapp:inbound|whatsapp:outbound|ai_assist` via check constraint.

**Given** an org created by platform staff via the console
**When** creation completes
**Then** all seven services default to not granted.

**Given** an org created through self-serve registration
**When** registration completes
**Then** `whatsapp:inbound`, `whatsapp:outbound`, `voice:outbound` are granted with a 14-day effective window and seat_limit=2.

**Given** any caller invokes `check_entitlement(org_id, service)`
**When** the Redis cache key `ent:{org_id}` is present
**Then** the answer is served from cache without a DB read
**And** when Redis is unavailable or the record is unreadable, the function returns deny (fail-closed) and logs a warning.

### Story 1.2: Fail-closed enforcement at the six action boundaries

As a platform operator,
I want the API to reject actions an org hasn't paid for,
So that entitlements have teeth and nothing unpaid ever reaches Twilio.

**Acceptance Criteria:**

**Given** an org without `sms:outbound`
**When** `POST /v1/conversations/messages` is called with an SMS payload
**Then** the response is 403 `{"error":"entitlement_missing","service":"sms:outbound"}`
**And** no Twilio API call is made and nothing is queued or persisted as a message.

**Given** the six enumerated boundaries (outbound message create, outbound call create, voice token mint, campaign activation, dialler session start, lead auto-enrolment)
**When** the corresponding entitlement is missing
**Then** each denies with the same envelope, verified by one test per boundary
**And** all six use `require_entitlement(service)` (HTTP) or `check_entitlement()` (internal) — grep confirms no ad-hoc checks.

**Given** an entitled org
**When** the same actions are performed
**Then** behavior is byte-identical to pre-entitlement behavior (regression suite green)
**And** p95 added latency from the check is ≤10ms in the test harness.

### Story 1.3: Platform-admin entitlement management

As Konnexa staff,
I want to toggle any org's Services and seat limit from the org detail page,
So that I can make an org billable in minutes and every change is auditable (realizes UJ-1).

**Acceptance Criteria:**

**Given** the platform-admin org detail page
**When** staff views it
**Then** an Entitlements panel shows all seven services with granted state, effective dates, and the seat limit.

**Given** staff toggles a service
**When** the change is saved
**Then** the API (`PATCH /platform/orgs/{id}/entitlements`) persists it, invalidates `ent:{org_id}`, and the org's next action reflects the change without re-login
**And** a `platform_audit_logs` entry records actor, org, service, before → after.

**Given** a staff member with the `sales` role
**When** they attempt an entitlement change
**Then** it is denied (admin-only) `[platform_admin role required]`.

### Story 1.4: Tenants can see what they're subscribed to

As an org owner,
I want Settings to show my active Services and the UI to explain what's unavailable,
So that my team isn't confused by missing features and I know what to ask Konnexa for.

**Acceptance Criteria:**

**Given** an authenticated tenant user
**When** `GET /v1/organizations/me` is called
**Then** the response includes an `entitlements` map of the seven services with granted state.

**Given** an org without any messaging service
**When** an agent loads the app
**Then** the Inbox nav item is hidden; with partial messaging (e.g. WhatsApp only), compose affordances for the missing channel are disabled with tooltip "SMS is not part of your subscription — contact Konnexa".

**Given** inbound messages arrive on a non-entitled channel
**When** an agent opens the conversation
**Then** the thread is readable but the reply composer is disabled with the upgrade prompt (decided 2026-07-07).

### Story 1.5: Usage counters for invoicing

As Konnexa staff,
I want month-to-date and last-month usage per org,
So that manual invoices are accurate without touching the database (FR-17).

**Acceptance Criteria:**

**Given** the platform-admin org detail page
**When** staff opens the Usage panel
**Then** it shows MTD and last-month: outbound messages by channel, inbound messages by channel, call minutes by direction, active seats
**And** values come from aggregation queries over `messages`/`calls` cached in a daily Redis rollup (24h TTL), no event pipeline.

**Given** a month of known test traffic
**When** counters are compared with Twilio console numbers
**Then** they agree within ±2%.

## Epic 2: AI Call Notes — Agents Stop Typing

Agents on AI-entitled orgs get their After-Call Work pre-filled: summary, suggested disposition, drafted follow-up task — from Hindi/Hinglish/English calls — with per-org metering and a pipeline that can never block a call.

### Story 2.1: Transcription provider interface and bake-off

As the builder,
I want STT behind a `TranscriptionProvider` interface with a decided default provider,
So that the pipeline is buildable now and the provider is swappable later (AD-5).

**Acceptance Criteria:**

**Given** the services layer
**When** the story completes
**Then** a `TranscriptionProvider` interface exists (input: recording URL + org context; output: transcript text, language, duration, cost estimate) with at least two candidate implementations behind settings.

**Given** a set of ≥5 representative recordings (Hindi, Hinglish, English; phone-quality audio)
**When** the bake-off script runs both providers
**Then** a decision record lands in the architecture memlog naming the default provider with measured accuracy notes, ₹/min, and latency vs the ≤20s/5-min-call target.

**Given** the chosen provider errors or times out
**When** transcription is attempted
**Then** the pipeline records a failed status and stops silently (no retry storm; max 1 retry), per NFR-2.

### Story 2.2: AI pipeline worker and call_ai_notes persistence

As an agent,
I want completed calls to produce AI notes automatically in the background,
So that my wrap-up is ready by the time I reach the ACW screen (realizes UJ-2).

**Acceptance Criteria:**

**Given** a call completes with a recording on an org with `ai_assist`
**When** the existing call-completion callback fires
**Then** an `ai_call_notes` message is enqueued on the workflows queue (dev fallback: BackgroundTask), and the entitlement is checked at pipeline entry — non-entitled orgs enqueue nothing.

**Given** the worker consumes the message
**When** processing succeeds
**Then** exactly one `call_ai_notes` row exists (call_id PK/FK, summary ≤4 lines English, suggested_disposition ∈ org's codes, task_draft JSONB nullable, status, language, latency_ms)
**And** one `ai_usage` row records org_id, call_id, stt_seconds, input_tokens, output_tokens, cost_estimate (Numeric(10,2) INR)
**And** the LLM call uses the Anthropic SDK with model id from settings (default `claude-haiku-4-5`), a cache-marked stable prompt prefix, and structured output; prompt content is exactly the transcript + that org's disposition codes.

**Given** any pipeline stage fails
**When** the worker finishes
**Then** the `call_ai_notes` row carries a failed status, nothing else in the system changes, and no Tasks/dispositions/Calls are written by the worker (AD-4).

**Given** a 5-minute call
**When** the pipeline runs end-to-end in the perf harness
**Then** results land ≤20s after call completion.

### Story 2.3: ACW pre-fill experience

As an agent,
I want the ACW screen pre-filled with AI notes I can edit or clear,
So that wrap-up takes seconds and I stay in control.

**Acceptance Criteria:**

**Given** ACW opens after a call on an AI-entitled org
**When** `GET /v1/calls/{id}/ai-notes` returns results (polling, ≤2s interval)
**Then** summary, suggested disposition, and drafted task appear as editable pre-fills, visually marked "AI-suggested"
**And** a single action clears all AI content.

**Given** the agent confirms
**When** the save executes
**Then** it writes through the existing manual-flow endpoints exactly (disposition + optional task) — the AI path adds no new writers.

**Given** AI notes are unavailable (any reason)
**When** ACW renders
**Then** the screen is identical to the pre-AI product plus a non-blocking "AI notes unavailable" notice; the dialler flow timing is unaffected.

### Story 2.4: AI metering surfaced and controllable

As Konnexa staff,
I want per-org AI usage and spend visible with an alert threshold,
So that AI costs stay inside the envelope (FR-8, NFR-5).

**Acceptance Criteria:**

**Given** the Usage panel from Story 1.5
**When** the org has AI activity
**Then** it additionally shows MTD/last-month STT minutes, tokens, and estimated ₹ cost from `ai_usage`.

**Given** an org crosses ₹2,000 estimated AI spend in a calendar month
**When** the daily rollup runs
**Then** a staff alert fires (App Insights alert → email) once per org per month.

**Given** staff disables `ai_assist` for an org
**When** the next call completes
**Then** no pipeline message is enqueued (verified by test).

## Epic 3: Leads Flow In — Webhook & Ad Attribution

Org admins connect any lead source to a secure webhook that creates deduped contacts with automation, and click-to-WhatsApp ad leads arrive attributed automatically.

### Story 3.1: Lead webhook endpoint with dedupe and raw storage

As an org admin,
I want an authenticated URL that turns any external POST into a contact,
So that my website forms and Zapier/Pabbly flows feed my CRM without CSV (realizes UJ-3).

**Acceptance Criteria:**

**Given** the migration runs
**Then** a `lead_webhooks` table exists (org_id + RLS, name, token_hash sha256, field_mapping JSONB, automation JSONB, timestamps); creating a config returns the raw token exactly once.

**Given** `POST /v1/leads/inbound` with a valid bearer token and a new phone
**When** processed
**Then** RLS context is set from the resolved org; a Contact + channel rows are created (phone recorded as both `voice` and `whatsapp` channel values); Lead Source recorded as `webhook:<name>`; response 201 with contact id
**And** the raw body is stored in `webhook_events` (provider `lead_webhook`) with idempotency on caller event id, else body hash — a replay returns the original result without duplicating.

**Given** an existing phone
**When** the same endpoint receives it
**Then** the existing Contact is updated (mapped fields merged into metadata), response 200, no duplicate (uq_contact_channel respected).

**Given** an invalid token / malformed payload
**Then** 401 / 422 with field errors respectively, and the raw body is still stored for debugging.

### Story 3.2: Post-ingestion automation (task + campaign enrolment)

As a sales manager,
I want new leads to automatically become assigned follow-up tasks or campaign recipients,
So that no lead waits for a human to notice it.

**Acceptance Criteria:**

**Given** a webhook config with auto-task enabled (title template)
**When** a lead is ingested
**Then** a Task exists within 5s, assigned round-robin among the org's active agents, linked to the Contact.

**Given** a webhook config with campaign enrolment set
**When** a lead is ingested
**Then** the Contact becomes a campaign recipient unless (a) its phone is on the org's DNC list or (b) the org lacks the campaign channel's outbound entitlement — checked via `check_entitlement()` — in which case enrolment is skipped and the skip reason is recorded on the stored webhook event.

**Given** automation fails (e.g. campaign deleted)
**Then** the contact is still created and the failure is recorded — ingestion never rolls back on automation errors (NFR-2).

### Story 3.3: Webhook configuration UI

As an org admin,
I want to create and manage lead webhooks in Settings,
So that connecting a new lead source is self-service.

**Acceptance Criteria:**

**Given** Settings → Lead Sources
**When** an admin creates a webhook (name, field mapping, automation options)
**Then** the URL + token are displayed once with copy buttons and Zapier/Pabbly/webhook generic setup snippets.

**Given** existing webhooks
**Then** the list shows name, created date, last-delivery timestamp and status, with revoke (delete) requiring confirmation
**And** the last 10 raw deliveries are viewable per webhook for debugging.

### Story 3.4: CTWA ad attribution on inbound WhatsApp

As a sales manager,
I want leads from click-to-WhatsApp ads attributed to the ad automatically,
So that I know which ads produce conversations.

**Acceptance Criteria:**

**Given** an inbound WhatsApp message carrying Twilio referral parameters
**When** the existing inbound handler processes it
**Then** the created/updated Contact gets Lead Source `ctwa` and the referral payload (ad id, headline, source URL) persisted in Contact and Conversation metadata.

**Given** a CTWA-originated contact
**When** viewed in contact detail
**Then** the ad attribution is displayed.

**Given** inbound messages without referral data
**Then** behavior is unchanged (regression tests green).

## Epic 4: Compliant Channels in India

SMS campaigns are DLT-safe by construction and every org can be taken from approved to live channels using tested runbooks.

### Story 4.1: DLT metadata and campaign activation gating

As a supervisor,
I want SMS campaigns blocked unless the template is DLT-registered,
So that my org never sends non-compliant SMS in India (realizes UJ-4).

**Acceptance Criteria:**

**Given** the migration runs
**Then** `templates` gain nullable `dlt_template_id` and `dlt_header`; `organizations` gains nullable `dlt_entity_id`; fields editable in the template editor and platform org detail respectively.

**Given** an SMS campaign whose template lacks `dlt_template_id`
**When** activation is attempted
**Then** it is hard-blocked with 422 `{"error":"dlt_template_unregistered"}` from the single validator function in the campaigns service (AD-8)
**And** WhatsApp and voice campaigns are unaffected.

**Given** the template has a `dlt_template_id`
**Then** activation proceeds exactly as before.

### Story 4.2: India onboarding runbooks

As Konnexa staff,
I want tested step-by-step runbooks for DLT, WhatsApp sender, and number procurement,
So that any org can be taken from approved to live channels without tribal knowledge (FR-13).

**Acceptance Criteria:**

**Given** `docs/onboarding/`
**Then** it contains `dlt-runbook.md`, `whatsapp-sender-runbook.md`, `number-procurement-india.md`, each with prerequisites, numbered steps with the exact portals/forms, expected timelines, and failure/retry paths.

**Given** the platform-admin org detail page
**Then** it links to the three runbooks.

**Given** a staff member unfamiliar with the process
**When** they dry-run each runbook against the real portals (up to the point of paid/irreversible steps)
**Then** every step is executable as written, and any gap found is fixed in the document before the story closes.

## Epic 5: Go to Market — Pricing, Seeds & Customer Zero

The pricing page is live, a new sales-team org is productive in minutes from seeded content, and Konnexa itself has run a real campaign end-to-end on production.

### Story 5.1: Pricing page on the marketing site

As a prospect,
I want to see what Konnexa costs before I talk to anyone,
So that I can qualify myself and start a pilot conversation.

**Acceptance Criteria:**

**Given** getkonnexa.com
**When** the pricing page is visited
**Then** it presents Starter ₹499 / Sales Pro ₹999 / Omni ₹1,499 per seat/month with included Services per bundle, states usage pass-through (cost +15%) and manual UPI/bank billing plainly, and offers a "Start a pilot" CTA (WhatsApp link + contact form posting to Konnexa's own lead webhook)
**And** the page is mobile-clean and matches the existing site style.

### Story 5.2: Seed content for new sales-team orgs

As an org owner,
I want my new org pre-loaded with sales templates, dispositions, and tags,
So that my team sends its first follow-up within minutes (FR-15).

**Acceptance Criteria:**

**Given** org creation (console or self-serve)
**When** provisioning completes
**Then** the org owns editable copies of: a WhatsApp/SMS sales template pack (intro, follow-up, site-visit/demo confirmation, re-engagement), sales disposition codes (interested / callback / not interested / wrong number / DNC — DNC-flagged code triggers DNC), and 2–3 default tags
**And** seeding is idempotent (re-provisioning never duplicates) and covered by tests
**And** existing orgs are not retroactively seeded.

### Story 5.3: Customer Zero runs real outreach on production

As the founder,
I want Konnexa's own org live and running a real campaign,
So that the product is validated end-to-end before the first paying customer (FR-16, realizes UJ-5).

**Acceptance Criteria:**

**Given** the Konnexa org on production
**When** onboarded using only the Epic 4 runbooks
**Then** it has full entitlements incl. AI Assist, an India number, and a registered WhatsApp sender.

**Given** a real prospect list
**When** worked through the dialler with AI call notes and WhatsApp follow-ups from seed templates
**Then** ≥1 campaign completes end-to-end and a friction log exists with every rough edge captured as a backlog item.
