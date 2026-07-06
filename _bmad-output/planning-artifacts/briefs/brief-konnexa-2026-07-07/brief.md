---
title: "Product Brief: Konnexa"
status: review
created: 2026-07-07
updated: 2026-07-07
---

# Product Brief: Konnexa

## Executive Summary

Konnexa is a multi-tenant business-communication platform that gives customer-facing teams voice calling (PSTN and in-browser softphone with a power dialler), SMS, and WhatsApp in one workspace — contacts, conversations, calls, tasks, and campaigns unified instead of scattered across a phone system, a WhatsApp phone, and a spreadsheet.

The wedge is SMB **sales teams**: teams that live on outbound calls and WhatsApp follow-ups but can't justify enterprise contact-center pricing or complexity. The initial market is **India** — WhatsApp-first buyers, dense SMB sales culture — serving any team size from 2 seats to 100+, with international expansion once revenue provides runway. Konnexa gives them a dialler, a shared inbox, and campaign tooling they can be productive in on day one. The platform underneath is deliberately horizontal — the same core serves customer support and service teams next, and each customer subscribes only to the services they need (channel by channel, inbound and/or outbound), which is also the pricing model.

Why now: the platform is built and deployed to production — multi-tenant architecture, Twilio subaccount per org, power dialler, platform-admin console, CI/CD across three environments. The immediate objective is commercial: land paying sales-team customers to make the business self-sustaining, then expand segment by segment.

## The Problem

An SMB sales team today runs its outreach across disconnected tools:

- **Calls** happen on personal mobiles or a basic VoIP line — no call log tied to the customer record, no recordings, no way for a manager to see activity or coach.
- **WhatsApp** — where their customers actually reply — lives on one shared handset or agents' personal numbers. Conversations are invisible to the team, lost when an agent leaves, and impossible to hand over.
- **Follow-ups** live in spreadsheets and memory. Missed calls silently become lost deals; nobody is accountable for calling back.
- **Volume outreach** (a promo blast, a call-down list) is manual: copy-paste messages one by one, dial numbers one by one, with no do-not-call discipline and no record of who was reached.

The tools that solve this — contact-center suites and enterprise CPaaS — are priced and designed for large operations with admins to configure them. Everyone below that gets left in the gap: too big for a shared handset, not big enough for a call-center project — a range that runs from the 2-seat founder-led team to a 100-seat operation. The cost of the status quo is direct revenue leakage — missed callbacks, dropped threads, no visibility into what's working — plus compliance exposure (consent, DNC) most teams don't even know they carry.

**Validation status (honest):** this problem statement is drawn from the product's design rationale, not yet from customer interviews — no prospect conversations have happened. Validating it with real sales teams is the first success-criteria item, not a footnote.

## The Solution

One workspace where a customer-facing team's entire communication life happens:

- **Call from the browser** — a WebRTC softphone with availability states, inbound routing to available agents, recordings, and every call logged against the contact automatically. For volume outbound, a **power dialler**: upload a list, set calling hours and retry rules, and work through it call after call with disposition codes, after-call-work timers, DNC enforcement, and a live supervisor dashboard.
- **One inbox for WhatsApp and SMS** — conversations are team-visible threads on the customer record, assignable and hand-over-able, updating in real time.
- **Lightweight CRM built in** — contacts, tags, notes, tasks with their own lifecycle (a missed call becomes a follow-up task, not a memory), template library, and bulk campaigns.
- **Subscribe to what you need** — each organization activates only the services it wants: WhatsApp only, voice only, inbound only, outbound only, or any combination. Start with one channel at a small price, add more as the team grows. This entitlement model *is* the pricing model.
- **Self-serve, with hands-on help when it matters** — sign up, get provisioned an isolated communications account (own Twilio subaccount) and phone numbers, and start working. For larger or less technical customers, Konnexa configures the workspace for them — assisted onboarding as a service, not a paywall.

## What Makes This Different

- **Voice + WhatsApp + SMS genuinely together at SMB price.** Most alternatives pick one lane: voice-first diallers treat messaging as an add-on; WhatsApp inbox tools don't do calls at all. Sales conversations don't respect channel boundaries — Konnexa's thread model doesn't either.
- **Pay-per-service packaging.** Suite competitors sell bundles; Konnexa's channel × direction entitlements let a customer start at the price of exactly one capability. Lower entry price, natural expansion revenue.
- **Day-one productivity, no admin layer.** Opinionated defaults (routing, dispositions, DNC, templates) instead of a configuration project.
- **Honest assessment:** there is no technical moat — the telephony layer is Twilio, and funded competitors exist in adjacent lanes (voice-first: Aircall, JustCall, CloudTalk; WhatsApp-first: WATI, Interakt). The advantages are packaging, breadth-at-price-point, and execution speed as a solo builder with the platform already live. The moat must be earned through distribution and product velocity, not claimed.

