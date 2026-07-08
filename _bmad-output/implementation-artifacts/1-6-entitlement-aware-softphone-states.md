---
baseline_commit: 6cbd41ca7ef9959d7919ac024a14dc61c9410276
---

# Story 1.6: Entitlement-aware softphone states

Status: done

## Story

As an agent in an org that isn't subscribed to voice,
I want the softphone to explain why calling is unavailable instead of showing a red error,
so that a missing service reads as a subscription state, not a broken product.

Origin: queued story "A+B" agreed 2026-07-08 — `deferred-work.md` § "Queued story: entitlement-aware softphone states". Late addition to Epic 1 (tenant-visible entitlement state, FR-4): the softphone is the one surface story 1.4 missed. Without it, every user on a non-voice tier sees a permanent red "Error — Could not fetch voice token" chip.

## Acceptance Criteria

1. **A — don't attempt.** Given entitlements are loaded and BOTH `voice:inbound` and `voice:outbound` are not effective, when the app shell renders, then the softphone never requests `/api/voice/token`, and renders a muted subscription state: copy exactly `Voice calling isn't part of your subscription — contact Konnexa`, no availability toggle, no dial pad, no red/error tone anywhere in the widget (header badge neutral/slate).
2. **Fail-open on unknown.** Given `entitlements === null` (still loading, or `/organizations/me` failed), the widget renders and behaves exactly as today. Loading state never hides or disables anything (AD-3: the web UI never enforces; the server is the enforcer).
3. **B — 403 entitlement\_missing.** Given a voice-token fetch returns 403 with `detail` starting `entitlement_missing`, then the widget shows the same subscription state as AC-1 (not red). This covers a stale client entitlements map (grant revoked mid-session).
4. **B — 503 unprovisioned.** Given a voice-token fetch returns 503 (backend: `Missing Twilio config: …`), then the widget shows a neutral provisioning state: copy exactly `Voice is being set up for your workspace`. No red, no retry button.
5. **B — genuine failure keeps red + gains retry.** Given the voice-token fetch rejects (network) or returns any other non-ok status (500/502/504…), then the existing error state shows WITH a Retry button that re-runs device init. Red is reserved for this case only. The network-rejection path must be caught — today `initDevice()`'s un-caught `fetch` rejection escapes the `void initDevice()` call in the availability effect as an unhandled promise rejection.
6. **Single seam.** The "does this org have voice at all" decision is exported as one helper `canUseVoice(entitlements)` in `org-context.tsx`, used by the softphone (and only place to grow the parked per-user-privileges condition later). Semantics mirror `hasNoMessaging`: returns `false` only when entitlements are loaded AND both voice services are not effective; `null` → `true` (fail-open).
7. **Inbound-only orgs can't dial.** Given `voice:inbound` effective but `voice:outbound` not, the widget still registers (receiving works — the token grant is inbound-only by design), but the Call button is disabled with helper text `upgradePrompt("voice")` — same pattern as the 1.4 composer gating. (Without this, dialing fails inside the Twilio SDK and lands in the red error state.)
8. **Gates.** `npx tsc --noEmit` and `npm run lint` clean from `apps/web/`; new Playwright spec passes locally; backend suite untouched and green (`cd apps/api && python3 -m pytest -q` — expect 400) — this story makes NO backend change.

## Tasks / Subtasks

- [x] Task 1: `canUseVoice` helper (AC: 6, 1, 2)
  - [x] In `apps/web/components/org-context.tsx`, add `VOICE_SERVICES = ["voice:inbound", "voice:outbound"]` and export `canUseVoice(entitlements: Entitlements | null): boolean` returning `entitlements === null || VOICE_SERVICES.some((s) => entitlements[s] === true)`. Doc comment: this is the seam — per-user voice privileges become one extra condition here (see parked-ideas), plus the AD-3 display-only reminder.
- [x] Task 2: A-state in the widget (AC: 1, 2)
  - [x] `apps/web/components/softphone.tsx`: read `const { entitlements } = useOrg()` (Softphone renders inside `OrgProvider` via `app/(app)/layout.tsx` → `AppShell`).
  - [x] When `!canUseVoice(entitlements)`: render the widget shell (header button with neutral slate dot + badge, e.g. "Unavailable") whose expanded body contains ONLY the subscription copy — no availability toggle, no reason picker, no dial pad, no Call button. Never run `initDevice`.
  - [x] Guard the click-to-call effect (`pendingDial`): when the gate is closed, still expand the widget (so a Contacts "Call" click shows the explanation) but consume `clearPendingDial()` without dialing.
  - [x] The availability-mount `GET /api/voice/availability` fetch may remain (harmless, not entitlement-gated), or skip it while gated — dev's choice; do NOT PATCH availability from a gated widget.
- [x] Task 3: B mapping in `initDevice` + retry (AC: 3, 4, 5)
  - [x] Replace the flat `!res.ok → setError("Could not fetch voice token")` with: parse `(await res.json().catch(() => null))?.detail`; 403 + detail startsWith `entitlement_missing` → subscription state (same render as AC-1); 503 → provisioning state; anything else → existing error state. Wrap the fetch in try/catch: rejection → error state.
  - [x] Model the gate as one widget-level state, e.g. `voiceGate: "ok" | "no-subscription" | "provisioning"` alongside `PhoneStatus` (A sets it from entitlements; B sets it from the response). Keep `PhoneStatus` values unchanged.
  - [x] Retry button in the error state: reuse the existing reinit mechanism — clear `error`, set status `idle`, `setDeviceKey((k) => k + 1)` (the availability effect re-runs `initDevice` when `availability === "available" && !deviceRef.current`).
  - [x] Leave the `tokenWillExpire` and visibilitychange refresh handlers as-is (they only run with a live device and already ignore `!res.ok` silently).
- [x] Task 4: Outbound-gated Call button (AC: 7)
  - [x] When `isServiceMissing(entitlements, "voice:outbound")` (and the widget is otherwise live, i.e. inbound-only org): disable the Call button and dial input, show `upgradePrompt("voice")` as muted helper text (reuse the import from org-context). Also skip auto-dial in the `pendingDial` effect in this state.
- [x] Task 5: e2e + gates (AC: 8)
  - [x] New `apps/web/e2e/softphone.spec.ts`: register a trial org via `POST {API}/v1/auth/register` (grants whatsapp:in/out + voice:outbound only — auth.spec.ts pattern); get org id via `GET {API}/v1/organizations/me` with the returned bearer token; `platformToken(request)` (helpers.ts) then `PATCH {API}/internal/platform/orgs/{id}/entitlements` body `{ "changes": { "voice:outbound": false } }` (admin bootstrap via helpers is platform_admin, passes `require_admin`); log in through the UI; assert the subscription copy is visible and no `/api/voice/token` request fired (register a `page.on("request")` listener before navigation).
  - [x] Gates: `cd apps/web && npx tsc --noEmit && npm run lint`; run the new spec (`npm run e2e -- softphone.spec.ts` — needs the API on 127.0.0.1:8000, see `e2e/start-api.sh`; Playwright config builds with `next build && next start`, never `next dev` — hydration races). Confirm `cd apps/api && python3 -m pytest -q` still green/untouched.

### Review Findings

- [x] [Review][Decision] Gated widget strands the agent "available" server-side — RESOLVED (user chose auto-set offline): when the gate engages and no call is live, the widget PATCHes availability to offline; routing stops offering calls; device teardown rides the existing offline path.
- [x] [Review][Patch] HIGH — Gate engaging mid-call/wrap-up preempts the body (Hang-up/ACW form vanish) and never tears the Device down; 403/503 mapping also clobbers `status` unconditionally to idle, discarding an in-progress wrap-up [apps/web/components/softphone.tsx]
- [x] [Review][Patch] MED — `voiceGate` is a one-way dead-end: no recovery from "provisioning"/"no-subscription" (B-derived) except full page reload; fix = re-check on tab refocus (visibilitychange), no button (AC-4 keeps no-retry UI) [apps/web/components/softphone.tsx:86]
- [x] [Review][Patch] MED — 503 classified as "provisioning" on status code alone; an infra 503 (ingress during deploy/cold start) masquerades as "being set up"; fix = require detail prefix `Missing Twilio config`, else red+Retry (amends AC-4 wording) [apps/web/components/softphone.tsx]
- [x] [Review][Patch] MED — Retry is a no-op when a broken Device still exists (`device.on("error")` non-31205) since the init effect requires `!deviceRef.current`; also leaves stale `callRef`; fix = destroy device + clear callRef in handleRetry [apps/web/components/softphone.tsx]
- [x] [Review][Patch] MED — e2e "no token fetch" assertion is vacuous: fresh users default availability=offline so no fetch happens with or without the gate; fix = PATCH the agent available via API before login [apps/web/e2e/softphone.spec.ts]
- [x] [Review][Patch] LOW — A-invariant race: availability resolving before entitlements lets a voice-less org fire one token fetch (403 → graceful B-state); fix = expose `entitlementsLoaded` from OrgProvider and hold device init until settled (fail-open preserved: load failure still initializes) [apps/web/components/org-context.tsx]
- [x] [Review][Patch] LOW — Inbound-only org sees "Voice is not part of your subscription" while receiving voice calls, and the prompt renders during incoming/in-call/wrap-up; fix = outbound-specific copy, shown only with the dial view [apps/web/components/softphone.tsx]
- [x] [Review][Patch] LOW — pendingDial with `outboundMissing` prefills a number into a disabled input and pins `activeContact` in the header for the session; fix = expand + prompt without prefilling [apps/web/components/softphone.tsx]
- [x] [Review][Patch] LOW — pendingDial arriving during the entitlements-null window auto-dials on an inbound-only org → cryptic Twilio SDK error (token has no outgoing app sid); fix = defer processing until entitlements settle (queue, don't drop) [apps/web/components/softphone.tsx]
- [x] [Review][Patch] LOW — Success-path `res.json()` and `device.register()` rejections escape `initDevice` (pre-existing adjacency); `dial()` can strand "Connecting…" with no error/Retry; fix = wrap in try/catch → error state [apps/web/components/softphone.tsx]
- [x] [Review][Defer] LOW — SSE `inboundCallId` captured while gated is never cleared; a later call's ACW could pin the wrong call id [apps/web/components/softphone-context.tsx] — deferred, pre-existing SSE pattern, unreachable-in-practice after the availability/gate fixes

## Dev Notes

### Scope guardrails

- **Frontend-only.** `GET /v1/voice/token` already enforces via `ensure_any_entitled` and grants outbound capability only with `voice:outbound` (`apps/api/app/api/routes/voice.py:70-116`). Do not touch the API, migrations, or pytest suite.
- Files touched: `apps/web/components/softphone.tsx` (UPDATE), `apps/web/components/org-context.tsx` (UPDATE, additive), `apps/web/e2e/softphone.spec.ts` (NEW). Nothing else. `softphone-context.tsx` and `app-shell.tsx` need no change.
- The dialler page (`app/(app)/campaigns/[id]/dialler/page.tsx`) has its own entitlement handling and its nav item is already hidden without `voice:outbound` (`app-shell.tsx:57`) — out of scope.
- Contacts/Calls "Call" buttons (`requestDial`) stay ungated — clicking them opens the widget, which now explains itself. That IS the intended UX; don't add tooltips across those pages.

### Current widget behavior (read before editing — softphone.tsx is 657 lines)

- State machine: `PhoneStatus = idle|connecting|ringing|in-call|incoming|wrap-up|error` + separate `AvailabilityStatus`. Device lifecycle: availability → `available` triggers `initDevice()` (dynamic-imports `@twilio/voice-sdk` ^2.18.3, fetches `/api/voice/token`, registers); `offline` destroys. `deviceKey` bump re-triggers init (used today for Twilio error 31205 token-expiry silent reinit — reuse for Retry).
- Token fetch sites: `initDevice` (line ~172, the one to map), `tokenWillExpire` handler, visibilitychange refresh — the latter two only refresh an existing device, leave them.
- `dial()` calls `initDevice()` lazily if no device; on `null` return it currently just returns — with B mapping, the gate state set inside `initDevice` is the user feedback; make sure `status` doesn't stay `connecting` forever (reset to `idle` on any non-ok path).
- Must preserve: ACW wrap-up flow (`inboundCallId` from SSE via softphone-context), presence-deferred-until-idle logic, auto-expand on activity, availability PATCH semantics. None of these should be reachable while the A-state renders, but do not restructure them.

### Error body contract (verified in code, don't guess)

- Next proxy `app/api/voice/token/route.ts` passes upstream status AND body through unchanged (401 `{error}` only when no cookie).
- FastAPI wraps all HTTPExceptions in an RFC-7807-ish envelope `{type, title, status, detail}` (`apps/api/app/core/errors.py:22-39`). So parse `body.detail`:
  - 403 → `"entitlement_missing: voice:inbound or voice:outbound"` (`services/entitlements.py:140`, note the space after the colon — match `detail.startsWith("entitlement_missing")`, not an exact string).
  - 503 → `"Missing Twilio config: …"` (voice.py:89-93). Status code alone is enough to classify; don't parse the 503 detail.

### Copy (exact strings, from the agreed design)

- No subscription (AC-1/AC-3): `Voice calling isn't part of your subscription — contact Konnexa`
- Provisioning (AC-4): `Voice is being set up for your workspace`
- Outbound-gated helper text (AC-7): `upgradePrompt("voice")` → "Voice is not part of your subscription — contact Konnexa"

