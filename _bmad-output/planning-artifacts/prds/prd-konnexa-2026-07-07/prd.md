---
title: "PRD: Konnexa MVP — Built to Billable"
status: final
created: 2026-07-07
updated: 2026-07-07
---

# PRD: Konnexa MVP — Built to Billable

## 0. Document Purpose

This PRD defines the work between "platform built" and "platform earning" for Konnexa, a multi-tenant business-communication platform whose core (dialler, inbox, CRM, campaigns, multi-tenancy, platform-admin console) is already deployed to production. It is written for the builder (Subhash + AI pair) and for downstream BMAD workflows (architecture, epics/stories). It builds on — and does not duplicate — the [Product Brief](../../briefs/brief-konnexa-2026-07-07/brief.md), its [addendum](../../briefs/brief-konnexa-2026-07-07/addendum.md), and the brownfield baseline at `docs/index.md`. Features are grouped with globally numbered FRs; inferences are tagged `[ASSUMPTION]` inline. The governing constraint is **speed to first revenue**: everything in §4 is P0 unless marked otherwise; §7 lists what is deliberately excluded and the trigger that revisits each item.

## 1. Vision

Konnexa gives customer-facing SMB teams — sales first — one workspace for voice, SMS, and WhatsApp: a browser softphone and power dialler, a shared team inbox, and a lightweight CRM, priced so a team subscribes only to the services it needs. The platform is built; this release makes it **sellable in India**: orgs can be limited to exactly what they pay for, agents get an AI head-start on call wrap-up, leads flow in from the web and ads without CSV gymnastics, the SMS/WhatsApp channels are compliant with Indian telecom rules, and the marketing site can state a price. Konnexa itself becomes customer zero — running its own outreach on the product — so the first user to hit every rough edge is the builder.

## 2. Target User

### 2.1 Jobs To Be Done

- **Owner/founder (buyer):** "Get my team calling and messaging leads today, at a price I can justify this month, without an IT project."
- **Sales agent:** "Work through my call list fast; never lose a follow-up; stop typing call notes."
- **Supervisor:** "See who's calling, what's converting, and keep us off DNC trouble."
- **Konnexa platform staff (Subhash):** "Onboard an org, set what they pay for, watch usage, invoice them — in minutes, not days."

### 2.2 Non-Users (v1)

- Support/service desks (second segment — after beachhead revenue).
- Enterprises needing SSO, VNet isolation, or SLAs (assisted onboarding is offered opportunistically; enterprise hardening is not built).
- Non-India markets (sign-up is not geo-blocked, but numbers/compliance/pricing target India only). `[ASSUMPTION: no geo-blocking of sign-up; we simply don't provision non-India numbers in v1]`

### 2.3 Key User Journeys

- **UJ-1. Subhash makes an org billable in five minutes.**
  A prospect agreed to a paid pilot on the phone. Subhash opens the platform-admin console, creates the org, approves it (Twilio subaccount provisions), and on the org detail page toggles its Entitlements: `voice outbound` + `whatsapp inbound+outbound`, 5 seats. He sends the owner-invite link on WhatsApp. That evening he raises a UPI invoice from a spreadsheet — nothing in-product. **Climax:** the org's agents can dial and send WhatsApp, and *cannot* send SMS — the product enforces what was sold. **Resolution:** entitlement changes are in the platform audit log.

- **UJ-2. Ravi clears his call list with AI-written notes.**
  Ravi, an agent at a Pune real-estate brokerage, starts a dialler session on the "Site Visit Follow-ups" campaign. A call connects; he talks for four minutes in Hinglish. On hangup the ACW screen appears **pre-filled**: a three-line English summary, suggested disposition "Interested — site visit", and a drafted task "Call back Saturday 11am". He edits nothing, taps confirm, and the next call dials. **Climax:** ACW takes 8 seconds instead of 90. **Edge case:** transcription fails → the ACW screen appears empty exactly as today, with a small "AI notes unavailable" notice; the flow never blocks.

- **UJ-3. A Facebook click becomes a contact before the phone rings.**
  Meena runs Meta ads for a coaching institute. A parent taps her click-to-WhatsApp ad and sends "Hi, fees for class 10?". Konnexa's existing inbound flow creates the contact and conversation — and now also stamps `source = ctwa` with the ad's referral metadata. Simultaneously, her website's enquiry form posts to the org's **lead webhook**: contact created, deduped by phone, follow-up task auto-created and assigned. **Climax:** both leads are in the inbox/task queue with source attribution, zero CSV.

