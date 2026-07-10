---
title: 'ID-31 (rider): Imported extra contact fields — store, merge, display'
type: 'feature'
created: '2026-07-09'
status: 'done'
baseline_commit: '854245a7a24534f60867e61332b644e3890f24fb'
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Orgs upload CSVs with business-specific columns (e.g. `renewal_date`, `last_insurance_data`). The campaign upload stores them in `contact.metadata` but no screen renders them; the contacts-page import drops them entirely; re-imports of an existing phone discard the whole row, so refreshed values never land.

**Approach:** (1) Render `contact.metadata` as a generic "Additional details" section on the contact profile panel, inbox contact sidebar, and dialler contact card. (2) Unify imports: a new `POST /v1/contacts/import` endpoint built on the shared `ImportPipeline` (campaign now optional), with merge-on-existing semantics, and the contacts-page modal rewired to it.

## Boundaries & Constraints

**Always:**
- Vertical fields stay in `contact.metadata` JSONB — no new columns on platform tables, no Alembic migration.
- Keep DNC check and in-batch dedupe on every import path.
- On existing contacts, merge only: new metadata keys overwrite same-named keys; fill blank `given_name`/`family_name`/`source`; upgrade placeholder display_name (bare E.164) when the row has a real name. Never overwrite `lifecycle_stage`/`consent_status` on existing contacts.
- Bust the org contacts list cache after import.
- Exclude internal metadata keys (`ctwa`) from the generic display; render only primitive values.

**Ask First:**
- Any schema/migration change.
- Widening import permissions beyond owner/admin/supervisor.

**Never:**
- No per-org custom field definitions or layout builder (rung 3/4 — out of scope).
- No editing of metadata from the UI in this slice (display only).
- Don't regress the ID-31 load-more pagination already on this branch.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| New contact with extras | CSV row: phone + `renewal_date` col | Contact created, `metadata.renewal_date` set, visible on profile | N/A |
| Re-import same phone | Existing contact; row has new `renewal_date` | `updated+1`, metadata key overwritten, names/lifecycle untouched | N/A |
| WhatsApp-only row | Row with `whatsapp` col, no phone | Contact created with whatsapp channel | N/A |
| No phone or whatsapp | Row missing both | Row skipped, counted invalid | Listed in errors |
| Email/timezone cols | Row with `email`, `timezone` | Stored as `metadata.email` / `metadata.timezone` | N/A |
| DNC phone | Number in org DNC list | Skipped, `skipped_dnc+1` | N/A |
| Existing via voice, row adds whatsapp | Existing voice channel; row has whatsapp value | WhatsApp channel added if absent | N/A |
| Malformed CSV | Undecodable/empty file | 422 with message | Toast in UI |
| Dialler on call | `current_contact_id` set, contact has metadata | Extra details shown on contact card | Card degrades to name+phone on fetch failure |

</frozen-after-approval>

## Code Map

- `apps/api/app/services/contact_import.py` -- shared pipeline: resolver aliases, merge semantics, optional campaign
- `apps/api/app/api/routes/contacts.py` -- new `POST /import` route + cache bust (`_CACHE_KEY`)
- `apps/api/app/api/routes/dialler.py:80-131` -- existing campaign upload route (keep behavior, gains `updated` count)
- `apps/api/app/schemas/dialler.py` -- `ContactUploadResult` (add `updated`)
- `apps/web/app/(app)/contacts/contacts-client.tsx` -- profile detail panel + import modal rewrite
- `apps/web/app/(app)/inbox/inbox-client.tsx:336` -- ContactSidebar
- `apps/web/app/(app)/campaigns/[id]/dialler/page.tsx:670` -- contact card; `agentState.current_contact_id` available
- `apps/web/app/api/contacts/import/route.ts` -- NEW multipart proxy (mirror `app/api/campaigns/[id]/contacts/upload` proxy)
- `apps/web/components/contact-extra-details.tsx` -- NEW shared display component
- `apps/api/tests/test_dialler.py:290-330` -- existing upload tests (must stay green)

## Tasks & Acceptance

**Execution:**
- [x] `apps/api/app/services/contact_import.py` -- extend `ContactImportRow` (+whatsapp, lifecycle_stage, consent_status, source); add alias sets (whatsapp/lifecycle/consent/source); require phone OR whatsapp; make `campaign_id` optional (skip recipient upsert when None); merge-on-existing per Boundaries; email/timezone/notes → metadata; add `updated` to `ImportResult`; reassign `metadata_` dict wholesale so SQLAlchemy detects the change
- [x] `apps/api/app/schemas/dialler.py` -- add `updated: int = 0` to `ContactUploadResult`
- [x] `apps/api/app/api/routes/contacts.py` -- `POST /v1/contacts/import`, multipart, `require_role("owner","admin","supervisor")`, rate-limit 5/min, run pipeline without campaign, cache_bust, return `ContactUploadResult`
- [x] `apps/api/app/api/routes/dialler.py` -- pass through `updated` in upload response
- [x] `apps/web/components/contact-extra-details.tsx` -- NEW: filter internal keys, humanize `snake_case` → Title Case, primitives only; default + compact variants
- [x] `apps/web/app/api/contacts/import/route.ts` -- NEW: forward multipart formData with auth cookie
- [x] `apps/web/app/(app)/contacts/contacts-client.tsx` -- render extra details in Contact info card; rewrite import modal: keep map step, rewrite headers to canonical aliases (unmapped headers pass through), single multipart POST, done-step shows imported/updated/skipped + error report download; require phone or whatsapp mapping; copy notes unmapped columns are kept
- [x] `apps/web/app/(app)/inbox/inbox-client.tsx` -- compact extra-details block in ContactSidebar
- [x] `apps/web/app/(app)/campaigns/[id]/dialler/page.tsx` -- fetch `/api/contacts/{current_contact_id}` on change; show extra details in contact card
- [x] `apps/api/tests/test_contact_import.py` -- NEW: cover the I/O matrix rows (extras stored, merge/overwrite, whatsapp-only, email/timezone, DNC, invalid, channel add-on-merge, no recipients without campaign)