## Who This Serves

**Primary: SMB sales teams in India, 2–100 seats.** A founder or sales manager whose team spends the day on outbound calls and WhatsApp follow-ups: real estate brokerages, ed-tech and coaching sales floors, insurance and financial-product agencies, travel agents, D2C brands doing high-touch selling. They buy on price, activate fast or churn, and their measure of success is simple: more conversations reached, fewer follow-ups dropped, and a manager who can finally see the pipeline of activity.

Within each customer, three personas: the **agent** (lives in the dialler and inbox all day — speed and flow matter most), the **supervisor** (live dashboard, coaching, list and DNC discipline), and the **owner/admin** (billing, seats, numbers, results).

**Secondary (next segment): customer support/service teams** — the same platform inbound-first. **Enterprise-shaped customers** are served opportunistically with assisted onboarding — Konnexa configures the workspace for them — rather than being designed for up front.

**Customer zero: Konnexa itself.** All marketing outreach for Konnexa runs through Konnexa — its own dialler, WhatsApp, and campaign tooling. Every rough edge is felt by the builder before a customer feels it.

## Success Criteria

**Business (the number that matters): ₹200,000 MRR** — the point where infrastructure and operating costs are covered and the journey is self-sustaining. Working math to make it concrete: at an average of ₹4,000/month per customer (a ~5-seat team on 1–2 services), that is roughly **50 paying customers**; fewer if larger teams or more services per customer land. Milestones on the way: first paying customer → ₹50k MRR (infra floor) → ₹200k MRR (sustainable).

**Validation (precedes revenue):**
- Konnexa's own outreach running end-to-end on Konnexa (customer zero live) — the first "deal won" is the product doing its own selling.
- 10+ real prospect conversations logged, with the problem statement revised from what they actually say.

**Product signals:**
- Activation: a new org makes its first call or sends its first message within 24 hours of sign-up (self-serve), or within the assisted-onboarding session.
- Retention: paying orgs still active (calls/messages flowing) 60 days after first payment.
- Expansion: at least some customers adding a second service (channel or direction) — proof the entitlement ladder works.

## Scope

The platform (dialler, inbox, CRM, campaigns, multi-tenancy, admin console) is built and deployed. MVP scope is therefore the gap between "built" and "billable":

**In:**
- **Entitlements v1** — per-org service matrix (channel × direction) stored and enforced in the product; set by Konnexa staff in the platform-admin console. This is the one substantial build item.
- **Manual billing** — monthly invoice via UPI/bank transfer, tracked outside the product. No payment gateway.
- **India channel compliance** — DLT sender/template registration path for SMS (TRAI); per-org WhatsApp sender onboarding as a documented, assisted runbook.
- **Sales-ready packaging** — pricing page on the marketing site, seed template packs and onboarding defaults flavored for sales teams.
- **Customer zero live** — Konnexa's own org running real outreach through the product.
- **AI call notes** — the single MVP AI feature: call recording → transcript → summary, suggested disposition, and drafted follow-up task, pre-filled into the After-Call-Work screen. Attacks ACW time (already measured in the dialler), works for Hindi/Hinglish calls, costs pennies per call. Broader AI roadmap is in the addendum.

**Explicitly out (with triggers to revisit):**
- Payment gateway / self-serve subscriptions → when manual billing exceeds ~20 customers
- Email channel → post-MVP, after beachhead revenue
- Support-segment features (SLAs, CSAT) → second segment, after sales beachhead
- International markets → at ₹200k MRR runway
- Multi-region infra, enterprise hardening (VNet/private link), staff 2FA → first enterprise client

## Vision

In three years, Konnexa is the communication operating system for customer-facing SMB teams: the same horizontal core serving sales, support, and operations, each activated service by service. India first, then the same WhatsApp-first playbook in Southeast Asia, the Middle East, and beyond. Email and new channels join voice/SMS/WhatsApp in one thread model. The intelligence layer that starts with MVP call notes grows into suggested replies, conversation intelligence for supervisors, lead scoring, and AI-first missed-call response — an advantage compounding on the conversation data Konnexa already holds and competitors have to integrate for. The business stays lean: self-serve plus assisted onboarding, sustained by expansion revenue as customers grow from one service to many.
