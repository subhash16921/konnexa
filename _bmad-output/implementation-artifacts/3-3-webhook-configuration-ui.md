---
baseline_commit: 6593f72
---
# Story 3.3: Webhook configuration UI

Status: done

## Story

As an org admin,
I want to create and manage lead webhooks in Settings,
So that connecting a new lead source is self-service (FR-9, realizes UJ-3).

## Acceptance Criteria

1. **Given** Settings → Lead Sources, **when** an admin creates a webhook (name, field mapping, automation options), **then** the URL + token are displayed once with copy buttons and Zapier/Pabbly/generic-webhook setup snippets.
2. **Given** existing webhooks, **then** the list shows name, created date, last-delivery timestamp and status, with revoke (delete) requiring confirmation, **and** the last 10 raw deliveries are viewable per webhook for debugging.
3. Gates: full pytest green, ruff clean, `tsc --noEmit` + `next lint` clean.

## Tasks / Subtasks

- [x] Task 1: Management API endpoints in `app/api/routes/leads.py` (AC: 1, 2)
  - [x] `GET /v1/leads/webhooks` (owner/admin): org's configs ordered created_at desc — `{id, name, field_mapping, automation, last_delivery_at, last_delivery_status, created_at}`. **Never expose token_hash** (schema without it — `LeadWebhookRead`).
  - [x] `DELETE /v1/leads/webhooks/{id}` (owner/admin): org-scoped lookup (id + membership org), 404 when absent/foreign, 204 on delete. This is revoke — the token dies with the row (resolves the 3-1 review deferral "token lifecycle: revoke").
  - [x] `GET /v1/leads/webhooks/{id}/deliveries` (owner/admin): last 10 `webhook_events` rows for this config via `provider='lead_webhook' AND provider_event_id LIKE '{id}:%'`, ordered received_at desc — `{id, received_at, status, error, raw_payload}`.
- [x] Task 2: Web proxy routes (AC: 1, 2)
  - [x] `apps/web/app/api/leads/webhooks/route.ts` (GET, POST → `/leads/webhooks`), `.../webhooks/[id]/route.ts` (DELETE), `.../webhooks/[id]/deliveries/route.ts` (GET) — all one-liners via `proxyRequest` (`app/api/_proxy.ts` pattern, e.g. tags).
- [x] Task 3: Lead Sources card (AC: 1, 2)
  - [x] New `apps/web/components/lead-sources-card.tsx` (client component); mount it in Settings right column REPLACING the placeholder "Webhooks — coming soon" card (page.tsx ~line 1273). Visible-with-actions only for owner/admin (page already tracks `currentUserRole`); hide the card entirely for other roles (config is admin-domain).
  - [x] List: name, created date, last delivery (relative time + status badge: ok=emerald / invalid=amber / error=rose / never=muted). Per row: "Deliveries" expander fetching the last-10 endpoint lazily (pretty-printed `raw_payload` in a scrollable `<pre>`, status + error per row) and a revoke Trash button → existing `ConfirmModal`.
  - [x] Create form (collapsed behind "Add lead source" button): name (required, ≤72); optional field-mapping rows (payload key → target select: phone/name/email/custom…); automation: "Create follow-up task" toggle + title input (default "Follow up with {name}", helper text for {name} {phone} {source}); "Enrol in campaign" select fed from existing `GET /api/campaigns` (id+name; empty option = off). POST body matches `LeadWebhookCreate`/`LeadAutomation` contract exactly.
  - [x] Success state (token shown ONCE): URL + token with copy buttons (reuse the settings page's copy pattern), amber "save it now — shown only once" note, and three setup snippets in tabs or stacked blocks: **Generic** (curl POST with Authorization: Bearer header), **Zapier** (Webhooks by Zapier → POST, JSON, header instructions), **Pabbly** (Connect → API/webhook module, same fields). Snippets embed the real URL + token + a sample JSON body derived from the entered field mapping. Header auth is the documented-primary method; mention `?token=` only as fallback (3-1 review deferral).
- [x] Task 4: Tests + gates (AC: 3)
  - [x] `tests/test_leads.py`: list returns own configs only (cross-org decoy) and NO token material in the response JSON (assert "token" not in keys, no 64-hex values); delete → 204 + row gone + subsequent inbound POST with its token → 401; foreign-org id → 404; agent role → 403 on all three; deliveries endpoint returns ≤10, newest first, only this config's events (decoy config + decoy org events).
  - [x] Gates: full pytest; ruff; `cd apps/web && npx tsc --noEmit && npm run lint`.

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context; combined 3.3+3.4 batch). Auditor verdict: ACCEPT — gates independently re-run (383 pre-fix; post-fix 388).

