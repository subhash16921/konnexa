---
baseline_commit: 3f47876
---
# Story 2.3: ACW pre-fill experience

Status: done

## Story

As an agent,
I want the ACW screen pre-filled with AI notes I can edit or clear,
So that wrap-up takes seconds and I stay in control.

## Acceptance Criteria

1. **Given** ACW opens after a call on an AI-entitled org, **when** `GET /v1/calls/{id}/ai-notes` returns results (polling, ≤2s interval), **then** summary, suggested disposition, and drafted task appear as editable pre-fills, visually marked "AI-suggested", **and** a single action clears all AI content.
2. **Given** the agent confirms, **when** the save executes, **then** it writes through the existing manual-flow endpoints exactly (disposition + optional task) — the AI path adds no new writers.
3. **Given** AI notes are unavailable (any reason: not entitled, pipeline failed, still pending at ACW end, no recording), **when** ACW renders, **then** the screen is identical to the pre-AI product plus a non-blocking "AI notes unavailable" notice; the dialler flow timing (ACW timer, auto-disposition, dial-next) is unaffected.
4. Gates: `tsc --noEmit` + `npm run lint` clean; backend delta covered by pytest (suite stays green); no e2e additions (a scripted dialler session is out of e2e-smoke's reach — noted, not attempted).

## Tasks / Subtasks

- [x] Task 1: Backend delta — expose the ids the frontend needs (AC: 1, 2)
  - [x] The agent state (Redis hash behind `GET /v1/dialler/sessions/me`) has no Call id, but AD-4's polling endpoint is keyed by `calls.id`. Add `current_call_id` to `agent_state_set(...)` in the dialler status webhook where the Call is already in hand: the `in-progress` branch (`webhooks.py` — call created/resolved right above the existing `agent_state_set`) and the `completed/...` branch (call resolved there too). `hset` merges fields, so ids set once persist across later status-only updates.
  - [x] Add `current_contact_id` at the `dial_next` agent_state_set site (`services/dialler.py` — recipient.contact_id is in scope where contact name/phone are set) so the confirmed AI task can link to the contact like manually created tasks do.
  - [x] `AgentStateRead` (`app/schemas/dialler.py:88`): add `current_call_id: str | None = None`, `current_contact_id: str | None = None`.
  - [x] Tests: extend the existing dialler webhook test that asserts agent-state contents (find in `tests/test_dialler*.py`) to assert `current_call_id` lands on in-progress and survives the completed transition.
- [x] Task 2: Web proxy route (AC: 1)
  - [x] `app/api/calls/[id]/ai-notes/route.ts` — GET via the existing `proxyRequest(req, ...)` helper (`app/api/_proxy`), copy an existing dynamic-segment proxy (e.g. `app/api/dialler/calls/[id]/disposition/route.ts`) for the params-handling shape.
- [x] Task 3: lib/api types (AC: 1)
  - [x] `AgentState` (`lib/api.ts:194`): add `current_call_id: string | null`, `current_contact_id: string | null`.
  - [x] New `CallAINotes` interface: `{ status: string; summary: string | null; suggested_disposition: string | null; task_draft: { title: string; description: string | null; due_hint: string | null } | null; language: string | null; latency_ms: number | null }` (mirrors 2.2's `CallAINoteRead`).
- [x] Task 4: ACW pre-fill in the dialler page (AC: 1, 2, 3) — all inside `app/(app)/campaigns/[id]/dialler/page.tsx`
  - [x] **Polling**: when phase enters `acw` AND `useOrg().entitlements?.ai_assist` AND `agentState.current_call_id` — poll `/api/calls/{current_call_id}/ai-notes` every 2s. Stop on: response `status === "completed"` (apply pre-fill) or `"failed"` (unavailable notice), phase leaving `acw`, submit, unmount. 404 while polling = still pending — keep polling until ACW ends. Not entitled or no call_id → never poll (screen identical to pre-AI, AC-3).
  - [x] **Pre-fill rules (agent stays in control)**: apply AI values only to fields the agent hasn't touched since ACW started (track a `dirty` set via onChange; pre-fill skips dirty fields). `summary` → the note textarea; `suggested_disposition` → the select **only if** the code exists in `dispositionCodes`; `task_draft` → a new optional "Follow-up task" block: editable title input (pre-filled `task_draft.title`, maxLength 220) + a "create this task on save" checkbox (checked by default when a draft arrives), `due_hint` + `description` rendered as muted helper text (TaskCreate has no description field — title is what persists; due_hint is a hint, never parsed into due_at).
  - [x] **"AI-suggested" marking**: small inline badge (Sparkles icon + "AI-suggested", muted styling) next to each pre-filled field; badge disappears for a field once the agent edits it.
  - [x] **Single clear action**: one "Clear AI suggestions" button — resets note to empty, select back to the org default code, removes the task block, hides all AI badges, stops treating the response as applied (does NOT stop the poll display state; the notice area shows nothing after clear).
  - [x] **Unavailable notice**: non-blocking single muted line ("AI notes unavailable" — with the reason kept generic) shown when: pipeline failed, or ACW ends/submit happens while still pending. Never a spinner that blocks the form, never an error toast (NFR-2: nothing surfaces into the call flow).
  - [x] **Save path (AC-2)**: unchanged `POST /api/dialler/calls/{campaign_call_id}/disposition` for code+note (+callback datetime); if the task checkbox is on, also `POST /api/tasks` `{ title, contact_id: current_contact_id ?? undefined, priority: "normal" }` — both are pre-existing manual endpoints, zero new writers. Task POST failure → toast + don't block dial-next (disposition already saved).
  - [x] **Timing untouched**: no changes to `startAcwTimer`, the ACW countdown, auto-disposition, or `submitDisposition`'s dial-next flow beyond adding the optional task POST after the disposition succeeds. Clear the AI poll interval in the existing cleanup effect (`pollRef` pattern, page.tsx:299).
- [x] Task 5: Gates (AC: 4)
  - [x] `cd apps/web && npx tsc --noEmit && npm run lint`; `cd apps/api && python3 -m pytest -q` (307 baseline + Task-1 assertions), ruff.

### Review Findings

- [x] [Review][Patch] [HIGH] In-flight ai-notes fetch has no cancellation — a response resolving after ACW ends applies the previous call's AI content (and re-arms the task checkbox) into the next call's form [apps/web/app/(app)/campaigns/[id]/dialler/page.tsx:377]
- [x] [Review][Patch] [HIGH] AI-applied note/code survive into the next call when ACW ends by timer expiry — the leaving-ACW reset clears AI bookkeeping but not the fields AI wrote, and the badges are gone so the stale text looks agent-authored [page.tsx:335]
- [x] [Review][Patch] [HIGH] Disposition POST result is never checked (pre-existing) and the new task POST compounds it: on a 4xx/5xx disposition the flow creates a real task, toasts "Disposition saved", and advances — orphan task + false success. Two newly-real 422 paths: AI summary >500 chars (note cap) and AI-suggested callback_requested without a datetime (required server-side) [page.tsx:497]
- [x] [Review][Patch] [MED] Effect re-run mid-ACW (dispositionCodes identity changes on reload) re-fetches and re-applies: undoes an explicit Clear, re-checks an unchecked task box, clobbers an edited task title — needs a per-call handled guard [page.tsx:398]
- [x] [Review][Patch] [MED] Awaited task POST sits between the disposition save and setPhase("waiting") — a slow POST lets the 1.5s poll set "dialling", then the late setPhase clobbers it and the prevStatus guard sticks the UI on the wrong phase; also the leaving-ACW reset races the POST's read of aiTaskTitle [page.tsx:505]
- [x] [Review][Patch] [MED] Clear wipes agent-typed content AI never touched (unconditional note/code reset) and leaves a hidden stale callbackAt that submits with a non-callback code — clear only AI-applied fields + reset callbackAt [page.tsx:401]
- [x] [Review][Patch] [MED] Reload-mid-ACW: the late disposition-codes fetch overwrites an AI-applied code with the org default while the "AI-suggested" badge persists — `setSelectedCode(prev => prev || def)` [page.tsx:177]
- [x] [Review][Patch] [MED] Web comment claims "the server enforces ai_assist" on the notes GET — it doesn't and shouldn't (AD-6: entitlement is checked at pipeline entry, NOT at ACW render); fix the comment to state the real contract [page.tsx:121]
- [x] [Review][Patch] [LOW] Free-text-disposition orgs (zero codes defined) never receive the suggestion — exactly where any string is valid; whitespace-only task title with the box checked silently creates nothing [page.tsx:361,505]
- [x] [Review][Patch] [LOW] Type/contract honesty + test gaps: `CallAINotes.status` should be the literal union; `AgentStateRead` should coerce the Redis `""` sentinel to None; the two load-bearing hash invariants (dial_next blanking, completed-with-no-Call preserving blank) are untested [lib/api.ts:207, schemas/dialler.py:95, tests/test_dialler.py:807]

Dismissed (3): task checkbox default-checked — deliberate story design (visible one-click opt-out inside a countdown UX; revisit with pilot feedback). description/due_hint shown but not persisted — TaskCreate has no such fields; the muted helper text is context, documented in the story. Task-block badge not per-field on title edit — the block itself is AI-originated, marking stays truthful.

## Dev Notes

### Architecture guardrails (binding)

- **AD-4**: ACW hydrates ONLY by polling `GET /v1/calls/{id}/ai-notes` (built in 2.2); the confirm action writes through the existing disposition endpoint (+ existing tasks endpoint) — the AI path adds NO new writers. The worker never creates the Task; the agent's confirm does.
- **AD-3**: the web never enforces — `useOrg().entitlements` is display/behavior state only (1.4 pattern); the server would 404/403 anyway.
- **NFR-2**: AI absence degrades to the pre-AI screen + one muted line. No spinners blocking the form, no error toasts for pipeline failures, no ACW timing changes.

### Codebase facts (verified 2026-07-07 @ 3f47876)

- **The whole ACW surface is one file**: `apps/web/app/(app)/campaigns/[id]/dialler/page.tsx` (562 lines). ACW form at lines ~481-544 (select + note textarea + conditional callback datetime + "Save & dial next"); `submitDisposition` at ~372 posts `{code, note, scheduled_callback_at?}` to `/api/dialler/calls/{campaign_call_id}/disposition`. Phase machine polls `/api/dialler/sessions/me` every 1.5s (~line 291); ACW timer at ~241; cleanup effect at ~299.
- **AgentState is a Redis hash** (`agent_state_get/set`, `services/dialler.py:96-103`; TTL-refreshed, `hset` merge semantics). Webhook sets `status` + `current_campaign_call_id` on in-progress (~`webhooks.py:568`) and completed (~`:602`) — the Call object is in scope at both sites. `dial_next` sets contact name/phone (find its `agent_state_set` in `services/dialler.py` ~line 332 region).
- **Entitlements context** (1.4): `useOrg()` from `components/org-context.tsx` returns `{ entitlements: Record<string, boolean> | null }`; key `ai_assist`. null = still loading — treat as not entitled (don't poll; harmless).
- **Tasks endpoint**: `POST /api/tasks` proxy exists → backend `TaskCreate` = `{contact_id?, conversation_id?, assigned_to_user_id?, title (1-220), priority="normal", due_at?}` — **no description field**; task_draft.description is display-only helper text.
- **2.2's GET** returns `{status, summary, suggested_disposition, task_draft, language, latency_ms}`; 404 until the pipeline writes a row (pending row exists once the worker starts, so 404 usually means "not started yet" — poll on).
- **Disposition codes**: loaded at mount into `dispositionCodes` (sorted, default preselected at page.tsx:147-151); `suggested_disposition` was already validated server-side against org codes in 2.2, but re-check membership client-side before applying (codes list may have loaded differently).
- **Proxy pattern**: `proxyRequest(req, path)` from `app/api/_proxy` — copy `app/api/dialler/calls/[id]/disposition/route.ts` for the dynamic-segment signature (Next 15 params are async).
- **UI kit**: shadcn Button/Card/Badge already imported in the page; `Sparkles` icon from lucide-react; `toast` from sonner.

### Previous-story intelligence (2.2 — direct dependency)

- `current_call_id` only becomes known at the webhook in-progress event — an ACW for a call that never reached in-progress (busy/no-answer) has no call_id and often no recording; the no-poll path must be silent (it is: no ai_assist OR no call_id → pre-AI screen).
- Failed pipeline rows are EXPECTED in DEV until STT/Anthropic keys are configured (deferred-work) — the "AI notes unavailable" notice is the everyday DEV state; don't make it look alarming.
- 2.2 review lesson: `pending` rows can (rarely) be stuck — the poll treats anything non-completed/non-failed as "keep waiting", and ACW ending closes it out with the unavailable notice; no special casing.
- Suite baseline: 307 green; web gates: `tsc --noEmit` + `npm run lint` (1.4/1.5 pattern); honest error states (1.4 lesson) — but here NFR-2 overrides: pipeline failure is a muted notice, not an error state.

### Semantics decided during analysis (do not re-litigate)

- Backend delta (`current_call_id`/`current_contact_id` on agent state) is sanctioned: AD-4 keys hydration by call id; the alternative (a campaign_call-keyed reader route) would duplicate the named endpoint. Two `hset` fields + two schema fields, no migration.
- Pre-fill never clobbers agent input: dirty-field tracking; AI applies once (first completed response), badges per-field, edits kill the badge.
- `suggested_disposition` applies only when present in the loaded codes list (double guard on top of 2.2's server-side membership check).
- Task confirm = existing `POST /api/tasks` with title (+contact link when known). due_hint stays a hint — no natural-language date parsing.
- Task POST failure after a successful disposition does not block dial-next (disposition is the critical path; toast the task failure).
- 404-while-pending keeps polling (pipeline may still be running); only `failed` status or ACW end shows the notice.
- No e2e: driving a real dialler session (Twilio device + conference + webhooks) is beyond the e2e-smoke harness; risk covered by unit-level backend tests + tsc.

### Project structure notes

- New: `apps/web/app/api/calls/[id]/ai-notes/route.ts`.
- Modified: `apps/web/app/(app)/campaigns/[id]/dialler/page.tsx` · `apps/web/lib/api.ts` · `apps/api/app/api/routes/webhooks.py` (two agent_state_set sites) · `apps/api/app/services/dialler.py` (one agent_state_set site) · `apps/api/app/schemas/dialler.py` · one dialler webhook test file.
- NOT in this story: usage-panel AI columns/alerts (2.4), any pipeline change, any new backend writer.

### References

- [Source: epics.md#Story 2.3] · [Source: prd.md#FR-7, #NFR-2] · [Source: ARCHITECTURE-SPINE.md#AD-3, #AD-4]
- [Source: story 2-2 §Dev Agent Record (GET endpoint shape, failed-rows-in-DEV note)] · [Source: story 1-4 (OrgProvider display-only gating, honest error states)]
- [Source: dialler/page.tsx:481-544 (ACW form), :372 (submitDisposition), :291 (poll) · webhooks.py:568,:602 (agent_state_set sites) · schemas/dialler.py:88 (AgentStateRead) · schemas/tasks.py:11 (TaskCreate)]

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context). Auditor verdict: ACCEPT — all 4 ACs, AD-3/AD-4/NFR-2 verified, gates independently re-run.

### Action Items

- [x] [HIGH][blind+edge] In-flight ai-notes fetch had no cancellation — a slow response resolving after "Save & dial next" re-applied the old call's content (and re-armed the task checkbox) into the next call's ACW. Fix: `cancelled` flag checked after each await; cleanup sets it.
- [x] [HIGH][blind] AI-applied note/code leaked into the next call on ACW timer expiry — the reset cleared bookkeeping but not the fields, leaving unbadged AI text looking agent-authored. Fix: leaving-ACW reset clears AI-applied fields (via `aiAppliedRef` mirror — agent-typed content keeps pre-existing behavior).
- [x] [HIGH][blind+edge] Disposition POST response unchecked → orphan task + "Disposition saved" on failure. Fix: `res.ok` check with the backend detail surfaced; task POST only after a confirmed save. Two newly-real 422s also closed: AI summary sliced to the 500-char note cap; `callback_requested` without a datetime blocked client-side with a toast.
- [x] [MED][blind+edge+auditor] Effect re-run mid-ACW (dispositionCodes identity change on reload) re-fetched and re-applied over Clear/unchecked box/edited title. Fix: `aiHandledRef` — one settled AI outcome per call id; Clear also marks fields dirty.
- [x] [MED][blind] Awaited task POST sat before `setPhase("waiting")` — a slow POST could let the 1.5s poll set "dialling" then clobber it (stuck phase label), and the leaving-ACW reset raced the POST's reads. Fix: task inputs captured to locals, phase transition first, task POST after.
- [x] [MED][edge] Clear wiped agent-typed note/code AI never touched, and left a hidden stale `callbackAt`. Fix: clears only AI-applied fields; resets callbackAt when the AI code is cleared.
- [x] [MED][blind] Reload-mid-ACW race: the late codes fetch overwrote an AI-applied code with the org default under a persisting badge. Fix: `setSelectedCode(prev => prev || def.code)`.
- [x] [MED][blind] Web comment overclaimed "the server enforces ai_assist" on the notes GET — AD-6 deliberately gates at pipeline entry, not ACW render. Fix: comment states the real contract (tenancy-scoped read, display-gated poll).
- [x] [LOW][blind+edge] Free-text-code orgs (zero codes) now receive suggestions (any string is valid there); whitespace-only task title with the box checked now warns instead of silently creating nothing.
- [x] [LOW][blind] Contract honesty + tests: `CallAINotes.status` is now the literal union; `AgentStateRead` coerces the Redis `""` sentinel to None via field_validator; the two load-bearing hash invariants are tested (dial_next blanks the previous call id + sets contact id — driven through real `dial_next` with Twilio patched; a no-answer completion without a Call row leaves the id blank).

### Dismissed (by-design)

- Task checkbox default-checked: deliberate story design — visible one-click opt-out inside a countdown UX; revisit with pilot feedback.
- `description`/`due_hint` shown but not persisted: TaskCreate has no such fields; muted helper text is context, documented in the story.
- Task-block badge not per-field on title edit: the block itself is AI-originated; the marking stays truthful.

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- No existing test posted to the dialler status webhook (the `dclient` fixture overrides `get_redis` as a FastAPI dependency, but webhook handlers call it directly) — the new test monkeypatches `webhooks.get_redis` to the fixture's FakeRedis, reusing the `disposition_setup` env fixture.
- One lint round-trip: an unnecessary eslint-disable removed; tsc clean first pass.

### Completion Notes List

- **Backend delta**: `current_call_id` set on the agent-state hash at both dialler-status webhook branches (in-progress: `campaign_call.call_id or existing_call.id`; completed: conditional so a missing Call can't blank a known id); `current_contact_id` set at `dial_next` — which also blanks `current_call_id` at dial start so the previous call's id can't leak into the new call's ACW (hset merge semantics). `AgentStateRead` gains both fields (empty string = unknown; web treats falsy as absent). 2 tests: webhook puts call_id on state + survives completed; `/sessions/me` exposes both fields.
- **Web**: GET proxy `app/api/calls/[id]/ai-notes/route.ts`; `CallAINotes` type + `AgentState` fields in lib/api.
- **ACW pre-fill** (dialler page only): 2s poll gated on `useOrg().entitlements?.ai_assist` AND `current_call_id` — either missing means the pre-AI screen renders untouched. 404 = still pending, keep polling; `completed` → apply + stop; `failed` → stop + one muted "AI notes unavailable" line (also shown when entitled but no call id). Pre-fill skips fields the agent already touched (dirty ref); summary → note, suggested code → select (only if in the loaded codes), task_draft → checkbox+editable title block with description/due_hint as helper text. Per-field "AI-suggested" badges (Sparkles) disappear on edit. One "Clear AI suggestions" button resets everything to pre-AI defaults. Poll cleared on phase exit, submit, and in the existing unmount cleanup.
- **Save path unchanged**: disposition POST as before; confirmed task → existing `POST /api/tasks` (`title` + `contact_id` + priority) after the disposition — task failure toasts and never blocks dial-next. ACW timer/auto-disposition untouched.
- **Gate**: tsc clean, lint clean, pytest 309 green (307 + 2), ruff/format clean.

### File List

- apps/web/app/api/calls/[id]/ai-notes/route.ts (new)
- apps/web/app/(app)/campaigns/[id]/dialler/page.tsx (modified — AI notes poll, pre-fill, badges, clear, task block, save path)
- apps/web/lib/api.ts (modified — CallAINotes type, AgentState fields)
- apps/api/app/api/routes/webhooks.py (modified — current_call_id on both status branches)
- apps/api/app/services/dialler.py (modified — current_contact_id + call-id blanking at dial_next)
- apps/api/app/schemas/dialler.py (modified — AgentStateRead fields)
- apps/api/tests/test_dialler.py (modified — TestAgentStateCallIds, 2 tests)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified — status transitions)

## Change Log

- 2026-07-07: Story 2.3 implemented — ACW AI pre-fill (entitlement-gated 2s poll of GET /v1/calls/{id}/ai-notes, dirty-field-safe pre-fill with per-field AI badges, single clear action, task-draft confirm through the existing tasks endpoint, silent unavailability). Backend: call/contact ids exposed on agent state. Suite 309 green; tsc/lint clean.
- 2026-07-07: Applied adversarial code-review findings — in-flight fetch cancellation + timer-expiry field clearing (both HIGHs: previous call's AI content leaking into the next call), disposition res.ok gate before task creation (+ 500-char summary cap, callback-datetime guard), settled-outcome guard against effect re-runs, phase-safe task POST ordering, AI-only Clear semantics + callbackAt reset, mount-race default-code fix, honest AD-6 comment, free-text-org suggestions, status literal union + ""→None validator, 2 invariant tests. Suite 311 green; tsc/lint clean.
