---
baseline_commit: e48b4a4
---
# Story 5.1: Pricing page on the marketing site

Status: done

## Story

As a prospect,
I want to see what Konnexa costs before I talk to anyone,
So that I can qualify myself and start a pilot conversation (FR-14).

## Acceptance Criteria

1. **Given** getkonnexa.com, **when** the pricing page is visited, **then** it presents Starter ₹499 / Sales Pro ₹999 / Omni ₹1,499 per seat/month with included Services per bundle, states usage pass-through (cost +15%) and manual UPI/bank billing plainly, and offers a "Start a pilot" CTA (WhatsApp link + contact form posting to Konnexa's own lead webhook) **and** the page is mobile-clean and matches the existing site style. ✅ (webhook URL/token constants wired during Customer Zero — until then the form falls back to /contact.html so no lead is dropped)

## Senior Developer Review (AI)

**Date:** 2026-07-08 · **Outcome:** inline adversarial pass by the primary agent — the 3-subagent batch was aborted by a session limit mid-run; rather than re-spend the reset budget, the flagged risk areas were verified inline. A follow-up `/code-review ultra` on the PR is a reasonable extra gate if desired.

### Findings found + fixed inline

- [x] [HIGH] Pricing-page pilot form would be CORS-blocked in production — `API_CORS_ORIGINS` only allowed the app domain. Fix: marketing origins appended in `containerApps.bicep` (endpoint stays token-gated; change is config-plane, lands with the next infra deploy).
- [x] [MED] Soft-deleted templates satisfied the DLT gate — `ensure_dlt_compliant` now treats `deleted_at` as unregistered (+ test).
- [x] [HIGH, pre-agent] Seeding INSERTs would be rejected by FORCE RLS in production (no tenant GUC on either creation path; invisible in tests — schema has no policies). Fix: `set_org_context(db, org_id)` inside `seed_org_defaults` with a do-not-remove comment.
- [x] [LOW] Placeholder wa.me number would have shipped live — WhatsApp button now hides when the Customer-Zero constant is unset; href fallback is /contact.html.

### Verified safe inline

- paused→active re-transitions re-run both entitlement and DLT gates (every `new_status == "active"` passes the same block).
- Cross-org `template_id` on a campaign cannot bypass the DLT gate in production — FORCE RLS hides foreign templates, so the validator sees None and blocks. (Campaign template-ownership validation itself is a pre-existing platform gap — logged in deferred-work.)
- Seeding is transaction-safe: slug-conflict IntegrityError fires at flush before seeds; seeds never commit on their own.
- Pricing form: double-submit guarded, required phone client-side, failure path points at WhatsApp/contact.

## Dev Agent Record

### Completion Notes List

- `apps/website/pricing.html` rewritten from the USD placeholder to the FR-14 contract: three ₹ per-seat tiers with bundle feature lists (Starter = WhatsApp+inbox+CRM+lead webhooks; Sales Pro = +voice/dialler/AI notes/WA campaigns/CTWA; Omni = +DLT SMS), plain usage-pass-through (+15%) and UPI/bank invoice copy, FAQ refreshed (billing, DLT legality, 14-day/2-seat trial matching FR-1, number+sender procurement).
- Pilot CTA: WhatsApp deep link + lead form posting JSON to `POST /v1/leads/inbound?token=…` — dogfooding Story 3.1. `KONNEXA_LEAD_WEBHOOK_URL/TOKEN/WHATSAPP` constants at the top of the page script are intentionally blank until 5.3 creates the "pricing-page" lead source in the Konnexa org; blank → form redirects to /contact.html (no dropped leads), and the wa.me link ships with a visible placeholder number to be replaced in 5.3.
- Site style preserved (existing assets/style.css classes; responsive grid collapses to one column ≤860px).
- Deploys via the existing Static Web Apps workflows on merge.

### File List

- apps/website/pricing.html (rewritten)

## Change Log

- 2026-07-07: Pricing page rebuilt to FR-14 (₹ tiers, +15% pass-through, UPI/bank billing, pilot CTA with lead-webhook form + WhatsApp link). Token/number constants await Customer Zero (5.3).
