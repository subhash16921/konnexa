---
baseline_commit: e48b4a4
---
# Story 4.2: India onboarding runbooks

Status: review

## Story

As Konnexa staff,
I want tested step-by-step runbooks for DLT, WhatsApp sender, and number procurement,
So that any org can be taken from approved to live channels without tribal knowledge (FR-13).

## Acceptance Criteria

1. **Given** `docs/onboarding/`, **then** it contains `dlt-runbook.md`, `whatsapp-sender-runbook.md`, `number-procurement-india.md`, each with prerequisites, numbered steps with the exact portals/forms, expected timelines, and failure/retry paths. ✅
2. **Given** the platform-admin org detail page, **then** it links to the three runbooks. ✅ (Status card → Onboarding runbooks links, GitHub blob URLs — staff-only repo)
3. **Given** a staff member unfamiliar with the process, **when** they dry-run each runbook against the real portals, **then** every step is executable as written, and any gap found is fixed in the document before the story closes. ⏳ **BLOCKED ON HUMAN: requires Subhash's dry-run against the live portals** — each runbook carries a dry-run banner marking exactly what to verify (fees, portal UI paths, Twilio India inventory).

## Dev Agent Record

### Completion Notes List

- Three runbooks drafted with prerequisites checklists, numbered steps, timelines, failure/retry tables, and "done means" checklists. Portal-fact confidence flagged inline (fees/UI paths marked verify-on-first-use).
- Org detail page links added under the Status card.
- Status stays `review` until AC 3's dry-run is done by staff; on the dry-run, correct the docs in place and flip to done.

### File List

- docs/onboarding/dlt-runbook.md (new)
- docs/onboarding/whatsapp-sender-runbook.md (new)
- docs/onboarding/number-procurement-india.md (new)
- apps/web/app/(platform-admin)/platform-admin/(app)/orgs/[id]/page.tsx (runbook links)

## Change Log

- 2026-07-07: Runbooks drafted + linked from org detail. Awaiting staff dry-run (AC 3).