- **UJ-4. The supervisor proves the campaign is clean.**
  Before a promo blast, Arjun (supervisor) checks that the SMS template shows **DLT registered** with its template ID, and that DNC entries are excluded (existing behavior). The blast goes out via the org's registered sender ID. **Resolution:** no TRAI exposure; delivery report matches recipients.

- **UJ-5. Konnexa sells Konnexa (customer zero).**
  Subhash's own org has full entitlements. He uploads a prospect list, works it through the dialler with AI call notes, and follows up on WhatsApp using seed templates. Every friction point becomes a backlog item with first-hand context.

## 3. Glossary

- **Org** — A tenant (existing `organizations` row). One Twilio subaccount per Org.
- **Service** — A sellable capability unit: a (Channel, Direction) pair. Channels: `voice`, `sms`, `whatsapp`. Directions: `inbound`, `outbound`. Six Services exist in v1.
- **Entitlement** — The grant of one Service (or the AI Assist add-on) to an Org. The set of an Org's Entitlements plus its seat limit is its **Plan** (informal in v1 — no plan objects, just the matrix). `[ASSUMPTION: no named plan tiers in v1; pricing page presents suggested bundles that staff implement as entitlement sets]`
- **AI Assist** — The add-on Entitlement covering AI Call Notes (and future AI features).
- **AI Call Notes** — The pipeline: call recording → transcript → summary + suggested Disposition + drafted Task, pre-filled into ACW.
- **ACW** — After-Call Work: the existing post-call wrap-up step in the dialler.
- **Lead Webhook** — A per-Org authenticated HTTP endpoint that creates/updates a Contact from an external POST.
- **Lead Source** — Attribution string on a Contact (`csv`, `webhook:<name>`, `ctwa`, `manual`, …).
- **CTWA** — Click-to-WhatsApp ad; its click lands as an inbound WhatsApp message carrying referral metadata.
- **DLT** — India's Distributed Ledger Technology registration regime (TRAI) for SMS: registered sender IDs (headers) and per-template registration IDs.
- **Customer Zero** — Konnexa's own Org, used for real outreach.
- **Seat** — One active membership; enforced by existing `seat_limit`.

## 4. Features

### 4.1 Service Entitlements v1

**Description:** Every Org carries an Entitlement matrix — six Services plus AI Assist — managed by platform staff in the admin console and enforced by the API. Enforcement is the product's pricing teeth: an Org that hasn't paid for SMS cannot send SMS. Realizes UJ-1. Enforcement happens server-side at the action boundary (send message, place call, accept inbound routing) and is reflected in the web UI (disabled affordances with an explanatory tooltip, hidden nav where a whole channel is absent). Inbound for a non-entitled Service is still *received and stored* (never lose customer data), visible **read-only with an upgrade prompt** (decided 2026-07-07).

#### FR-1: Entitlement storage per Org
Platform stores, per Org, a grant for each of the six Services and AI Assist, plus effective timestamps.
**Consequences (testable):**
- New Org created via platform console defaults to **all Services off** until staff enables them; self-serve registration grants the trial set: **WhatsApp in+out + voice outbound, 14 days, 2 seats** (decided 2026-07-07).
- Entitlement reads add no perceptible latency to message/call paths (cached per Org, invalidated on change).

#### FR-2: Server-side enforcement at action boundaries
API rejects outbound message send, outbound call initiation, campaign start, and dialler session start for Services the Org lacks, with a machine-readable error code.
**Consequences (testable):**
- `POST /v1/conversations/messages` for SMS on a non-SMS Org → 403 with `error=entitlement_missing`, no Twilio call made, nothing queued.
- A campaign of type `sms` cannot move to `active` without the `sms outbound` Entitlement.
- Enforcement is fail-closed: if the entitlement record can't be read, the action is denied.

#### FR-3: Platform-admin entitlement management
Staff can view and toggle any Org's Entitlements and seat limit from the org detail page; every change is written to the platform audit log with actor, before/after.
**Consequences (testable):**
- Toggle takes effect on the Org's next API action without redeploy or re-login.
- Audit entry appears in the existing `platform_audit_logs` viewer.