**Acceptance Criteria:**
- Given a CSV with unknown columns imported from the Contacts page, when the user opens that contact, then each unknown column appears under "Additional details".
- Given a contact already in the org, when a CSV row with the same phone and a changed `renewal_date` is imported, then the profile shows the new value and no duplicate contact exists.
- Given an agent in a dialler session, when connected to a contact having metadata, then the extra details render on the in-call contact card.
- Given the campaign upload tab, when a CSV is uploaded, then behavior is unchanged except the result may report `updated`.

## Verification

**Commands:**
- `cd apps/api && python -m pytest tests/test_contact_import.py tests/test_dialler.py tests/test_contacts.py -q` -- expected: all pass
- `cd apps/api && ruff check .` -- expected: clean
- `cd apps/web && npx tsc --noEmit && npm run lint` -- expected: clean

**Manual checks (if no CLI):**
- Contacts → Import CSV with an extra `renewal_date` column → open contact → "Additional details" shows Renewal Date.

## Suggested Review Order

**Import pipeline: merge semantics (the heart of the change)**

- Entry point: merge-vs-create decision, archived-number guard, per-row upsert contract
  [`contact_import.py:393`](../../apps/api/app/services/contact_import.py#L393)

- Merge rules: metadata overwrites, blank-fill, lifecycle/consent untouched, change tracking
  [`contact_import.py:474`](../../apps/api/app/services/contact_import.py#L474)

- Row loop: campaign-vs-contacts number requirements, DNC, batch dedupe, IntegrityError rollback
  [`contact_import.py:283`](../../apps/api/app/services/contact_import.py#L283)

- Live-contacts-only lookup with deterministic voice-over-whatsapp preference
  [`contact_import.py:348`](../../apps/api/app/services/contact_import.py#L348)

- Resolver hardening: ragged rows, first-nonempty aliases, new whatsapp/lifecycle/consent/source columns
  [`contact_import.py:141`](../../apps/api/app/services/contact_import.py#L141)

- Reserved-key protection: CSV can never clobber platform-written `ctwa`
  [`contact_import.py:238`](../../apps/api/app/services/contact_import.py#L238)

**New endpoint + guardrails**

- POST /contacts/import: role gate, 5 MB/10k-row caps, row-numbered errors, cache bust
  [`contacts.py:251`](../../apps/api/app/api/routes/contacts.py#L251)

- Campaign upload alignment: same pipeline, now busts the contacts list cache
  [`dialler.py:86`](../../apps/api/app/api/routes/dialler.py#L86)

**Display surfaces (rung 1)**

- Shared renderer: internal-key filter, humanized labels, default + compact variants
  [`contact-extra-details.tsx:26`](../../apps/web/components/contact-extra-details.tsx#L26)

- Contact profile: extras between info grid and channels
  [`contacts-client.tsx:987`](../../apps/web/app/(app)/contacts/contacts-client.tsx#L987)

- Dialler: fetches full contact per `current_contact_id`, degrades to name+phone
  [`page.tsx:183`](../../apps/web/app/(app)/campaigns/[id]/dialler/page.tsx#L183)

- Inbox sidebar compact block
  [`inbox-client.tsx:392`](../../apps/web/app/(app)/inbox/inbox-client.tsx#L392)

**Import modal rewrite**

- Single multipart upload; canonical headers first so mapped columns win; dual-mapping support
  [`contacts-client.tsx:1167`](../../apps/web/app/(app)/contacts/contacts-client.tsx#L1167)

- Full-text CSV parser: quoted newlines survive re-serialization
  [`contacts-client.tsx:1062`](../../apps/web/app/(app)/contacts/contacts-client.tsx#L1062)

- Multipart proxy route
  [`route.ts:1`](../../apps/web/app/api/contacts/import/route.ts#L1)

**Peripherals**

- Result schema: `updated` / `unchanged` counters
  [`dialler.py:143`](../../apps/api/app/schemas/dialler.py#L143)

- Shared cache-key constant
  [`cache.py:9`](../../apps/api/app/core/cache.py#L9)

- 27 tests: I/O matrix + review-hardening edges (ragged rows, archived numbers, truncation, caps)
  [`test_contact_import.py:1`](../../apps/api/tests/test_contact_import.py#L1)
