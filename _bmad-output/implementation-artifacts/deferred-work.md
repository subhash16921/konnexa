
## Deferred from: code review of 1-3-platform-admin-entitlement-management (2026-07-07)

- Cache-aside repopulation race: a tenant request reading pre-commit DB state can re-cache a stale grant map right after the admin's post-commit invalidation, honoring a revoked grant for up to the 300s TTL. Pre-existing 1.1/1.2 design (same family as the 1.2 TOCTOU deferral). Fix candidates: delayed double-delete or versioned cache keys — only if sub-5-min revocation becomes a requirement.
- Stale `before` values in entitlement audit meta under concurrent admin PATCHes (read-then-write snapshot; needs row locking — disproportionate for the staff console).

## Deferred from: code review of 1-4-tenants-can-see-what-theyre-subscribed-to (2026-07-07)

- `PATCH /v1/organizations/me` has no role restriction — any active membership (incl. `viewer`) can rename the org or change its timezone. Pre-existing; fix belongs with a broader tenant-roles pass.

## Deferred from: code review of 1-5-usage-counters-for-invoicing (2026-07-07)

- Usage compute has no single-flight/stampede guard: concurrent cache misses (daily key rollover) each run the full aggregation. Bounded by the new (org, created_at) indexes and a staff-only audience; add a lock only if the panel gains wider traffic.

## Deferred from: code review of 2-1-transcription-provider-interface-and-bake-off (2026-07-07)

- Deepgram 429 is retried instantly with no backoff or Retry-After handling — the single retry is near-certain to fail while re-uploading the audio body. Story 2.1 deliberately excluded backoff machinery (max-1-retry damage-control posture); add a short fixed delay or Retry-After respect only if real 2.2+ volume shows 429s.

## Deferred from: code review of 2-2-ai-pipeline-worker-and-call-ai-notes-persistence (2026-07-07)

- Worker crash mid-pipeline leaves a permanent `pending` call_ai_notes row that the idempotency guard treats as processed — that call never gets notes or a failed status (ACW degrades to "no AI notes", which is correct). Add staleness-based requeue (e.g. pending > 10 min → reprocess) only if this shows up in ops.
- `dialler:conf-org:{sid}` Redis mapping has a 24h TTL — a recording callback arriving later than that is silently dropped (raw webhook_events row remains as the audit trail; manual replay possible). Accepted degrade; revisit if observed.

## Deferred from: code review of 2-4-ai-metering-surfaced-and-controllable (2026-07-07)

- The test harness cannot exercise RLS: tests build the schema with `create_all` (no policies) and connect as a superuser (bypasses FORCE). Tenancy holds by policy review + explicit org filters, not by test. An alembic-driven test schema with a non-superuser role is a standalone harness project. **Practical check now: verify the staff Usage panel shows real (non-zero) numbers in DEV** — the 2.4 review found platform tokens produce an empty RLS GUC, and shipped `set_org_context` scoping in `get_org_usage` as the fix.
- Spend-alert month-boundary edge: a crossing whose final spend-write lands just before midnight UTC but whose check runs after computes the new month's MTD — that crossing never alerts (panel still shows it). Revisit only if observed.

## Deferred from: story 2.1 (user decision 2026-07-07)

- **Measured STT bake-off** — needs ≥5 real phone-quality recordings (hi/Hinglish/en) + Sarvam & Deepgram API keys from the user. Run `python ../../scripts/stt_bakeoff.py --dir <recordings>` from `apps/api/`, fill the MEMLOG AD-5 entry (accuracy, latency, ₹/call), confirm or flip the provisional `stt_provider="sarvam"` default. The first live run also doubles as validation of the response-shape parsing assumed from provider docs (Sarvam batch output JSON, Deepgram `alternatives[].languages`). **Latency risk to retire before 2.2 ships to real users:** Sarvam batch-job turnaround is unmeasured against the ≤20s pipeline budget (Deepgram is the latency-safe fallback). **Story 2.2 addendum (2026-07-07):** the same measured run must also verify the full pipeline (recording callback → completed note) against the ≤20s/5-min-call budget using `call_ai_notes.latency_ms` — the plumbing records it; only live keys + real recordings are missing. Until STT + Anthropic keys are configured in an env, entitled orgs' pipeline runs will produce failed-status rows (correct fail-silent posture, not a bug).

## Deferred from: code review of story 3-1 (2026-07-07)

- Lead webhook token lifecycle (revoke/rotate/list) is Story 3.3 scope — until it ships, a leaked token can only be disabled by DB surgery on `lead_webhooks`.
- `?token=` query-param credential lands in ACA ingress / App Insights URL logs — 3.3 setup copy should present the Authorization header as primary; consider a rotate action.
- Form-encoded webhook bodies (`application/x-www-form-urlencoded`) are stored raw but rejected with 422 — support only if a real vendor integration needs it.

## Deferred from: code review of story 3-2 (2026-07-07)

- Post-commit automation failures are never retried (event already `processed`; vendor replays skip automation) — trace lives in `webhook_events.error`, surfaced by the 3.3 deliveries view; build a reprocess sweep only if it bites.
- Leads enrolled into a mid-flight ACTIVE voice campaign sit dormant — the dialler loads its Redis queue once at activation and doesn't pick up later recipients (pre-existing dialler behavior).
- `campaign_recipients` has no unique (campaign_id, contact_id) constraint — lead-ingest guards via SELECT; add the constraint with the first additional enrolment writer.

## Deferred from: code review of stories 3-3/3-4 (2026-07-07)

- Next.js `[id]` proxy routes splice the decoded path param into the upstream URL without re-encoding (pre-existing pattern across all dynamic proxies, incl. the new leads routes) — no privilege gain (caller's own token, backend authz holds); worth a platform-wide re-encode pass.
- Revoked lead webhooks' delivery history persists in webhook_events but has no read surface (config row gone) — add an admin audit view if demanded.
- `conversations.metadata.ctwa` has no inbox/thread display yet — write-only until a conversation-level attribution UI exists.

## Deferred from: Epic 4/5 build (2026-07-08)

- Campaign create/update accept any `template_id` without org-ownership validation (pre-existing; RLS masks it in prod — foreign templates are invisible to reads, and the DLT gate blocks them as unregistered). Add an ownership check when campaigns get their next touch.
- Story 4.2 AC-3: runbooks need Subhash's dry-run against the live DLT/Meta/Twilio portals; each doc carries a banner listing exactly what to verify.
- Story 5.1: `KONNEXA_LEAD_WEBHOOK_URL/TOKEN/WHATSAPP` constants in pricing.html are blank until Customer Zero (5.3) creates the "pricing-page" lead source; form falls back to /contact.html meanwhile.
- The Epic 4/5 review ran as an inline pass (subagent batch killed by session limit) — optionally run /code-review ultra on the PR for a deeper second opinion.