#### FR-4: Tenant-visible entitlement state
Org owners/admins can see which Services are active in Settings; disabled UI affordances state why ("SMS is not part of your subscription — contact Konnexa").
**Consequences (testable):**
- An agent in a voice-only Org sees no WhatsApp compose UI; inbox nav hidden if no messaging Service at all.

### 4.2 AI Call Notes (AI Assist v1)

**Description:** For Orgs with the AI Assist Entitlement, every completed dialler call (and click-to-call call `[ASSUMPTION: both, since recordings exist for both]`) is transcribed and summarized; the ACW screen pre-fills a 2–4 line English summary (works for Hindi/Hinglish audio), a suggested Disposition from the Org's own disposition codes, and a drafted follow-up Task when the conversation implies one. The agent can edit everything; confirming writes exactly what today's manual flow writes. Realizes UJ-2. The pipeline is asynchronous and non-blocking: ACW opens immediately and hydrates when AI results arrive; if they don't arrive within the ACW window, the agent proceeds manually. Strict tenant isolation — a prompt only ever contains one Org's call data. Per-Org usage metering from day one.

#### FR-5: Recording-to-transcript pipeline
On call completion with a recording, the platform obtains a transcript (provider-agnostic interface; Hindi/Hinglish/English audio supported).
**Consequences (testable):**
- Transcript persisted against the Call with language metadata and duration-based cost record.
- No recording (recording disabled/failed) → pipeline skips silently; ACW behaves as today.

#### FR-6: Summary, disposition suggestion, and task draft
From the transcript, generate: summary (≤4 lines, English), one suggested disposition code drawn only from the Org's configured codes, and an optional drafted Task (title + due hint) when a follow-up commitment is detected.
**Consequences (testable):**
- Suggested disposition is always a valid code for that Org (never invented).
- Output arrives ≤20s after call end for a 5-minute call (target confirmed 2026-07-07); later arrivals are still saved to the Call record.
- Prompt content is limited to the single call's transcript + that Org's disposition codes; verified by construction (no cross-org query paths).

#### FR-7: ACW pre-fill UX
The dialler ACW screen shows AI results as editable pre-fills with a clear "AI-suggested" affordance; confirm/save semantics identical to the manual flow.
**Consequences (testable):**
- Agent can clear all AI content in one action.
- AI unavailable → screen renders identically to the pre-AI product plus a non-blocking notice.

#### FR-8: AI metering and controls
Per-Org counters for transcription minutes and model tokens; visible to platform staff; AI Assist Entitlement toggles the whole pipeline.
**Consequences (testable):**
- Disabling AI Assist stops new pipeline invocations immediately.
- Staff can see month-to-date AI cost per Org (₹ approximation acceptable). `[ASSUMPTION: no hard per-org AI budget cap in v1 — alerting only]`

### 4.3 Lead Ingestion v1 (Webhook + CTWA attribution)

**Description:** Two entry paths beyond CSV. (a) A per-Org **Lead Webhook**: authenticated POST creates or updates a Contact (dedupe by phone via existing unique constraint), records Lead Source, optionally auto-creates a follow-up Task and/or enrolls in a campaign, and stores the raw payload for audit/debug (reusing the `webhook_events` pattern). This single endpoint makes Zapier/Make/Pabbly, website forms, and Meta Lead Ads (via bridge) all work without per-vendor integrations. (b) **CTWA attribution**: the existing inbound WhatsApp flow additionally captures ad referral metadata into the Contact's Lead Source and metadata. Realizes UJ-3.

#### FR-9: Per-Org lead webhook endpoint
Org admins can create one or more named webhook configurations, each with a secret URL/token and a field mapping (name, phone, email, custom fields → contact.metadata).
**Consequences (testable):**
- POST with valid token and a new phone → Contact + `voice`/`whatsapp` channel created `[ASSUMPTION: phone lands as both voice and whatsapp channel values by default]`, Lead Source recorded, 201 returned with contact id.
- Same phone posted again → existing Contact updated (no duplicate), 200.
- Invalid token → 401; malformed payload → 422 with field errors; every request's raw body stored with idempotency on a caller-supplied event id when present.

