# Brief Addendum — Konnexa

Depth that belongs in downstream documents (PRD, architecture), not the 2-page brief.

## International expansion implications (parked until runway exists — market is India-first)

Decision 2026-07-07: India-first by default; international (incl. US) only after ₹200k MRR runway. When that trigger fires:

- **Telephony regulation is per-country**: US outbound SMS needs A2P 10DLC registration; many countries restrict number purchase (proof of address/business); WhatsApp Business sender registration is per-number with Meta review. Expansion = a supported-country matrix per channel, not a switch.
- **Data residency & latency**: all infrastructure deploys to a single Azure region (Central India) — ideal for the Indian market. EU/US customers would raise residency questions and see latency on SSE/voice signaling; multi-region is a scale-stage project.
- **Currency & tax**: INR + GST first; multi-currency display and VAT handling on expansion.
- India-first also simplifies: DND/TRAI compliance for Indian SMS/voice is the one regulatory regime the MVP must respect (worth a PRD line item — DLT registration for SMS templates in India).

## Entitlements model — first-pass shape (for billing PRD slice)

Per-organization service matrix: channel (`voice` | `sms` | `whatsapp` | future `email`) × direction (`inbound` | `outbound`), plus seats. Enforcement points already exist in the codebase: channel_type is pervasive (contacts, conversations, messages, templates, campaigns, channel_accounts), role system v2 + seat_limit are live. Missing: entitlement storage per org, enforcement middleware, plan/pricing definitions, upgrade/downgrade flows, usage metering for per-message/minute costs.

## Competitive lanes (quick reference)

- Voice-first SMB diallers: Aircall, JustCall, CloudTalk, Kixie — strong dialler/integrations, WhatsApp weak or absent.
- WhatsApp-first inbox/commerce: WATI, Interakt, DelightChat — no voice.
- Enterprise CPaaS/CCaaS (Twilio Flex, Genesys): too heavy/expensive for the target segment.
- Konnexa position: the intersection (voice + WA + SMS in one thread model) at self-serve SMB pricing with per-service packaging.

## AI roadmap (decided 2026-07-07; MVP slice = AI call notes)

Strategy: AI features aren't the moat — Konnexa's position holding the full conversation record is. AI makes the existing loop faster and rides the entitlement ladder ("AI Assist" as a billable service = expansion revenue).

1. **MVP — AI call notes**: recording → transcription (~₹1–2/call, the dominant cost) → Claude Haiku-class model (fractions of a paisa/call) → summary + suggested disposition + drafted follow-up task, pre-filled in ACW. Hindi/Hinglish → English summaries = India wedge. Guardrails: single-org data per prompt (tenant isolation), per-org token metering from day one, prompt-caching on the stable prefix, Batch API (50% off) for any non-realtime analytics.
2. **Fast follow**: suggested replies in inbox (thread context + template library); template/campaign copy generation (DLT-compliance-aware for India SMS).
3. **Post-₹200k ladder**: conversation intelligence for supervisors (objection patterns, script-variant performance) → lead scoring / best-time-to-call from own outcome data → missed-call AI first-touch (WhatsApp) → compliance guard (DNC/consent phrases in transcripts) → voice AI agents (deliberately last: crowded, costly, latency-sensitive).

## Lead ingestion roadmap (beyond CSV — PRD input)

Priority order, by cost-to-build vs. value for India SMB sales teams:

1. **Generic inbound lead webhook** (small build, unlocks everything): per-org endpoint + secret (`POST /v1/leads/inbound`), field mapping → contact + channel + optional auto-task/campaign enrolment. Instantly compatible with Zapier / Make / **Pabbly Connect** (popular in India), website form builders (WordPress/Elementor, Framer, Webflow), and any landing page. Reuse the `webhook_events` raw-payload + idempotency pattern; dedupe on phone via the existing `uq_contact_channel` constraint.
2. **WhatsApp click-to-chat ads (Meta CTWA)** (nearly free): ad click opens a WhatsApp thread → existing inbound webhook already creates contact + conversation; capture the ad `referral` metadata Twilio passes into `contact.source`/metadata. This is the highest-converting ad format for Indian SMBs and Konnexa already does 90% of it.
3. **Missed-call-number as lead source** (exists): publish a tracking number; inbound call → contact + follow-up task — already built, just needs positioning/onboarding copy.
4. **Meta (Facebook/Instagram) Lead Ads native**: Graph API `leadgen` webhooks; requires a Meta developer app, `leads_retrieval` permission and app review — weeks of lead time, so start via route 1 (Zapier/Pabbly bridge) and build native once demand is proven.
5. **Google Ads lead form assets**: built-in webhook delivery — cheap once route 1 exists (same endpoint, one mapping preset).
6. **India portal integrations** (segment-driven, post-MVP): IndiaMART Push API, JustDial, TradeIndia; for real-estate teams 99acres/MagicBricks/Housing.com. High willingness-to-pay; build per beachhead-customer demand.
7. **Public API keys per org**: programmatic lead push for customers with developers — falls out of route 1's endpoint design.

## WhatsApp conversational automation roadmap (PRD input, 2026-07-07)

"Customer clicks → inputs → gets answered" flows, in three layers:

1. **Layer 1 (first slice, sequence after lead webhook + CTWA)**: interactive messages via Twilio Content API — quick-reply buttons (≤3) and list menus (≤10). Build: conversation state machine (table/Redis), 2–3 **canned org-configurable flow templates** (lead qualification, office-hours auto-reply, menu routing) — explicitly NOT a visual builder (multi-month product); human-handoff rule (flow ends or off-script input → bot silent, conversation assigned, normal inbox thread). Button taps arrive on the existing inbound webhook.
2. **Layer 2 (on customer demand)**: Meta WhatsApp Flows (multi-screen in-chat forms) — supported via Twilio Content API; heavier build + approval.
3. **Layer 3 (post-trust)**: AI-answered conversations (Claude within guardrails, confidence-based human handoff) — slots into the AI ladder next to missed-call AI first-touch.

Constraint: WhatsApp 24-hour session window — freeform + buttons inside 24h of last customer message; outside it only approved templates re-open. Click-triggered qualification flows live inside the window.

## Voice AI position (decided 2026-07-07 — do not relitigate without trigger)

**Autonomous outbound AI cold-calling: explicitly deferred, likely never as a cold-list feature.** Rationale: TRAI UCC/DND regime (140-series, DLT) in India; US FCC ruling makes AI-voice robocalls illegal under TCPA without prior express consent; carrier number-reputation risk lands on Konnexa; contradicts the beachhead pitch (dialler = maximize human talk time). Power dialler stays human-centric through beachhead.

Safer voice-AI ladder instead (post-revenue): (1) AI assist during human calls (live coaching, extends call-notes pipeline); (2) **inbound AI voice agent** — missed/after-hours calls, qualify + book callback (customer-initiated = clean consent; see existing `docs/enterprise-review/backlog-voice-agent-desktop.md`); (3) warm outbound only with explicit consent (e.g. appointment confirmations); (4) autonomous cold outbound last, if ever, with per-campaign consent mechanics.

## Deferred-by-decision items (do not re-raise without trigger)

- Email as a channel: net-new (provider, threading model) — post-MVP.
- Customer support/service segment features (SLAs, CSAT): after sales beachhead earns revenue.
- Enterprise hardening (VNet/private link), platform staff 2FA: deferred until a real enterprise client.