### Action Items

- [x] [MED][blind+edge] Deliveries expander cached failures as a permanent "No deliveries yet." (empty array stored on non-2xx, never refetched; double-set bug; unhandled rejection on network throw). Fix: always refetch on expand, explicit error state with retry hint, try/catch.
- [x] [MED][edge+blind] Webhook-list fetch failure rendered the empty state ("No lead sources yet") — indistinguishable from data loss. Fix: loadError state with Retry button; campaigns fetch and clipboard writes also caught (toast on copy failure).
- [x] [MED][blind] Deliveries LIKE query was an unindexed scan of the shared webhook_events table — `varchar_pattern_ops` index added (rides the 202607070005 migration) plus an explicit org filter (belt-and-braces tenant scoping).
- [x] [LOW][blind+edge] Revoke modal promised "Delivery history is kept" but the only read path 404s post-delete — copy corrected ("no longer viewable here").
- [x] [LOW][edge] Empty/garbage mapping targets accepted end-to-end (web kept key-only rows; backend allowed "" targets → contact.metadata[""] on every delivery). Fix: web requires key+target per row; backend validator rejects empty targets (+ test).
- [x] [LOW][blind] 422 details rendered as a raw JSON blob in the form error — pydantic error arrays now formatted to messages.
- [x] [LOW][blind] Delivery status vocabulary mismatch (expander mapped failed→"error" while the card showed "invalid") — expander now shows the event's own status with styled processed/failed badges.
- [x] [LOW][auditor] Agent-403 coverage extended to the deliveries endpoint (was 2/3).

### Dismissed (by-design / pre-existing)