### Patterns from story 1.4 (follow, don't reinvent)

- `org-context.tsx` helper style: `isServiceMissing` returns true only when loaded-and-missing; `hasNoMessaging` = every-service-missing over a const list. `canUseVoice` is the same shape inverted — keep it in this file with the same doc-comment voice.
- Display-only gating: muted text + disabled controls, never a browser tooltip lib; see composer gating `app/(app)/inbox/inbox-client.tsx:1160-1200` and campaign type select `campaign-list.tsx:196-220`.
- Fail-open is deliberate and reviewed (1.4): `entitlements === null` must render the full widget. Don't "fix" it.

### Testing standards

- No frontend unit-test framework exists (no vitest/jest) — do NOT add one for this story. Logic assurance = the e2e spec + tsc + lint; the `canUseVoice` truth table is trivial enough to verify by review.
- e2e harness facts: `playwright.config.ts` starts `next build && next start` + expects API at `127.0.0.1:8000` (see `e2e/start-api.sh`; it blanks Twilio creds — a real subaccount was once created before that guard). `helpers.ts` gives `platformToken()` (bootstraps `e2e-admin@example.com`, platform_admin). Trial orgs from `/v1/auth/register` get whatsapp:in/out + voice:outbound (`grant_trial_entitlements`), so revoking `voice:outbound` yields a genuinely voice-less org for state A. Entitlement cache is invalidated post-PATCH server-side; do the PATCH before the UI login so `/organizations/me` reads the final map.
- B-states (403/503/network) are impractical in e2e (would need Twilio-config manipulation or request interception of a same-origin proxy). Cover AC-1/AC-6 in e2e; AC-3/4/5 verify by code review + the manual checklist below.
- Manual verification (dev, against local stack): with a full-grant org the widget must behave exactly as before (regression); kill the API mid-session and hit Retry to see the red path recover.

