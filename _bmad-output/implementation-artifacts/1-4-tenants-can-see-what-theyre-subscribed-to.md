---
baseline_commit: a2fb8b2
---
# Story 1.4: Tenants can see what they're subscribed to

Status: done

## Story

As an org owner,
I want Settings to show my active Services and the UI to explain what's unavailable,
So that my team isn't confused by missing features and I know what to ask Konnexa for.

## Acceptance Criteria

1. **Given** an authenticated tenant user, **when** `GET /v1/organizations/me` is called, **then** the response includes an `entitlements` map of the seven services → *effective* granted state (trial past expiry = false; computed by the same logic enforcement uses). `PATCH /v1/organizations/me` returns the same shape (settings page re-reads it after save).
2. **Given** an org with no effective messaging service (none of sms/whatsapp × in/out), **when** an agent loads the app, **then** the Inbox nav item is hidden; **and** an org without `voice:outbound` has the Dialler nav item hidden. While entitlements are still loading, nav renders complete (no flicker-hide of allowed items; UI never enforces — AD-3).
3. **Given** partial messaging (e.g. WhatsApp only), **when** an agent opens a conversation on the missing channel (e.g. SMS), **then** the thread is readable but the Reply composer is disabled with the upgrade prompt "SMS is not part of your subscription — contact Konnexa" (channel name matches the conversation's channel). Internal Notes remain fully usable on such conversations.
4. **Given** an org with zero effective outbound messaging services, **when** the agent views the Inbox, **then** the "New conversation" affordance is disabled with the same explanatory tooltip pattern.
5. **Given** the campaigns create form, **when** a channel's `{type}:outbound` is not effective, **then** that option is disabled in the campaign-type select with an explanatory `title`.
6. **Given** the Settings page, **when** it loads, **then** a read-only "Subscription" card lists all seven services with Active/Not included state and the hint to contact Konnexa to change the plan.
7. pr-validate green: ruff, pytest (new tests for AC-1 variants: trial org, bare org, expired trial), coverage floor holds; `npx tsc --noEmit` and `npm run lint` clean; e2e-smoke unaffected.

## Tasks / Subtasks

- [x] Task 1: API — entitlements on the org payload (AC: 1)
  - [x] `app/services/entitlements.py`: add `effective_entitlements(db, org_id) -> dict[str, bool]` — all seven services, absent = False, computed via the existing `_effective_grants` over `list_entitlements` (display path; do NOT touch `check_entitlement` or its cache).
  - [x] `app/schemas/auth.py`: `class OrgMeRead(OrgRead)` adding `entitlements: dict[str, bool]`.
  - [x] `app/api/routes/organizations.py`: both `GET /me` and `PATCH /me` switch to `response_model=OrgMeRead`; build the response by validating the ORM org then attaching the map (route stays thin — one service call).
- [x] Task 2: Web — org context provider (AC: 2, 3, 4, 5)
  - [x] New `apps/web/components/org-context.tsx` (`"use client"`): `OrgProvider` fetches `/api/organizations/me` once on mount, exposes `{ entitlements: Record<string, boolean> | null }` (null while loading/on error) via `useOrg()`. Pattern: `components/softphone-context.tsx`.
  - [x] Mount in `app/(app)/layout.tsx` wrapping `<AppShell>` (server layout stays trivial; provider is client).
- [x] Task 3: Web — nav visibility (AC: 2)
  - [x] `components/app-shell.tsx`: consume `useOrg()`; hide Inbox when entitlements loaded AND no messaging service effective; hide Dialler when loaded AND `voice:outbound` false. `entitlements === null` → show everything (loading = no hiding; server enforces anyway).
- [x] Task 4: Web — inbox composer + new-conversation gating (AC: 3, 4)
  - [x] `app/(app)/inbox/inbox-client.tsx`: with `useOrg()`, when the selected conversation's `channel_type` is `sms`/`whatsapp` and `{channel}:outbound` is not effective (and entitlements are loaded): in **Reply** mode disable Textarea + Send and render the upgrade prompt line ("<Channel> is not part of your subscription — contact Konnexa") in place of the composer hint; **Note** mode untouched. Thread stays fully readable.
  - [x] "New conversation" button: disabled with the tooltip (native `title`, existing house pattern) when entitlements are loaded and no outbound messaging service is effective.
- [x] Task 5: Web — campaigns channel select + settings card (AC: 5, 6)
  - [x] `app/(app)/campaigns/campaign-list.tsx`: disable non-entitled `{type}:outbound` options in the campaign-type select (`<option disabled title=...>`), default the select to the first entitled type.
  - [x] `app/(app)/settings/page.tsx`: "Subscription" card (read-only) — seven services with Active / Not included badges (reuse `SERVICE_LABELS` naming from the platform-admin page — define locally, do not import across route groups), plus "Contact Konnexa to change your subscription." Extend the local `OrgData` interface with `entitlements`.
- [x] Task 6: Tests + quality gate (AC: 1, 7)
  - [x] `tests/test_entitlements.py` or new `tests/test_org_me.py`: GET /me on the fully-granted conftest org → all seven true; on a bare org → all false; on a self-serve trial org → exactly whatsapp:in/out + voice:outbound true; expired-trial row → false. PATCH /me response also carries the map.
  - [x] Full pytest, ruff, `tsc --noEmit`, `npm run lint`; verify e2e smoke assumptions (trial orgs keep Inbox + Dialler visible — trial grants include messaging + voice:outbound, so existing Playwright specs are unaffected; confirm by grepping `e2e/` for nav assertions).

## Dev Notes

### Architecture guardrails (binding)

- **AD-3**: *the web UI never enforces* — every gate here is cosmetic state rendered from `entitlements` on `GET /v1/organizations/me`; the server (Story 1.2) is the enforcement. Loading/error state must fail-open in the UI (show affordances; server still denies).
- **AD-2**: do not add a second policy reader. `effective_entitlements()` is a *display* helper beside `entitlement_panel()` — it reuses `_effective_grants`, never the Redis cache, and never replaces `check_entitlement` at any boundary.
- Freshness: tenants see entitlement changes on next app load / provider fetch — enforcement immediacy was Story 1.3's cache invalidation; UI staleness after a staff toggle is acceptable and documented.

### Existing code you are extending (verified 2026-07-07)

- `app/api/routes/organizations.py` — 35 lines, `GET /me` + `PATCH /me`, both `response_model=OrgRead`, `get_current_user` returns `(user, membership)` tuple. `OrgRead` in `app/schemas/auth.py:110` (`from_attributes=True`).
- Tenant auth in web: cookie `token` → `Authorization: Bearer` via `app/api/_proxy.ts#proxyRequest`; proxy route `app/api/organizations/me/route.ts` already exists (GET+PATCH) — **no new proxy route needed**.
- `components/app-shell.tsx` — client component, static `nav` array lines 31–42, no props beyond children; mounted by the 5-line server layout `app/(app)/layout.tsx`. SoftphoneProvider (line ~103) is the provider-wrapping precedent.
- `app/(app)/inbox/inbox-client.tsx` — Reply composer lines ~1104–1210: Textarea `disabled={!selected}` (~1144), Send `disabled={!draft.trim() || !selected || sending}` (~1187), Reply/Note toggle ~1107–1131, send path `sendReply()` ~724 POSTs `{conversation_id, body, direction:"outbound"}` — channel comes from the conversation, so gate on `selected.channel_type`. `NewConversationModal` (~187–328) has **no channel picker** (server infers channel) — hence AC-4 gates the whole button only when *no* outbound messaging exists.
- `app/(app)/settings/page.tsx` — client component, `OrgData` interface lines 49–54, fetches `/api/organizations/me` line ~156, stack of `Card`s (Organisation ~570, Staff ~646, …). New card slots naturally after Organisation.
- `app/(app)/campaigns/campaign-list.tsx` lines ~178–181 — `campaign_type` select with voice/sms/whatsapp options.
- **No tooltip component exists** (`components/ui/` has no tooltip; no radix tooltip dep) — house pattern is native `title` attributes; the ACs' "tooltip" is satisfied with `title` + visible inline prompt for the composer (AC-3 needs visible text, not hover-only).
- **No tenant-side gating exists today** — greenfield on the web side; the only entitlement UI is platform-admin (Story 1.3).

### Semantics decided during analysis (do not re-litigate)

- `entitlements` map carries **effective** booleans only (no dates) — tenants don't see trial mechanics; the seven keys are always present.
- Nav hiding scope: Inbox (no messaging at all) + Dialler (no `voice:outbound`) only. Calls stays (history is readable data — mirrors the read-only inbound principle); Templates/Campaigns stay (server gates activation, Story 1.2).
- Notes are never gated — they're internal, not a channel send.
- Voice call buttons in inbox/contacts are NOT gated this story (epic AC covers messaging compose; softphone/dialler UX gating would touch the softphone context and is out of scope — server already denies).
- `ai_assist` shows in the Settings card but gates nothing in this story (Epic 2 consumes it).

### Test-harness intelligence (from 1.1–1.3)

- conftest `org` fixture = all seven granted; `plain_org`-style bare orgs for negative cases (see `tests/test_platform_entitlements.py`); self-serve trial via `POST /v1/auth/register` (see `tests/test_entitlements.py` patterns); autouse fakeredis isolates the entitlement cache.
- `GET /v1/organizations/me` needs a real user JWT (`get_current_user`), not just `X-Organization-Id` — follow `tests/test_members.py`/`test_auth.py` register-then-call patterns for the trial-org case; for the conftest org build a user+membership+token like `test_entitlement_enforcement.py#bare_auth`.
- Full suite currently 250 green, coverage 71%.

### Project structure notes

- Modified: `app/services/entitlements.py`, `app/schemas/auth.py`, `app/api/routes/organizations.py`; web: `app-shell.tsx`, `(app)/layout.tsx`, `inbox-client.tsx`, `settings/page.tsx`, `campaigns/campaign-list.tsx`.
- New: `apps/web/components/org-context.tsx`, API tests file.
- No migration, no new dependencies, no settings changes, no new proxy routes.

### References

- [Source: epics.md#Story 1.4] · [Source: prd.md#FR-4] · [Source: ARCHITECTURE-SPINE.md#AD-2, #AD-3]
- [Source: apps/web/app/api/_proxy.ts] · [Source: apps/web/components/softphone-context.tsx (provider pattern)]
- [Source: story 1.3 §Dev Notes + §Senior Developer Review (effective vs granted, string-safe error rendering, busy-state patterns)]

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context). Auditor: no AC hard-fails; convergence on the dead-tooltip and campaign-default findings.

### Action Items

- [x] [MED][all 3] Disabled buttons never show their `title` tooltip — the shared Button base class sets `disabled:pointer-events-none`, so AC-4's only explanation was invisible. Fix: title moved to a wrapper `<span>` around the New-conversation button (spans still get hover); dead `title` removed from the Send button (AC-3's visible amber prompt already explains it).
- [x] [MED][all 3] Campaign form defaulted to hardcoded "voice" and the submit button wasn't gated — an org without `voice:outbound` opened the form on a disabled option and could still create never-activatable campaigns. Fix: effect normalizes `campaign_type` to the first entitled type whenever entitlements load or the type becomes disabled (covers the post-create reset); Create button disabled while the selected type is missing.
- [x] [MED][edge] `PATCH /me` computed the entitlement map after commit — a read failure returned 500 with the rename already persisted ("saved but errored"). Fix: map is read before the write; failure now 500s with nothing written.
- [x] [LOW][edge] `db.get` returning None crashed `_org_me` with AttributeError → unstructured 500. Fix: `_my_org_or_404` guard on both endpoints.
- [x] [LOW][blind+edge] Settings Subscription card showed "Loading subscription…" forever on fetch failure. Fix: `orgLoadFailed` state renders an honest "couldn't load — reload to retry" message.
- [x] [LOW][edge] The active route's nav item could vanish mid-session when the async entitlement load resolved. Fix: nav filter always keeps the item matching the current pathname.