#### FR-10: Post-ingestion automation
Webhook config can specify: auto-create Task (title template, assignee rule: round-robin among active agents `[ASSUMPTION]`) and/or auto-enroll into a named campaign.
**Consequences (testable):**
- Lead arrives → Task visible in Tasks within 5s, assigned per rule.
- Campaign enrolment respects DNC and Entitlements (no enrolment into an SMS campaign for a non-SMS Org).

#### FR-11: CTWA referral capture
Inbound WhatsApp messages carrying referral metadata set Lead Source `ctwa` and persist the referral payload (ad id, headline, source URL) on the Contact and Conversation.
**Consequences (testable):**
- A CTWA-originated contact displays its ad attribution in the contact detail; non-ad inbound behavior unchanged.

### 4.4 India Channel Compliance (DLT + WhatsApp sender ops)

**Description:** The minimum product surface plus documented runbooks to operate SMS and WhatsApp legally for Indian customers. Most of this is operational (registrations happen in external portals); the product must record and respect the results. Realizes UJ-4.

#### FR-12: DLT metadata on templates and senders
Templates of channel `sms` carry optional DLT template ID and registered header (sender ID); Orgs carry DLT entity ID.
**Consequences (testable):**
- An SMS campaign using a template without a DLT template ID is **hard-blocked** from activation with a clear error (decided 2026-07-07 — legal safety over onboarding friction; runbook FR-13 mitigates).
- Fields visible/editable in template editor and platform org detail.

#### FR-13: Onboarding runbooks as first-class docs
Documented, tested runbooks: (a) org DLT registration + header + template flow, (b) per-Org WhatsApp sender registration (Meta review via Twilio), (c) number procurement India. Stored in `docs/onboarding/` and linked from the platform console org page.
**Consequences (testable):**
- A new staff member (or future Subhash) can take an org from approved → both channels live using only the runbooks.

### 4.5 Sales-Ready Packaging

**Description:** The commercial wrapper: a pricing page on the marketing website, seed content so a new sales-team Org is productive in minutes, and onboarding defaults tuned to the beachhead. Realizes UJ-1, UJ-5.

#### FR-14: Pricing page
Marketing site gains a pricing page presenting per-Service pricing and three bundles in ₹ (Starter ₹499 / Sales Pro ₹999 / Omni ₹1,499 per seat/month + usage pass-through — proposed launch pricing, see addendum; Subhash may revise before the page ships), with "start pilot" CTA (contact/WhatsApp link — no self-serve checkout).
**Consequences (testable):**
- Page live on getkonnexa.com, mobile-clean, states manual/UPI billing plainly.

#### FR-15: Seed templates and defaults for sales teams
On org creation, seed: a WhatsApp/SMS template pack for sales workflows (intro, follow-up, site-visit/demo confirmation, re-engagement), default disposition codes tuned for sales (interested / callback / not interested / wrong number / DNC), and 2–3 default tags.
**Consequences (testable):**
- A fresh Org can send its first templated follow-up without authoring content.
- Seeds are copies (org-owned, editable), not shared references.

#### FR-16: Customer Zero live
Konnexa's own Org runs real outreach: numbers + WhatsApp sender registered, entitlements full, AI Assist on; prospect list worked through the dialler weekly.
**Consequences (testable):**
- ≥1 real campaign executed end-to-end on production before first external paid customer; friction log kept.

### 4.6 Manual Billing Support (ops-side)

**Description:** Billing stays outside the product (UPI/bank invoice, spreadsheet ledger). The product's only obligations: the Entitlement matrix is the source of truth for what's sold, and staff can see per-Org usage (messages, call minutes, seats, AI meters) monthly to invoice accurately.

#### FR-17: Per-Org usage summary for staff
Platform org detail shows month-to-date and last-month counters: outbound messages by channel, call minutes by direction, active seats, AI meters (FR-8).
**Consequences (testable):**
- Counters within ±2% of provider console numbers for the same period.
- `[ASSUMPTION: derived from existing tables (messages, calls) by aggregation query — no new event pipeline in v1]`

## 5. Non-Functional Requirements

