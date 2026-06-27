# Enterprise Review 11 — Data model & migrations

Scope: `apps/api/app/models/*` (SQLAlchemy 2.0) and `apps/api/alembic/*`. Graded
against multi-tenant SaaS data-modeling and Postgres/Alembic discipline.

---

## Current state

| Aspect | Current |
|---|---|
| Tables | **30**, UUID PKs ✅, `timestamptz` ✅, JSONB ✅ |
| Tenancy | every domain table carries `organization_id`; isolation is **app-level filtering only** (`WHERE organization_id = …`) |
| Row-Level Security | **none** |
| Constraints | unique constraints (e.g. `uq_membership_org_user`, `uq_contact_channel`) ✅; FKs with `ON DELETE CASCADE` ✅; **no CHECK/enum** for status-type columns |
| Indexes | **33** (incl. composite list-query indexes `org_id + …`) vs **81 FKs** |
| Migrations | **linear chain, single head** ✅, **schema-only** ✅, hand-written ✅, run via dedicated job ✅ |
| Known smell | **FK cycle `calls ↔ campaign_calls`** (SQLAlchemy "unresolvable cycles" warning) |
| Domain split | dental-specific tables isolated in `dental.py` — platform core stays generic ✅ |

**Already strong:** clean normalized model, UUID/timestamptz/JSONB, unique constraints, cascade FKs, **dental separated from core**, linear schema-only migration chain via the migrate job.

---

## Findings

### Multi-tenant isolation — the headline
1. **No Row-Level Security (RLS).** Tenant isolation depends entirely on the app remembering `WHERE organization_id = …` on every query. Combined with the **`X-Organization-Id` bypass** (review #9), a single missed filter **or** that header leaks cross-tenant data. **Defense-in-depth: enable Postgres RLS** with a policy keyed on a per-request session variable (e.g. `app.current_org`), set on each connection — then the DB enforces isolation even if app code slips. Strong recommendation for an enterprise multi-tenant CPaaS; non-trivial with pooling (must set the GUC per request). **P1.**

### Performance
2. **FK columns aren't all indexed.** Postgres does **not** auto-index FK columns; with **81 FKs vs 33 indexes**, many joins, **cascade deletes**, and lock paths are unindexed → slow + lock contention. **Index every FK** (especially `organization_id` on every tenant table, plus `contact_id`, `conversation_id`, `call_id`). **P1.**
3. Composite list-query indexes already added ✅; use **Query Store** (review #2) to find remaining missing indexes under real load.

### Data integrity
4. **No CHECK constraints / enums** for controlled vocabularies (`status`, `direction`, `channel_type`, `role`, `lifecycle_stage`, …) — they're plain `String`, so the DB accepts any value; only Pydantic validates at the API edge. Add **CHECK constraints** (or Postgres enums) so invalid values can't be persisted by any path. **P2.**
5. **FK cycle `calls ↔ campaign_calls`.** Mutually-dependent FKs break table ordering (the warning), complicate create/drop and deletes. Break the cycle (one side nullable + `use_alter`/deferrable, or remove the back-reference). **P2.**

### Migrations / Op-Ex
6. **Migrations aren't tested in CI.** Nothing validates that the chain **applies cleanly** (and downgrades) against a fresh DB — a broken migration only surfaces at deploy (we hit exactly that with `pgcrypto`). Add a CI step: spin a throwaway Postgres, `alembic upgrade head` (and a `downgrade` smoke). Ties into review #12. **P1.**
7. Ensure every migration has a **`downgrade()`** (or is explicitly marked irreversible). **P2.**
8. Set an Alembic **`naming_convention`** on the `MetaData` for predictable constraint/index names (cleaner autogenerate + migrations). **P2.**

### Reliability
- `ON DELETE CASCADE` org-wide is powerful but heavy (deleting an org touches all 30 tables) — fine now; revisit if orgs get large (batched offboarding).

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P1** | **Index all FK columns** (esp. `organization_id` everywhere) | Perf | Med | all |
| **P1** | **Migration testing in CI** (fresh-DB upgrade + downgrade smoke) | Op-Ex | Low | CI |
| **P1** | **Row-Level Security** for DB-enforced tenant isolation (defense-in-depth) | Security | High | all |
| **P2** | CHECK/enum constraints for status-type columns | Integrity | Med | all |
| **P2** | Break the `calls ↔ campaign_calls` FK cycle | Op-Ex | Low | all |
| **P2** | Alembic `naming_convention`; verify downgrade paths | Op-Ex | Low | all |

**Quickest, highest-value wins:** **index the FK columns** (clear perf + cascade win) and add **migration testing to CI**. **RLS** is the strategic enterprise upgrade — it turns tenant isolation from "app must never slip" into a DB-enforced guarantee, and directly backstops the #9 bypass.

---

## Sources
- [Multi-tenant data isolation / RLS](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- [Postgres: index foreign keys](https://www.postgresql.org/docs/current/ddl-constraints.html)
- [Alembic best practices](https://alembic.sqlalchemy.org/en/latest/cookbook.html)