### Deferred (logged, owned)

- **`PATCH /v1/organizations/me` has no role restriction** (any active membership incl. `viewer` can rename the org / change timezone) — pre-existing, only re-shaped by this story. Logged in deferred-work.md; fix belongs with a broader roles pass.

### Dismissed (false positives / by-design)

- Inbox nav hidden for orgs with historical threads but zero messaging services — the epic AC mandates exactly this; deep links still work and the thread-readable rule holds inside the inbox.
- Composer gate skips channel types outside sms/whatsapp — voice conversations have no meaningful text reply; unknown channels fail open per AD-3 and the server enforces.
- Settings' hardcoded seven-service list could drift from the API — hypothetical version skew; matches the platform-admin page's house pattern.
- AC-5 realized with visible option-label suffix + inline prompt instead of `<option title>` — deliberate deviation: option titles are unreliable cross-browser; the visible text is strictly more explanatory. Recorded here.

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- RED: 5 new tests failed on missing `entitlements` key; GREEN after OrgMeRead + `effective_entitlements`.
- e2e sweep: no Playwright spec asserts on Inbox/Dialler nav or campaign select — trial orgs keep both visible (trial grants include whatsapp + voice:outbound).

### Completion Notes List

- API: `effective_entitlements()` display helper (all seven services, absent=False, same `_effective_grants` logic as enforcement — no cache, AD-2 intact); `OrgMeRead` schema; GET/PATCH `/v1/organizations/me` return the map; 404 guard; PATCH reads the map pre-commit.
- Web: `OrgProvider`/`useOrg` context (fetches once, null on failure = fail-open per AD-3) with `isServiceMissing`/`hasNoMessaging`/`hasNoOutboundMessaging`/`upgradePrompt` helpers; nav hides Inbox (no messaging) and Dialler (no voice:outbound) with active-route pinning; inbox Reply composer disabled with channel-matched upgrade prompt (Notes untouched, thread readable); New-conversation gated with working tooltip; campaign-type select disables non-entitled options, defaults to first entitled, submit gated; Settings "Subscription" card with Active/Not included badges + contact hint + honest error state.
- Quality gate: 255 tests green (5 new), coverage holds, ruff/format clean, tsc clean, lint 0 errors (1 pre-existing warning). No migration, no new deps.