### Previous-story intelligence

- 1.4 review shipped clean but its scope note said "softphone was the one surface missed" — this story closes it. 1.4 established that nav/composer gating caused zero e2e fallout because trial orgs keep messaging + voice:outbound; this story's e2e must therefore create its OWN revoked org, never mutate the shared/e2e-default entitlements.
- Epic 1 conventions: single commit per story (feature + review fixes together) only after user approval; lint gate is `ruff check .` from `apps/api` if api files were touched (they must not be, here).
- Deferred, do not attempt: per-user channel privileges (parked with trigger), entitlement cache-race hardening (1.3 deferral), any backend envelope change to match AD-3's `{"error": …}` shape — the shipped string-detail contract is what the frontend parses.

### Project Structure Notes

- All web code lives flat under `apps/web/` (no `src/`): `components/`, `app/(app)/…`, `e2e/`. Path alias `@/` = `apps/web/`.
- New e2e spec sits beside the existing five in `apps/web/e2e/`. CI `e2e-smoke` job runs the suite on web-path PRs (~3.5 min budget — one focused spec, no gratuitous waits).

### References

- [Source: _bmad-output/implementation-artifacts/deferred-work.md § Queued story (A+B design, agreed 2026-07-08)]
- [Source: _bmad-output/planning-artifacts/architecture/architecture-konnexa-2026-07-07/ARCHITECTURE-SPINE.md#AD-3 (web renders, server enforces)]
- [Source: _bmad-output/planning-artifacts/epics.md#Story-1.4 (upgrade-prompt copy standard)]
- [Source: apps/web/components/softphone.tsx (state machine, initDevice, deviceKey reinit)]
- [Source: apps/web/components/org-context.tsx (Entitlements, isServiceMissing, upgradePrompt)]
- [Source: apps/api/app/api/routes/voice.py:70-116 (token endpoint: ensure_any_entitled, 503 config check, outbound-only grant)]
- [Source: apps/api/app/core/errors.py:22-39 (problem envelope → parse `detail`)]
- [Source: apps/web/e2e/helpers.ts + auth.spec.ts (register/login/platformToken patterns)]
- [Source: apps/api/app/api/routes/platform_admin.py:833-889 (entitlements PATCH `{"changes": {...}}`, require_admin)]

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- e2e first run: `npx playwright test softphone.spec.ts` → 1 passed (10.8s); API access log confirmed zero `GET /v1/voice/token` requests during the voice-less session.
- Full suites: Playwright 8/8 passed (7 pre-existing + 1 new); `pytest -q` 400 passed; `ruff check .` + `ruff format --check .` clean (api untouched, verified anyway); `tsc --noEmit` + `eslint .` clean.

### Completion Notes List

- Implemented exactly as spec'd: `canUseVoice(entitlements)` seam in org-context.tsx; widget-level `VoiceGate` state (`"ok" | "no-subscription" | "provisioning"`) kept separate from `PhoneStatus`; A derives from entitlements, B from the token-mint response (403 `entitlement_missing*` → no-subscription, 503 → provisioning, else red + Retry).
- Gate branches reset `status` to `idle` so a `dial()`-path failure can't strand the widget in "connecting"; the previously un-caught `fetch` rejection in `initDevice` is now caught (AC-5's unhandled-promise-rejection fix).
- Retry reuses the existing `deviceKey` reinit mechanism (same path as the Twilio 31205 silent reinit). The device-init effect is additionally guarded by `gateReason === null` so a gated widget never fetches a token.
- Click-to-call while gated: widget expands and shows the explanation, `pendingDial` is consumed without dialing; inbound-only orgs (voice:inbound without voice:outbound) get a disabled dial input/Call button with `upgradePrompt("voice")` helper text and no auto-dial.
- Header in gated state: slate dot, slate badge ("Unavailable" / "Setting up"), title fixed to "Softphone". Kept the availability-mount GET (harmless; per story Task 2 this was dev's choice) — a gated widget never PATCHes availability since the toggle isn't rendered.
- AC-1/2/6 covered by the new e2e spec (voice-less org via trial-grant revocation; asserts copy, absent dial pad/toggle, no "Error" badge, zero token requests). AC-3/4/5/7 verified by code review per the story's testing note — B-states are impractical to fabricate in e2e without request interception; the mapping is 12 lines in one function.
- No backend, migration, or dependency changes. AC-2 fail-open preserved: `canUseVoice(null) === true` renders the widget exactly as before.

- ✅ Addressed code review findings — 11 items resolved (1 decision + 10 patches), 1 deferred to deferred-work.md, 1 dismissed. Key hardening: `gateActive` (gate never preempts a live call/wrap-up; device torn down only at rest), 403/503 mapping requires the backend detail marker (bare infra 503 stays red+Retry — amends AC-4 wording) and only downgrades a resting status, auto-offline PATCH when gated (agent no longer phantom-routable), `voiceGate` re-checks on tab refocus, `handleRetry` destroys a broken Device + clears stale callRef, `entitlementsLoaded` settled-flag holds device init and pendingDial until the map settles (fail-open preserved on load failure), outbound-missing copy corrected ("Outbound calling is not part of your subscription — contact Konnexa") and confined to the dial view with no prefill into disabled controls, success-path `res.json()`/`device.register()` wrapped (no more stuck "Connecting…"), e2e made non-vacuous by persisting the agent available pre-login. Post-fix gates: tsc/eslint clean, Playwright 8/8, backend verified untouched.

### Change Log

- 2026-07-08: Story 1.6 implemented — entitlement-aware softphone states (A: no-attempt muted subscription state; B: token-failure mapping with Retry reserved for genuine failures; `canUseVoice` seam; inbound-only dial gating). New e2e spec; suites 8/8 e2e + 400 pytest green.
- 2026-07-08: Addressed code review findings — 11 items resolved (3-layer review: Blind Hunter, Edge Case Hunter, Acceptance Auditor), 1 deferred, 1 dismissed. All gates re-run green.

### File List

- apps/web/components/org-context.tsx (modified — added `VOICE_SERVICES` + `canUseVoice`)
- apps/web/components/softphone.tsx (modified — VoiceGate state, B-mapping in initDevice, gated render, Retry, outbound gating)
- apps/web/e2e/softphone.spec.ts (new — state-A e2e)
- _bmad-output/implementation-artifacts/1-6-entitlement-aware-softphone-states.md (story record)
- _bmad-output/implementation-artifacts/sprint-status.yaml (status tracking)
