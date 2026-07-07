
## Deferred from: code review of 1-3-platform-admin-entitlement-management (2026-07-07)

- Cache-aside repopulation race: a tenant request reading pre-commit DB state can re-cache a stale grant map right after the admin's post-commit invalidation, honoring a revoked grant for up to the 300s TTL. Pre-existing 1.1/1.2 design (same family as the 1.2 TOCTOU deferral). Fix candidates: delayed double-delete or versioned cache keys — only if sub-5-min revocation becomes a requirement.
- Stale `before` values in entitlement audit meta under concurrent admin PATCHes (read-then-write snapshot; needs row locking — disproportionate for the staff console).

## Deferred from: code review of 1-4-tenants-can-see-what-theyre-subscribed-to (2026-07-07)

- `PATCH /v1/organizations/me` has no role restriction — any active membership (incl. `viewer`) can rename the org or change its timezone. Pre-existing; fix belongs with a broader tenant-roles pass.

## Deferred from: code review of 1-5-usage-counters-for-invoicing (2026-07-07)

- Usage compute has no single-flight/stampede guard: concurrent cache misses (daily key rollover) each run the full aggregation. Bounded by the new (org, created_at) indexes and a staff-only audience; add a lock only if the panel gains wider traffic.