- `?token=` omitted from setup snippets (safer than the spec's "mention as fallback").
- Proxy path interpolation without re-encoding — pre-existing pattern across all `[id]` proxies; backend authz holds; noted for a platform-wide pass.
- Revoke race: a delivery already past token resolution completes (single lead, automation guards handle the deleted config).
- 1.5s copied-icon timer not cleared on unmount — cosmetic.

## Dev Notes

### Architecture guardrails (binding)

- **AD-1**: routes thin — list/delete/deliveries are simple org-scoped queries, no service layer needed beyond what exists.
- **NFR-1**: token_hash never leaves the API; delete = revoke (no soft-disable flag in scope).
- **Scope fence**: no token rotation endpoint (deferred-work notes it; revoke+recreate covers the pilot), no edit/update endpoint (delete + recreate; keeps the token-shown-once invariant simple), no CTWA (3.4).
- UX: existing shadcn/Tailwind conventions govern (epics.md UX Design Requirements) — mirror the Phone numbers card structure (list → info blocks → form) in the same right column.

### Codebase facts (verified 2026-07-07, working tree)

- API: `routes/leads.py` has create + inbound; `require_role("owner", "admin")` dep pattern in place; `LeadWebhook` has `last_delivery_at/_status` maintained by `_finalize_delivery`; deliveries are keyed `{config.id}:{suffix}` in `webhook_events.provider_event_id` (LIKE prefix query works; index exists on organization_id only — 10-row scans fine at pilot scale).
- Web proxy: `app/api/_proxy.ts` `proxyRequest(req, path)` maps to `${API}/v1{path}` with cookie token; tags route is the minimal example; dynamic segments use `[id]/route.ts` with `params` (check an existing `[id]` route for the Next 15 async-params signature).
- Settings page: `apps/web/app/(app)/settings/page.tsx` (client, 1376 lines) — right column ~1135-1300; placeholder Webhooks card at ~1273-1285 gets replaced; `currentUserRole` state exists; copy-button pattern at ~1205-1222; `ConfirmModal` component imported at top; `toast` from sonner for success/error.
- Campaigns list for the enrolment select: web proxy `GET /api/campaigns` exists (used by Campaigns screen) — returns org campaigns; filter client-side to non-archived.
- Tests: `test_leads.py` has `_register`/`_auth`/`_make_config`/`_post_lead` helpers; suite baseline 365 (post-3.2). Web gates commanded from `apps/web` (`npx tsc --noEmit`, `npm run lint`) — matches stories 2.3/2.4.

### Semantics decided during analysis (do not re-litigate)

- Delete is hard revoke (row gone, token dead instantly); deliveries history survives in `webhook_events` (events reference the config only via the key prefix).
- No update/rotate endpoints in 3.3 — recreate is the rotation story for the pilot.
- Card hidden for non-admin roles entirely (no read-only view — lead-source config is admin-domain, matching the platform's admin-panel convention).
- Deliveries fetched lazily per-webhook on expand (10 rows, no polling).

### Project structure notes

- NEW: `apps/web/components/lead-sources-card.tsx` · `apps/web/app/api/leads/webhooks/route.ts` · `.../[id]/route.ts` · `.../[id]/deliveries/route.ts`.
- MODIFIED: `apps/api/app/api/routes/leads.py` (+3 endpoints) · `apps/api/app/schemas/leads.py` (LeadWebhookRead, DeliveryRead) · `apps/web/app/(app)/settings/page.tsx` (mount card) · `apps/api/tests/test_leads.py`.
- No migration, no new deps.

### References

- [Source: epics.md#Story 3.3] · [Source: prd.md#FR-9] · [Source: ARCHITECTURE-SPINE.md#AD-1, #Consistency Conventions]
- [Source: story 3-1 (create endpoint, token-once, deferred token-lifecycle items)] · [Source: story 3-2 (automation contract for the form)] · [Source: settings page phone-numbers card (UI pattern)]

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- tsc + eslint green on first run; API tests green on first run after fixing a fixture-scope miss in the direct-guard test earlier in the epic.

### Completion Notes List

- API: `GET /v1/leads/webhooks` (org list, newest first, `LeadWebhookRead` — token material structurally excluded), `DELETE /v1/leads/webhooks/{id}` (hard revoke; 404 for foreign/malformed ids; delivery history survives in webhook_events), `GET .../deliveries` (last 10 via the `{config_id}:` key prefix, newest first). All owner/admin via `require_role`.
- Web proxies: 3 one-liner routes via `proxyRequest` (Next 15 async-params signature).
- `LeadSourcesCard` (new component) replaces the placeholder Webhooks card in Settings' right column, rendered only for owner/admin. List shows name/created/last-delivery + status badge (ok/invalid/error/never) and automation chips; lazy per-webhook deliveries expander (status, error, pretty raw payload); revoke via the shared ConfirmModal.
- Create form: name, optional mapping rows (payload key → target datalist), auto-task toggle + title (placeholder helper), campaign select fed from /api/campaigns filtered to unfinished. Body matches the 3.2 `LeadAutomation` contract exactly.
- One-time reveal: URL + token copy blocks in an amber "shown only once" panel plus three setup snippets (curl with Authorization header as the documented-primary auth, Zapier, Pabbly) embedding the real URL/token and a sample body derived from the entered mapping. Dismissed explicitly ("Done — I saved the token").
- Tests (5): own-org list without token material (cross-org decoy), delete revokes the live token (subsequent inbound 401), foreign-org 404 (delete + deliveries, row untouched), agent 403 on management, deliveries capped at 10 / newest-first / config-scoped (12 failed deliveries + decoy org traffic).
- Gates: 379 passed (374 + 5), ruff clean, `tsc --noEmit` + `next lint` clean.

### File List

- apps/api/app/api/routes/leads.py (modified — list/delete/deliveries endpoints)
- apps/api/app/schemas/leads.py (modified — LeadWebhookRead, LeadDeliveryRead)
- apps/api/tests/test_leads.py (modified — 5 management tests)
- apps/web/app/api/leads/webhooks/route.ts (new)
- apps/web/app/api/leads/webhooks/[id]/route.ts (new)
- apps/web/app/api/leads/webhooks/[id]/deliveries/route.ts (new)
- apps/web/components/lead-sources-card.tsx (new)
- apps/web/app/(app)/settings/page.tsx (modified — mount LeadSourcesCard)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified)

## Change Log

- 2026-07-07: Story 3.3 implemented — lead webhook management API (list/revoke/deliveries), web proxies, and the Settings Lead Sources card (one-time token reveal with curl/Zapier/Pabbly snippets, delivery health, lazy last-10 deliveries debugger, confirmed revoke). Suite 379 green; tsc+lint clean.

- 2026-07-07: Applied code-review findings — deliveries expander error/refetch semantics, list-load error state, pattern-ops index + org filter on deliveries, honest revoke copy, mapping-target validation both sides, formatted 422s, status-badge consistency, deliveries 403 coverage. Suite 388 green.