- **NFR-1 Tenancy isolation:** All new tables carry `organization_id` with RLS, matching the platform standard; AI prompts contain exactly one Org's data (FR-6); lead webhook tokens are org-scoped and hashed at rest like all other tokens.
- **NFR-2 Fail-safe degradation:** AI (4.2) and lead automation (4.3) failures never block core flows — calls, ACW, inbound message handling proceed as if the feature were absent.
- **NFR-3 Enforcement latency:** Entitlement checks add ≤10ms p95 to enforced endpoints.
- **NFR-4 Compliance posture:** India SMS respects DLT gating (FR-12); DNC enforcement (existing) unchanged and covered by regression tests; recording of calls continues to follow existing consent posture `[ASSUMPTION: current recording consent handling is adequate for pilot — legal review deferred]`.
- **NFR-5 Cost guardrails:** AI unit cost tracked per call; target ≤₹3/call all-in at 5-minute average `[ASSUMPTION]`; alert to staff when an Org exceeds ₹2,000/month AI spend.
- **NFR-6 Observability:** New pipelines (AI, lead webhook) emit App Insights telemetry with correlation IDs; failures surface in the existing monitoring workbooks.
- **NFR-7 Quality bar:** pr-validate suite (ruff/bandit/pytest ≥65% coverage/e2e) passes; new endpoints covered by tests including entitlement-denial paths; e2e harness continues to blank Twilio creds.

## 6. Success Metrics

From the brief, restated as product-measurable:

- **SM-1 Revenue:** first paying customer → ₹50k MRR → **₹200k MRR** (sustainable). Tracked in the billing ledger (ops).
- **SM-2 Activation:** new Org performs first call or message within 24h of owner invite acceptance (self-serve) or within the assisted-onboarding session. Target ≥70%.
- **SM-3 Retention:** paying Orgs with weekly calls/messages activity 60 days after first payment. Target ≥80%.
- **SM-4 Expansion:** ≥20% of paying Orgs add a second Service or AI Assist within 90 days.
- **SM-5 AI adoption:** ≥60% of ACW confirmations on AI-entitled Orgs accept the AI summary with minor/no edits.
- **Counter-metrics:** AI cost per Org (NFR-5 cap), DND/spam complaint count (target 0 escalations), inbound leads lost to webhook errors (target <0.5%), ACW time regression for non-AI orgs (must be zero).

## 7. Out of Scope (with revisit triggers)

| Item | Trigger to revisit |
|---|---|
| Payment gateway / self-serve subscriptions | >20 paying customers on manual billing |
| Named plan tiers as product objects | Pricing stabilizes after ~10 customers |
| WhatsApp automation Layer 1 (button flows) | Immediately after MVP ships — first post-MVP epic (addendum roadmap) |
| Suggested replies in inbox; template copy generation | After AI Call Notes proves adoption (SM-5) |
| Meta Lead Ads native integration; Google lead forms; India portals (IndiaMART etc.) | Real customer demand; bridge via FR-9 until then |
| Email channel | Post-beachhead revenue |
| Support-segment features (SLA, CSAT) | Second segment entry |
| International markets, multi-region, multi-currency | ₹200k MRR runway |
| Autonomous outbound AI voice | Explicitly deferred (see brief addendum — regulatory) |
| Inbound AI voice agent | First voice-AI product, post-revenue |
| Enterprise hardening (VNet, SSO, staff 2FA) | First enterprise client |

## 8. Open Questions

Resolved 2026-07-07 (decisions in `.memlog.md` and folded into the FRs above): trial defaults (Q3), DLT hard-block (Q4), AI latency/cost targets (Q5), launch pricing proposal (Q1 — Subhash may still revise numbers before the pricing page ships).

Carried forward:
- **Q2 (architecture phase):** Transcription provider (Twilio Voice Intelligence vs. external STT) — criteria: Hinglish accuracy, ₹/min, ≤20s latency for a 5-minute call.

## 9. Assumption Index

Remaining working assumptions (safe defaults, veto on review): §2.2 (no geo-blocking of sign-up), FR-8 (alerting, no hard AI cap), FR-9 (webhook phone lands as voice+whatsapp channels), FR-10 (round-robin task assignment), FR-17 (aggregation queries, no event pipeline), NFR-4 (current recording-consent posture adequate for pilot — legal review deferred to first enterprise-shaped customer), §4.2 (click-to-call calls included in AI pipeline alongside dialler calls).