### File List

- apps/api/app/services/entitlements.py (modified — effective_entitlements)
- apps/api/app/schemas/auth.py (modified — OrgMeRead)
- apps/api/app/api/routes/organizations.py (modified — entitlements on GET/PATCH /me, 404 guard, pre-commit read)
- apps/api/tests/test_org_me.py (new — 5 tests)
- apps/web/components/org-context.tsx (new — OrgProvider + gating helpers)
- apps/web/app/(app)/layout.tsx (modified — OrgProvider mount)
- apps/web/components/app-shell.tsx (modified — nav gating with active-route pinning)
- apps/web/app/(app)/inbox/inbox-client.tsx (modified — composer + New-conversation gating)
- apps/web/app/(app)/campaigns/campaign-list.tsx (modified — channel select gating + entitled default + submit gate)
- apps/web/app/(app)/settings/page.tsx (modified — Subscription card + error state)

## Change Log

- 2026-07-07: Story 1.4 implemented — tenant-visible entitlements: map on /organizations/me, nav hiding, composer/campaign gating, Settings Subscription card. 5 new tests; suite 255 green.
- 2026-07-07: Applied adversarial code-review findings — working tooltip on disabled New-conversation, campaign default/submit entitlement-aware, PATCH /me pre-commit map read, 404 guard, settings error state, active-route nav pinning.
