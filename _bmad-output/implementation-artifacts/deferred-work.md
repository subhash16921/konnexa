
## Deferred from: code review of 1-3-platform-admin-entitlement-management (2026-07-07)

- Cache-aside repopulation race: a tenant request reading pre-commit DB state can re-cache a stale grant map right after the admin's post-commit invalidation, honoring a revoked grant for up to the 300s TTL. Pre-existing 1.1/1.2 design (same family as the 1.2 TOCTOU deferral). Fix candidates: delayed double-delete or versioned cache keys — only if sub-5-min revocation becomes a requirement.
- Stale `before` values in entitlement audit meta under concurrent admin PATCHes (read-then-write snapshot; needs row locking — disproportionate for the staff console).

## Deferred from: code review of 1-4-tenants-can-see-what-theyre-subscribed-to (2026-07-07)

- `PATCH /v1/organizations/me` has no role restriction — any active membership (incl. `viewer`) can rename the org or change its timezone. Pre-existing; fix belongs with a broader tenant-roles pass.

## Deferred from: code review of 1-5-usage-counters-for-invoicing (2026-07-07)

- Usage compute has no single-flight/stampede guard: concurrent cache misses (daily key rollover) each run the full aggregation. Bounded by the new (org, created_at) indexes and a staff-only audience; add a lock only if the panel gains wider traffic.

## Deferred from: code review of 2-1-transcription-provider-interface-and-bake-off (2026-07-07)

- Deepgram 429 is retried instantly with no backoff or Retry-After handling — the single retry is near-certain to fail while re-uploading the audio body. Story 2.1 deliberately excluded backoff machinery (max-1-retry damage-control posture); add a short fixed delay or Retry-After respect only if real 2.2+ volume shows 429s.

## Deferred from: story 2.1 (user decision 2026-07-07)

- **Measured STT bake-off** — needs ≥5 real phone-quality recordings (hi/Hinglish/en) + Sarvam & Deepgram API keys from the user. Run `python ../../scripts/stt_bakeoff.py --dir <recordings>` from `apps/api/`, fill the MEMLOG AD-5 entry (accuracy, latency, ₹/call), confirm or flip the provisional `stt_provider="sarvam"` default. The first live run also doubles as validation of the response-shape parsing assumed from provider docs (Sarvam batch output JSON, Deepgram `alternatives[].languages`). **Latency risk to retire before 2.2 ships to real users:** Sarvam batch-job turnaround is unmeasured against the ≤20s pipeline budget (Deepgram is the latency-safe fallback).
