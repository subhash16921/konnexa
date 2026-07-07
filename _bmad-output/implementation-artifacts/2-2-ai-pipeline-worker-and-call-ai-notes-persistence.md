---
baseline_commit: 6a14167
---
# Story 2.2: AI pipeline worker and call_ai_notes persistence

Status: done

## Story

As an agent,
I want completed calls to produce AI notes automatically in the background,
So that my wrap-up is ready by the time I reach the ACW screen (realizes UJ-2).

## Acceptance Criteria

1. **Given** a call completes with a recording on an org with `ai_assist`, **when** the recording-ready callback fires, **then** an `ai_call_notes` message is enqueued on the workflows queue (dev fallback: BackgroundTask), and the entitlement is checked at pipeline entry — non-entitled orgs enqueue nothing (verified by test — this also pre-satisfies Story 2.4's toggle-stops-pipeline AC).
2. **Given** the worker consumes the message, **when** processing succeeds, **then** exactly one `call_ai_notes` row exists (call_id PK/FK, summary ≤4 lines English, suggested_disposition ∈ org's codes, task_draft JSONB nullable, status, language, latency_ms) **and** one `ai_usage` row records org_id, call_id, stt_seconds, input_tokens, output_tokens, cost_estimate (Numeric(10,2) INR) **and** the LLM call uses the Anthropic SDK with model id from settings (default `claude-haiku-4-5`), a cache-marked stable prompt prefix, and structured output; prompt content is exactly the transcript + that org's disposition codes (AD-6).
3. **Given** any pipeline stage fails, **when** the worker finishes, **then** the `call_ai_notes` row carries a failed status, and no Tasks/dispositions/Calls are written by the worker (AD-4). The `ai_usage` row still records whatever spend actually happened (a failed LLM stage doesn't un-spend the STT minutes).
4. **Given** a 5-minute call, the pipeline records `latency_ms` end-to-end (recording-callback receipt → row completed). **Scope split (2.1 precedent):** the measured ≤20s verification needs live STT+LLM keys and real recordings — DEFERRED to the same deferred-work entry as the 2.1 bake-off; this story delivers the measurement plumbing and asserts latency_ms is populated by test.
5. **Given** ACW (2.3) will poll it, **then** `GET /v1/calls/{call_id}/ai-notes` exists (tenant-authenticated, RLS-scoped): 200 with `{status, summary, suggested_disposition, task_draft, language, latency_ms}` when a row exists, 404 otherwise. (AD-4 names this endpoint; landing it here makes 2.3 pure frontend.)
6. pr-validate green: ruff, bandit, alembic check (no drift), full pytest (no live Anthropic/STT calls; keys absent must not break anything), coverage floor holds.

## Tasks / Subtasks

- [x] Task 1: Migration + models (AC: 2, 3)
  - [x] New `app/models/ai.py`: `CallAINote` — `call_id` UUID **PK** + FK `calls.id` ondelete CASCADE (PK=FK enforces "exactly one row per call"), `organization_id` FK ondelete CASCADE, `status` String(20) CHECK `pending|completed|failed`, `summary` Text nullable, `suggested_disposition` String(40) nullable, `task_draft` JSONB nullable, `language` String(20) nullable, `latency_ms` Integer nullable, TimestampMixin (no UUIDPrimaryKeyMixin — call_id IS the PK). `AIUsage` — UUIDPrimaryKeyMixin + TimestampMixin, `organization_id` FK, `call_id` FK, `stt_seconds` Numeric(10,2) nullable, `input_tokens` Integer default 0, `output_tokens` Integer default 0, `cost_estimate` Numeric(10,2) nullable, and **Index `ix_ai_usage_org_created` on (organization_id, created_at)** — 2.4's aggregation reads this; the 1.5 review's HIGH finding was exactly this index missing on messages/calls. Import both in `app/db/base.py` (check how other models register).
  - [x] Migration `202607070003_ai_call_notes.py`: both tables + **RLS policies per the `202606290003_rls_channel_accounts_select.py` pattern** (`CREATE POLICY {t}_rls ON {t} USING ({expr}) WITH CHECK ({expr})` + ENABLE ROW LEVEL SECURITY). Verify on scratch DB: `alembic upgrade head` + `alembic check` no drift (2.1/1.5 discipline).
- [x] Task 2: Deps + settings (AC: 2)
  - [x] `pyproject.toml`: add `anthropic` (check current version on PyPI, pin `>=`). Also add it to `apps/functions/requirements.txt` **if** that file pins its own deps (check how it consumes the api package — `function_app.py` imports `app.services.*`).
  - [x] `app/core/config.py`: `anthropic_api_key: str | None = None` (Key Vault `anthropic-api-key` → env `ANTHROPIC_API_KEY` — note the SDK auto-reads that env var, but pass `settings.anthropic_api_key` explicitly to the client so tests/config stay deterministic), `ai_notes_model: str = "claude-haiku-4-5"` (AD-5: PRD-approved cost envelope — do NOT default to an Opus-tier model here; this is the recorded product decision).
- [x] Task 3: Recording capture wiring (AC: 1)
  - [x] `webhooks.py` `dialler_twiml` (line ~453): add to `dial.conference(...)`: `recording_status_callback=f"{base}/v1/webhooks/twilio/recording-status"`, `recording_status_callback_method="POST"` (twilio-python maps these to the `<Conference recordingStatusCallback>` attrs). Recording itself is already on (`record="record-from-start"` gated by `twilio_validate_webhooks` — leave that gating as-is; local dev without validation stays un-recorded, which is fine).
  - [x] **Org-resolution for the conference recording callback**: Twilio's conference `recordingStatusCallback` payload carries `ConferenceSid`/`RecordingSid`/`RecordingUrl`/`RecordingDuration`/`RecordingStatus` but NOT the To/From numbers the `/twilio/status` handler resolves org from, and calls-table RLS blocks an org-less `SELECT ... WHERE conference_sid=...`. Fix: in the **conference-status handler** (`webhooks.py:711` — read it first; it already resolves the Call/org on the `start`/`join` events), write `r.set(f"dialler:conf-org:{conference_sid}", str(org_id), ex=86400)`. The recording callback reads that key → `set_org_context` → `SELECT Call WHERE conference_sid=...`. Verify the exact resolution the conference handler uses and mirror it; if the recording payload turns out to carry a usable `CallSid` (leg-initiated recordings do; conference recordings don't), prefer the existing `dialler:twilio:{call_sid}` meta as a fallback path, not the primary.
  - [x] New route `POST /v1/webhooks/twilio/recording-status` (in `webhooks.py`, matching sibling style): store raw payload via the existing `_store_webhook` idempotent helper (`provider_event_id=f"{RecordingSid}-{RecordingStatus}"`, `event_type="voice.recording"`); ignore anything but `RecordingStatus == "completed"`; resolve org (above) → set `call.recording_url`/`call.recording_sid` → commit → **entitlement gate + enqueue** (Task 4's trigger). Unresolvable org/call → store the raw event and return 204 quietly (webhooks never error back at Twilio; the raw row is the debug trail).
- [x] Task 4: Pipeline trigger — gate + enqueue (AC: 1)
  - [x] In the recording-status route, after commit: `check_entitlement(db, org_id, SERVICE_AI_ASSIST)` (direct service call — internal caller per AD-2); if denied, do nothing (test proves no enqueue). If granted: `enqueue_workflow({"type": "ai_call_notes", "call_id": str(call.id), "org_id": str(org_id)})` when Service Bus is configured, else `background_tasks.add_task(ai_notes.run_ai_notes_pipeline, str(call.id), str(org_id))` — copy the exact configured-check from `platform_admin.py:948` (`retry_org_provisioning`). The webhook handler needs a `BackgroundTasks` param added (FastAPI injects it fine alongside `Request`).
  - [x] `apps/functions/function_app.py` `handle_workflow`: add an `elif payload type == "ai_call_notes"` branch dispatching to `app.services.ai_notes.run_ai_notes_pipeline(call_id, org_id)` (mirror the org_provision branch's local-import style).
- [x] Task 5: The pipeline — `app/services/ai_notes.py` (AC: 2, 3, 4)
  - [x] `run_ai_notes_pipeline(call_id: str, org_id: str) -> None`: owns its `SessionLocal()` + `set_org_context` (worker context — copy the acw_worker/`set_rls_org_id` pattern, whichever `app/db/session.py` exposes for workers; acw_worker uses `set_rls_org_id`/`reset_rls_org_id`).
    - Re-check `check_entitlement(db, org, ai_assist)` at worker entry (toggle-off between enqueue and consume must not produce notes; cheap — cached).
    - **Idempotency**: `INSERT` `CallAINote(call_id, status="pending")`; if the row already exists (PK conflict / pre-select), return without reprocessing — Twilio retries webhooks and Service Bus redelivers.
    - Stage 1 STT: `transcription.transcribe_recording(call.recording_url, org)` (Story 2.1 — takes the URL + org, handles subaccount auth + one retry; raises typed `TranscriptionError`, incl. on empty transcript). Keep `stt_seconds = result.duration_seconds`, `stt_cost = result.cost_estimate_inr`.
    - Stage 2 LLM: see Task 6.
    - Success: update the row — status `completed`, summary, suggested_disposition (**validate against the org's `disposition_codes.code` set; not in set → store NULL**, never a hallucinated code), task_draft (nullable), `language = transcription.language`, `latency_ms = int((monotonic - started) * 1000)` where `started` is captured at pipeline entry.
    - Failure (any exception incl. `RuntimeError` from provider misconfig): status `failed`, all content fields NULL; log with call_id/org_id (`logger "konnexa.ai"` or module logger — NFR-6 correlation comes from the shared App Insights setup; no new telemetry plumbing in this story).
    - **`ai_usage` written in both outcomes** (one row per pipeline run, AD-6): stt_seconds/tokens/cost reflect actual spend — zeros/None when a stage never ran. `cost_estimate` = stt cost + LLM cost, Decimal 2dp INR.
    - **AD-4 hard rule**: this module writes ONLY `call_ai_notes` + `ai_usage`. No Task, no disposition, no Call mutation, no message. If you touch another model here you've broken the architecture.
- [x] Task 6: LLM call — Anthropic SDK specifics (AC: 2)
  - [x] Client: `anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=1)` — constructed lazily inside the pipeline (missing key must not break imports/startup; SDK default max_retries=2 violates the NFR-2 max-1-retry posture, set 1 explicitly). Raise → failed status when key absent.
  - [x] Request: `client.messages.create(model=settings.ai_notes_model, max_tokens=1024, system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}], messages=[{"role": "user", "content": user_content}], output_config={"format": {"type": "json_schema", "schema": AI_NOTES_SCHEMA}})`.
    - `SYSTEM_PROMPT` = module constant (stable prefix, cache-marked per AD-5). Honest note: Haiku 4.5's minimum cacheable prefix is **4096 tokens** — our prompt will be far smaller, so the marker is contract-compliance that silently no-ops until the prompt grows. Do not pad the prompt to force caching.
    - Prompt content rule (AD-6): one assembly function taking **exactly** `(transcript: str, disposition_codes: list[str])` and nothing else — no contact names, no org metadata, no other calls. The org's codes go in the *user* content (they vary per org; keep the system prefix org-independent).
    - `AI_NOTES_SCHEMA` (json_schema, `additionalProperties: false`, all three in `required` with null via type unions): `summary` string (prompt: ≤4 short lines, English, no preamble), `suggested_disposition` string|null (prompt: choose ONLY from the provided codes or null), `task_draft` object|null (`{"title": str, "description": str|null, "due_hint": str|null}` — a DRAFT for ACW to confirm; the worker never creates the Task).
    - Response: check `stop_reason` before reading content (`refusal`/`max_tokens` → treat as stage failure); parse `response.content[0].text` as JSON; `response.usage.input_tokens`/`output_tokens` → ai_usage.
    - LLM cost estimate: Haiku 4.5 $1/M input, $5/M output (claude-api reference, 2026-06 pricing) × `USD_INR` — import the constant from `app.services.transcription`, don't redefine.
- [x] Task 7: `GET /v1/calls/{call_id}/ai-notes` (AC: 5)
  - [x] New `app/api/routes/ai_notes.py` (GET only, per the spine's structural seed): tenant auth + RLS context via the same dependencies `app/api/routes/calls.py` uses (read it; reuse its `get_db`/org-context dependency stack exactly), typed response schema, 404 when no row for that call in this org. Register the router where `calls.py`'s router is registered (check `app/main.py` or the api router module).
- [x] Task 8: Tests (AC: all) — new `apps/api/tests/test_ai_notes.py`
  - [x] Recording webhook: raw payload stored (idempotent on RecordingSid replay); recording fields land on the Call (seed Call with conference_sid + the `dialler:conf-org:` Redis key — conftest fakeredis note below); entitled org → enqueue/BackgroundTask fired (monkeypatch `enqueue_workflow` / assert task queued); **bare org (no ai_assist) → nothing enqueued**; unresolvable conference → 204 + raw event stored, no crash.
  - [x] Pipeline unit (mock `transcribe_recording` + Anthropic client at the seam — fake `messages.create` returning a canned object with `.content[0].text` JSON, `.usage`, `.stop_reason="end_turn"`): success → one completed `call_ai_notes` + one `ai_usage` with exact Decimal cost; replay (row exists) → no reprocess (transcribe called once total); disposition not in org's codes → NULL; STT `TranscriptionError` → failed row + ai_usage zeros + **no Task/disposition/Call writes** (AD-4 assertion: count rows before/after); LLM failure after STT success → failed row + ai_usage carries stt_seconds/stt cost; entitlement revoked before worker runs → no processing; `latency_ms` populated on success.
  - [x] Endpoint: 200 shape, 404 no row, 404 cross-org (RLS), 401 unauthenticated.
  - [x] Harness notes: conftest `org` fixture already grants all 7 services incl. `ai_assist`; denial paths use a bare org (see `test_entitlement_enforcement.py`). Fakeredis: autouse fixtures patch `app.services.entitlements.get_redis` only — the webhook route + dialler meta use `app.core.redis.get_redis`; check how existing dialler webhook tests (`test_dialler*.py`) handle Redis and copy that. Calls need only org + direction/status (1.5 note). Webhook handlers use `SessionLocal()` — conftest rebinds it to the test engine (conftest line ~35), so writes land in the test DB.
  - [x] Gate: full pytest (287 green baseline + new), ruff + format, bandit, migration verified on scratch DB, `alembic check`.
- [x] Task 9: Deferred-work + docs touch (AC: 4)
  - [x] Extend the deferred bake-off entry in `deferred-work.md`: the measured run must also time the full pipeline (recording → notes) against the ≤20s/5-min budget using `latency_ms`.

### Review Findings

- [x] [Review][Patch] [HIGH] recording-status route accepts unauthenticated POSTs AND stores an attacker-controllable recording_url that `transcribe_recording` later fetches with the org's Twilio subaccount basic-auth attached (credential-leak vector; sibling dialler routes skip validation too, but none of them hand credentials to a stored URL) — add `_validate_signature` + accept only `https://api.twilio.com/` recording URLs [apps/api/app/api/routes/webhooks.py:761]
- [x] [Review][Patch] [MED] Twilio replay re-enqueues the pipeline — `_store_webhook` returns None on duplicate but the return value is ignored (every sibling guards on it); racing replays can double `ai_usage` spend [apps/api/app/api/routes/webhooks.py:792]
- [x] [Review][Patch] [MED] Check-then-insert race on the pending row — two concurrent runs both pass `db.get(CallAINote)`, loser's PK IntegrityError propagates uncaught (Functions retry noise instead of silent skip) [apps/api/app/services/ai_notes.py:170]
- [x] [Review][Patch] [MED] DB exception inside the pipeline try leaves the session in failed-transaction state → `finally` commit raises PendingRollbackError → failed row AND ai_usage both lost, run stuck `pending` forever — rollback + merge in except; last-resort-guard the finally [apps/api/app/services/ai_notes.py:202]
- [x] [Review][Patch] [LOW] `RecordingStatus=completed` with empty `RecordingUrl` stores `""` and enqueues a run that silently no-ops (no failed row, ACW 404s forever) — require a non-empty URL [apps/api/app/api/routes/webhooks.py:805]
- [x] [Review][Patch] [LOW] Schema-valid but empty/whitespace `summary` commits as completed — blank AI note rendered as success in ACW; raise → failed (mirror of 2.1's empty-transcript rule) [apps/api/app/services/ai_notes.py:193]
- [x] [Review][Patch] [LOW] `latency_ms` can go negative on webhook-host/worker-host clock skew (`max(0, …)`); true-zero cost stored as NULL because `Decimal("0")` is falsy — use a had-spend flag [apps/api/app/services/ai_notes.py:200]
- [x] [Review][Patch] [LOW] Coverage gaps + observability: webhook-replay double-POST test missing (idempotency was claimed), Service Bus enqueue branch/payload untested, and the conference handler silently skips writing `dialler:conf-org:` when org is unresolvable (warn — every later recording callback for that conference drops) [apps/api/tests/test_ai_notes.py + webhooks.py:744]
- [x] [Review][Defer] [LOW] Worker crash between pending-commit and finally leaves a permanent `pending` row the idempotency guard treats as done — that call never gets notes or failed status (ACW degrades correctly); staleness-based requeue only if real ops pain [apps/api/app/services/ai_notes.py:161] — deferred
- [x] [Review][Defer] [LOW] `dialler:conf-org:` key TTL (24h) expiry before a very-late recording callback → unrecoverable silent drop; raw webhook_events row is the audit trail, manual replay possible — deferred, revisit if seen in ops [apps/api/app/api/routes/webhooks.py:783] — deferred

Dismissed (1): worker entitlement re-check can read a ≤300s-stale cached grant after toggle-off — the known cache-aside race family deferred since 1.3 (admin PATCH invalidates post-commit; practical window is the documented one). Pre-existing accepted design, not this story's regression.

## Dev Notes

### Architecture guardrails (binding)

- **AD-4**: async via workflows queue message `ai_call_notes` (dev: BackgroundTask); worker writes ONLY `call_ai_notes` (+ `ai_usage` per AD-6); ACW confirm (existing `POST /dialler/calls/{id}/disposition`, `routes/dialler.py:654`) stays the sole Task/disposition writer; ACW hydrates ONLY by polling the GET endpoint. Every failure degrades to "no AI notes" — nothing surfaces into call flow.
- **AD-5**: LLM = official Anthropic Python SDK; model id from settings, default `claude-haiku-4-5` — this is the PRD-approved cost decision, don't "upgrade" it; stable prompt prefix cache-marked; structured output.
- **AD-6**: prompt assembly = exactly (transcript, org disposition codes); one `ai_usage` row per pipeline run; entitlement checked at pipeline entry, not at ACW render.
- **AD-2**: internal callers call `check_entitlement()` directly (`app/services/entitlements.py:83`); `SERVICE_AI_ASSIST` constant exists (line 28). Fail-closed.
- **AD-10**: one migration, `202607070003_*`; RLS policy SQL pattern in `alembic/versions/202606290003_rls_channel_accounts_select.py`.
- **NFR-2**: pipeline failures silent (log + failed status). STT retry lives inside 2.1's providers (max 1); Anthropic client `max_retries=1`; no outer retry loop, no Service Bus redelivery processing (idempotency row-guard swallows redeliveries).

### Codebase facts (verified 2026-07-07 @ 6a14167)

- **Recording today**: dialler conference TwiML sets `record="record-from-start"` when `twilio_validate_webhooks` (i.e. deployed envs) — `webhooks.py:459` — but NO `recording_status_callback` anywhere, so `Call.recording_url/recording_sid` (model fields exist, `models/calls.py:47`) are never populated. Non-dialler calls aren't recorded at all — out of scope here (ACW/UJ-2 is a dialler surface; plain calls gain pipeline support automatically if they ever carry recordings).
- **Call completion paths**: `/twilio/status` (generic, resolves org via unrestricted ChannelAccount SELECT) and `/twilio/dialler/status` (resolves via Redis `dialler:twilio:{call_sid}` meta hash written by dial_next). The **recording-ready callback is the correct pipeline trigger** — RecordingUrl arrives asynchronously after call completion, so triggering from the status callback would race the recording.
- **Conference-recording callback payload has no To/From/CallSid** you can resolve org from → the `dialler:conf-org:{conference_sid}` Redis mapping (Task 3) is load-bearing, not a nicety. Conference-status handler is at `webhooks.py:711`.
- **Queue consumer is Azure Functions**, not a container worker: `apps/functions/function_app.py` `handle_workflow` (service_bus_queue_trigger on `%WORKFLOW_QUEUE_NAME%`) dispatches by `payload["type"]` — `org_provision` exists; add `ai_call_notes`. The spine's structural seed named `workers/ai_notes_worker.py`; reality diverged (consumers live in Functions) — put the logic in `services/ai_notes.py` and keep function_app a thin dispatch, matching how provisioning does it. Enqueue helper: `app/workers/service_bus.py` `enqueue_workflow(payload)`. Dev fallback pattern: `platform_admin.py:948-952`.
- **Worker DB/RLS pattern**: `acw_worker.py` uses `set_rls_org_id(str(org_id))` + `SessionLocal()` + `reset_rls_org_id(token)`; webhooks use `set_org_context(db, org_id)`. Either works — copy acw_worker for the pipeline (it runs outside request scope).
- **Webhook raw storage**: `_store_webhook(db, provider_event_id=..., event_type=..., raw=..., organization_id=...)` (idempotent) and `_store_webhook_bg` (no-DB contexts) already exist in webhooks.py.
- **Disposition codes**: `DispositionCode` model (`models/dialler.py:24`), unique (org, code), list via `select(DispositionCode).where(org)` — codes are `code` strings ≤40 chars.
- **Model registration**: check `app/db/base.py` imports (new models must be imported for metadata/create_all in tests).
- **Naming conventions**: `Base.metadata` has a naming_convention (`models/base.py`) — CHECK constraints get auto-prefixed `ck_<table>_<name>`; AD-10's raw-SQL drop rule only matters if you DROP one (you won't here).
- **conftest**: rebinds `SessionLocal` to the test engine (webhook handlers' writes land in test DB); autouse fakeredis patches ONLY `app.services.entitlements.get_redis`; `org` fixture grants all 7 services; suite baseline 287 green, coverage ~72%.

### Anthropic SDK facts (from the claude-api reference, loaded 2026-07-07)

- `pip install anthropic`; `anthropic.Anthropic(api_key=..., max_retries=1)`; `client.messages.create(...)` (non-beta).
- Structured output: `output_config={"format": {"type": "json_schema", "schema": {...}}}` — the old top-level `output_format` is deprecated. Schema needs `additionalProperties: false`; no `minLength`/`maxLength` constraints supported. Haiku 4.5 supports structured outputs.
- Prompt caching: `cache_control: {"type": "ephemeral"}` on the system text block; **Haiku 4.5 minimum cacheable prefix = 4096 tokens** — below that it silently no-ops (`cache_creation_input_tokens: 0`). Keep stable content (system) before volatile (transcript/codes in user turn).
- Usage: `response.usage.input_tokens` / `.output_tokens`. Check `response.stop_reason` (`end_turn` good; `refusal` → `stop_details`; `max_tokens` → truncated) before reading `response.content[0].text`.
- Typed errors: `anthropic.APIStatusError` family + `anthropic.APIConnectionError` — catch broadly in the pipeline (everything maps to failed status anyway), but don't string-match.
- Haiku 4.5: 200K context (a 5-min call transcript ≈ 1-2K tokens — no issue), 64K max output, $1/$5 per MTok. No thinking config needed (omit `thinking` entirely on Haiku).
- Env note: the SDK auto-reads `ANTHROPIC_API_KEY` — passing `settings.anthropic_api_key` explicitly keeps test/config behavior deterministic; a developer's personal env key must not leak into tests (mock at the client seam; consider clearing the env var in the test fixture like conftest does for Twilio creds).

### Previous-story intelligence (2.1 — direct dependency)

- `transcribe_recording(recording_url, org)` is the entry point: handles Twilio subaccount basic-auth download (Key Vault), `.mp3` suffixing, provider selection, one-retry. Raises `TranscriptionError`/`TranscriptionTimeout` (typed) — and `RuntimeError` for provider misconfig (missing STT key) — catch both → failed status.
- Empty transcript raises `TranscriptionError` by design (2.1 review) — silent audio becomes a failed note, never a blank completed one.
- `TranscriptionResult`: `transcript`, `language` (or `"multi"`), `duration_seconds: float | None`, `cost_estimate_inr: Decimal | None` → map to `language`, `stt_seconds`, stt cost share.
- Sync/blocking by design — matches this story's consumers (Functions handler is sync; BackgroundTask runs in threadpool). Never call from the event loop.
- `USD_INR` constant lives in `app.services.transcription` — import it for the LLM ₹ conversion.
- STT default is Sarvam (provisional); worker will hit `RuntimeError` if no STT key configured → failed rows in DEV until keys arrive. That's the correct fail-silent posture — note it in the PR description, don't code around it.
- 2.1 review lesson: fakes written to intent instead of real SDK behavior missed the HIGH bug — mock the Anthropic client with realistic response shapes (content list, usage object, stop_reason), and prove attempt/enqueue counts by assertion.

### Semantics decided during analysis (do not re-litigate)

- **Trigger = recording-status callback**, not call-status (recording isn't ready at completion; racing it guarantees missing-URL failures).
- Recording enablement scope stays dialler-conference-only; the existing `twilio_validate_webhooks` gating on `record=` stays untouched.
- Entitlement checked twice (enqueue + worker entry): enqueue-gate satisfies AC1/2.4, worker-gate closes the toggle-race; both call the same cached `check_entitlement`.
- `ai_usage` row written on success AND failure (spend accountability — a failed LLM stage doesn't refund STT minutes); zeros/None where a stage never ran.
- `suggested_disposition` outside the org's codes → NULL (schema constrains shape, not membership; validate server-side).
- `task_draft` is a draft object only — ACW confirm (2.3) writes the real Task through the existing manual endpoint.
- GET endpoint lands in 2.2 (backend complete; 2.3 = web only) per AD-4's naming of it.
- No new telemetry counters in this story — module logger + App Insights auto-instrumentation; `konnexa.ai.*` counters belong to 2.4 (metering surface) if at all.
- Perf ≤20s verification deferred with the bake-off assets (2.1 precedent, user-approved scope split); `latency_ms` is the plumbing that makes it measurable.

### Project structure notes

- New: `app/models/ai.py` · `alembic/versions/202607070003_ai_call_notes.py` · `app/services/ai_notes.py` · `app/api/routes/ai_notes.py` · `apps/api/tests/test_ai_notes.py`.
- Modified: `app/api/routes/webhooks.py` (conference recording callback params + new recording-status route + enqueue) · `apps/functions/function_app.py` (dispatch branch) · `app/core/config.py` · `apps/api/pyproject.toml` (+ functions requirements if separate) · `app/db/base.py` (model imports) · router registration (`app/main.py` or api router hub) · `deferred-work.md`.
- NOT in this story: any web/ACW UI (2.3), usage-panel AI columns or alerts (2.4), non-dialler recording enablement, workers/ai_notes_worker.py standalone process.

### References

- [Source: epics.md#Story 2.2] · [Source: prd.md#FR-5, #FR-6, #NFR-2, #NFR-5, #NFR-6] · [Source: ARCHITECTURE-SPINE.md#AD-2, #AD-4, #AD-5, #AD-6, #AD-10, #Consistency Conventions]
- [Source: story 2-1 §Dev Notes + §Senior Developer Review (typed error contract, sync constraint, realistic-fakes lesson)]
- [Source: claude-api skill (SDK usage, structured outputs, caching minimums, Haiku pricing) — loaded 2026-07-07]
- [Source: webhooks.py:373 (/twilio/status), :436 (dialler_twiml), :485 (dialler status), :711 (conference-status) · function_app.py handle_workflow · platform_admin.py:948 (enqueue fallback) · acw_worker.py (worker RLS pattern)]

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context; first launch was killed by a session limit and all three were relaunched clean). Auditor verdict: ACCEPT — all 6 ACs, AD-4/5/6/10 verified, gates independently re-run (301 pre-fix, coverage 73.3%, RLS live via pg_policies).

### Action Items

- [x] [HIGH][blind] The recording webhook accepted unauthenticated POSTs while feeding a stored URL that `transcribe_recording` later fetches with the org's Twilio subaccount basic-auth — a forged callback could exfiltrate subaccount credentials to an attacker's server. Fix: `_validate_signature` at route entry (403 like siblings) + only `https://api.twilio.com/` recording URLs accepted (defense in depth even with validation off). Two tests.
- [x] [MED][blind+edge+auditor] Twilio replay re-enqueued the pipeline (double paid run): `_store_webhook`'s duplicate signal was ignored where every sibling guards on it. Fix: `if event is None: return`. Double-POST test proves one trigger.
- [x] [MED][blind+edge] Check-then-insert race on the pending row let the loser's PK IntegrityError propagate uncaught (Functions retry noise instead of silent skip). Fix: catch → rollback → return.
- [x] [MED][blind+edge] A DB-stage exception poisoned the session so the `finally` commit raised PendingRollbackError — losing BOTH the failed-status row and the ai_usage spend record, and leaving the run stuck `pending`. Fix: rollback + `db.merge(note)` in the except; the finally's usage write got its own last-resort try/except (DB fully down → log, never crash the consumer).
- [x] [LOW][edge] `RecordingStatus=completed` with empty `RecordingUrl` stored `""` and enqueued a silent no-op run. Fix: non-empty URL required in the completed guard (+ test).
- [x] [LOW][edge] Schema-valid but blank `summary` committed as completed — a blank AI note rendered as success. Fix: raise → failed row (2.1's empty-transcript rule); tokens still recorded in usage (+ test).
- [x] [LOW][edge] `latency_ms` could go negative under webhook/worker clock skew (`max(0, …)`); true-zero cost was stored NULL because `Decimal("0")` is falsy (had-spend flag now decides NULL-vs-0.00).
- [x] [LOW][auditor+edge] Coverage/observability: replay double-POST test, Service Bus branch test (payload shape incl. `triggered_at`), forged-signature test, foreign-URL test added; conference handler now warns when no org is resolvable (that conference's recording callback would drop silently).

### Deferred (logged, owned — deferred-work.md)

- Worker crash mid-run leaves a permanent `pending` row the idempotency guard treats as done — staleness-based requeue only if it shows up in ops (ACW degrades correctly meanwhile).
- `dialler:conf-org:` 24h TTL: a recording callback later than that drops silently (raw webhook_events row is the audit trail).

### Dismissed (false positives / by-design)

- Worker entitlement re-check can read a ≤300s-stale cached grant after toggle-off: known cache-aside race family, deferred since 1.3; admin writes invalidate post-commit.

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- 14 new tests green on first full run after implementation (models → webhook → pipeline → endpoint built in story-task order); 2 E501 wraps were the only gate fixes.
- Migration verified against the dev DB: `alembic upgrade head` clean, `alembic check` no drift, `pg_policies` shows `call_ai_notes_rls` + `ai_usage_rls` (ENABLE + FORCE + tenant policy per 202606290001 pattern).
- `app.main` imports cleanly with the new router and without any AI env vars set (lazy client construction verified by import smoke test).
- anthropic 0.116.0 pinned (current PyPI at implementation).

### Completion Notes List

- **Models/migration** (`models/ai.py`, `202607070003`): `CallAINote` with call_id as PK+FK (schema-enforced one-row-per-call), status CHECK pending|completed|failed; `AIUsage` with `ix_ai_usage_org_created` for 2.4's aggregation (1.5 review lesson applied preemptively); both tables RLS ENABLE+FORCE+policy.
- **Recording wiring**: conference TwiML now sends `recording_status_callback` → new `POST /v1/webhooks/twilio/recording-status`; conference-status handler writes `dialler:conf-org:{sid}` (24h TTL) at start/join so the org is resolvable when the recording callback (which carries no To/From/CallSid) arrives; raw payload always stored (idempotent, org NULL when unresolvable); only `RecordingStatus=completed` proceeds.
- **Trigger**: entitlement gate (`check_entitlement`, `SERVICE_AI_ASSIST`) at enqueue — non-entitled orgs enqueue nothing (tested; pre-satisfies 2.4); Service Bus `{type: ai_call_notes, call_id, org_id, triggered_at}` or BackgroundTask fallback (platform_admin pattern); `triggered_at` threads through so `latency_ms` honestly measures callback-receipt → row-completed.
- **Pipeline** (`services/ai_notes.py`): own session + `set_rls_org_id` (acw_worker pattern); re-checks entitlement at worker entry (toggle race); idempotent via existing-row guard (webhook replays/SB redeliveries skip); STT via 2.1's `transcribe_recording`; prompt assembly takes exactly (transcript, org codes) per AD-6 with codes in the user turn (org-independent cached system prefix); hallucinated dispositions nulled server-side; any failure → failed row, content nulled, log line, nothing else (AD-4 asserted by test); `ai_usage` written in a `finally` on success AND failure — STT spend on a failed LLM stage is still recorded.
- **LLM**: `anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=1)` (SDK default 2 exceeds NFR-2 posture) constructed lazily; `claude-haiku-4-5` from settings; `output_config.format` json_schema (`additionalProperties: false`), `cache_control: ephemeral` on the system block (no-ops below Haiku's 4096-token floor — documented, not padded); `stop_reason` checked before parsing; cost = STT ₹ + tokens × Haiku $1/$5 per MTok × `USD_INR` (imported from transcription, not redefined).
- **Endpoint**: `GET /v1/calls/{call_id}/ai-notes` (routes/ai_notes.py, GET-only per spine seed), same auth stack as calls.py, explicit org filter + RLS, 404 absent/cross-org; registered in main.py.
- **Functions**: `ai_call_notes` dispatch branch in `handle_workflow` (local-import style); `anthropic`/`httpx`/`sarvamai` added to functions requirements (it pins its own deps).
- **Tests (14)**: webhook (fields+raw+trigger, bare-org no-enqueue, unresolvable-org 204, non-completed ignored), pipeline (success incl. exact ₹2.74 Decimal cost + AD-6 prompt assertions, idempotent replay, hallucinated-code nulling, STT-failure silence + AD-4 no-other-writes, LLM-failure STT-spend retention, revoked-entitlement skip), endpoint (200 shape/404/cross-org 404/auth).
- **Gate**: 301 green (287 + 14), ruff + format clean (api + functions), bandit clean on new files, migration + `alembic check` verified.
- Deploy notes for the PR: new env secret `ANTHROPIC_API_KEY` (KV `anthropic-api-key`) + the 2.1 STT keys; until keys exist, entitled orgs' runs produce failed-status rows — correct fail-silent posture, flagged in deferred-work.md.

### File List

- apps/api/app/models/ai.py (new)
- apps/api/alembic/versions/202607070003_ai_call_notes.py (new)
- apps/api/app/services/ai_notes.py (new)
- apps/api/app/api/routes/ai_notes.py (new)
- apps/api/tests/test_ai_notes.py (new — 14 tests)
- apps/api/app/api/routes/webhooks.py (modified — recording callback params, conf-org mapping, recording-status route + trigger)
- apps/api/app/db/base.py (modified — model registration)
- apps/api/app/core/config.py (modified — anthropic_api_key, ai_notes_model)
- apps/api/app/main.py (modified — router registration)
- apps/api/pyproject.toml (modified — anthropic dep)
- apps/functions/function_app.py (modified — ai_call_notes dispatch)
- apps/functions/requirements.txt (modified — AI deps)
- _bmad-output/implementation-artifacts/deferred-work.md (modified — latency verification addendum)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified — status transitions)

## Change Log

- 2026-07-07: Story 2.2 implemented — recording-ready webhook trigger with entitlement gate, AI call-notes pipeline (STT via 2.1 + Anthropic structured output), call_ai_notes/ai_usage persistence with RLS, GET /v1/calls/{id}/ai-notes, Functions dispatch. 14 new tests; suite 301 green; migration verified.
- 2026-07-07: Applied adversarial code-review findings — webhook signature validation + Twilio-only URL allowlist (the HIGH: forged callbacks could exfiltrate subaccount creds via the stored recording URL), replay no-re-enqueue guard, IntegrityError race handling, rollback-safe failure path (failed row + usage survive DB-stage errors), empty-URL/empty-summary rejection, latency clamp + had-spend cost semantics, conference-handler warning. 6 new tests; suite 307 green.
