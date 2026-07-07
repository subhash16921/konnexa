# PRD Addendum — Konnexa MVP

Depth that supports the PRD but doesn't belong in its main narrative.

## Proposed launch pricing (v1 — Subhash may revise before the pricing page ships)

Derived from the brief's working math (₹200k MRR ≈ 50 customers at ₹4k avg, ~5 seats on 1–2 services):

| Bundle | ₹/seat/month | Services included |
|---|---|---|
| **Starter** | 499 | WhatsApp inbound + outbound |
| **Sales Pro** | 999 | Starter + voice outbound (incl. power dialler) + AI Call Notes |
| **Omni** | 1,499 | All six Services + AI Call Notes |

- Individual Services purchasable à la carte (staff sets the matrix); bundles are the pricing-page presentation, not product objects.
- **Usage pass-through:** Twilio charges (per-message, per-minute, number rental, WhatsApp conversation fees) billed at cost + 15% margin, itemized on the monthly invoice from the FR-17 usage counters.
- Trial (self-serve): WhatsApp in+out + voice outbound, 14 days, 2 seats.
- Rationale: entry price under ₹2.5k/month for a 5-seat WhatsApp-only team (impulse-purchasable), while Sales Pro lands a 5-seat team at ~₹5k — consistent with the ₹4k average once mix is accounted for.

## Implementation notes for architecture phase (capabilities → likely mechanics)

Not binding — recorded so the architecture phase starts warm:

- **Entitlements:** single `org_entitlements` table (org_id, service, granted, effective_at) or JSONB column on organizations; Redis-cached per org with invalidation on admin toggle; FastAPI dependency `require_entitlement(service)` on action endpoints. Fail-closed.
- **AI Call Notes:** trigger from existing call-completion webhook path; queue via Service Bus (workflow queue pattern exists); transcription provider behind an interface (Q2 — candidates: Twilio Voice Intelligence vs. external STT; decide on Hinglish quality + ₹/min); Claude Haiku-class for summarization with prompt caching on the stable instruction prefix; results table keyed by call_id; SSE or polling hydration into ACW.
- **Lead webhook:** `POST /v1/leads/inbound` with org-scoped hashed token (existing token-hygiene pattern); raw payload → `webhook_events`; mapping config JSONB per webhook; dedupe via `uq_contact_channel`.
- **CTWA:** Twilio inbound WhatsApp webhook already delivers referral params when present — parse and stamp; no Meta app needed.
- **DLT fields:** columns on templates (dlt_template_id, sender header) + org (dlt_entity_id); campaign activation validator.
- **Usage counters (FR-17):** aggregation queries over messages/calls tables, cached daily; no event pipeline.

## Reviewer pass summary (finalize step 3, 2026-07-07)

Inline rubric pass (solo-builder stakes, speed-constrained; no subagent fan-out):
- ✔ FRs testable, globally numbered, glossary-consistent; journeys cover all four personas + customer zero.
- ✔ Counter-metrics present; out-of-scope items all carry triggers; assumptions indexed and now resolved.
- ⚠ Noted, accepted: no standalone UX section (existing product UI carries the patterns; ACW pre-fill is the only new surface with UX risk — flagged to epics phase). No traceability matrix by design.
- ⚠ NFR-4 records that recording-consent legal review is deferred — revisit at first enterprise-shaped customer or before any US expansion.

## Open item carried forward

- **Q2 (architecture):** transcription provider selection — criteria: Hinglish accuracy, ₹/min, latency ≤20s for 5-min call, per-org isolation.
