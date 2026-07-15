# Parked Ideas

Deliberately parked — not forgotten. Each entry names its wake-up trigger.

## AI outbound calling (AI telecaller) — parked 2026-07-07

**Prompt:** Sicada.ai ad — AI voice agents doing outbound lead calling at ₹5–9/connected call vs ₹26–75 human telecaller ("cut calling cost by 90%").

**Feasibility (assessed 2026-07-07):** Buildable on our stack, and the MVP is quietly assembling the substrate: per-org Twilio voice + numbers, power dialler + campaigns (outbound machinery), disposition codes, `ai_assist` entitlements + per-org AI metering (Epic 2), lead webhook intake (Epic 3), India compliance muscle (Epic 4). An AI caller would land as a new entitled service (e.g. `ai_calling`) on existing plumbing — a new component, not a new platform.

**Genuinely new/hard:**
1. **Real-time loop** (streaming STT → LLM → TTS, ~500–800ms turn budget, barge-in) — different discipline from the Epic 2 batch pipeline. Twilio ConversationRelay is purpose-built for this and fits our per-org Twilio model; Sarvam has streaming STT + Hindi TTS.
2. **Hinglish quality in production** — demo-easy, production-hard; a clumsy bot is worse than no call.
3. **TRAI/UCC compliance** — DND registry, telemarketer registration, AI-disclosure expectations; done wrong, client numbers get blocked. Voice sibling of our DLT work.
4. **Unit economics** — ₹5–9/connected call is plausible (2–3 min × telephony + streaming STT + Haiku-class LLM + TTS ≈ ₹4–12) but margin-thin on Twilio India PSTN rates; a real build may need a cheaper India voice carrier for this feature.

**Wake-up trigger:** MVP billable AND Epic 2 live with real per-org AI cost/quality telemetry (to price it honestly). First step then: `bmad-technical-research` spike — Twilio ConversationRelay (build) vs voice-agent platforms (buy/pilot).

**Nothing being built forecloses this** — AD-5's provider abstraction and the entitlement model were designed to extend.

## Interactive per-org onboarding checklists (client registration logging) — parked 2026-07-08

**Prompt:** Subhash, reviewing the in-console runbooks: "whatever steps we are doing, like for DLT registration, we click on that particular step and it gets logged on client page."

**The idea:** turn the three India onboarding runbooks from static reference docs into per-org checklists — each step checkable from the org's context, recording who/when (and surfacing in the org detail + audit trail). Answers "where are we with client X's onboarding?" for any staff member, across the multi-day DLT/Meta/number-procurement waits.

**Shape when built:** `org_onboarding_steps` table (org_id, runbook, step_key, checked_by_platform_user, checked_at, note) + platform API + checkbox rendering over the runbook markdown + audit entries. Design questions to settle at build time: step identity when runbook text changes (stable step keys vs. positional), uncheck semantics, partial/blocked states (e.g. "submitted, awaiting Meta"), whether progress % shows on the orgs list.

**Why parked, not built (decided 2026-07-08):** the runbooks are unvalidated drafts — step keys would churn as soon as the portal dry-run corrects them; Customer Zero's friction log (5.3) is the validation input that freezes the real steps. Interim: log onboarding milestones manually in the org's notes/audit trail during Customer Zero — doubles as design research.

**Wake-up trigger:** Customer Zero complete + runbooks corrected from the dry-run (4.2 flipped to done). Then this is a strong first post-MVP story — likely alongside the second client onboarding, when two-staff coordination makes it pay.

**Document-handling decision (2026-07-08, Subhash):** no formal process for client KYC docs (GST/PAN/LOA) yet — handle case-by-case with early clients and observe comfort levels; formalize (self-serve reframe vs. managed-onboarding add-on) only if a real need emerges. Research findings live in the 2026-07-08 session: sharing is industry-standard (MSG91/Gupshup/Exotel all require the same set); two models = guided self-serve (client uploads directly to operator/Meta, provider custodies nothing) vs managed/done-for-you (paid add-on, DPDP custody obligations). Konnexa stores only resulting IDs either way.

## Per-user channel privileges (org-admin controlled) — parked 2026-07-08

**Prompt:** Subhash, after seeing entitlement enforcement work: "the platform admin gives the org the ability, but the admin in that particular org decides who should have what privileges?"

**The idea:** a third permission layer. Today: (1) platform→org entitlements (what the org pays for, Epic 1, fail-closed) and (2) org→role gates (viewer/agent/supervisor/admin). Layer 3 = org→individual: *this* agent may call, *that* one only messages. Legitimate: real orgs restrict costly channels ("only senior reps dial"); unlocks mixed seat types (2 Sales Pro + 8 Starter seats in one org) — a monetization pattern competitors use.

**Why parked:** beachhead SMB sales teams (5–25 seats, everyone does everything) don't need it; the role layer absorbs most requests; per-user toggles complicate per-seat-per-tier invoicing before invoice #1 exists. Composition when built: effective = org entitlement AND role AND user grant, all fail-closed — the six boundaries already funnel through `check_entitlement(org, service)`, so the layer is one extra lookup at that choke point plus a per-membership flags column + admin UI. The A+B softphone story (deferred-work.md) deliberately adds a `canUseVoice(org, user)` frontend seam so this slots in without rework.

**Wake-up trigger:** first client asking to restrict a channel per user, or first deal where mixed seat pricing would close it (that moment also answers the pricing question).

## Entitlement change approval workflow (maker-checker) — parked 2026-07-08

**Prompt:** Subhash, after story 1.6 shipped: "the enablement and disablement must also be approved by platform-admin."

**Already true today (no build needed):** entitlement grant/revoke is platform-staff-only and two-tiered — sales staff can only READ (`require_sales_or_admin` on GET), only the platform_admin role can PATCH (`require_admin`), every change lands in `audit_logs` with before/after, cache invalidated post-commit. Tenants have zero self-serve path.

**The stronger version (what's parked):** maker-checker — sales *proposes* an entitlement change, platform_admin *approves/rejects* before it takes effect. Shape when built: pending-changes table (org_id, changes, proposed_by, status) + approve/reject endpoints reusing the existing audit + post-commit cache-invalidation plumbing + a small approvals queue in the console. Roughly one story.

**Why parked (agreed 2026-07-08):** with a single platform admin, proposer and approver are the same person — pure friction, zero control. The audit trail already provides the accountability approvals exist for at this scale.

**Wake-up trigger:** first staff hire who should prepare entitlement changes but not execute them (same class of trigger as per-user privileges above).

**Adjacent unqueued idea (noted, not decided):** tenant-facing "Request upgrade" action behind the gated-UI prompts (today they dead-end at "contact Konnexa") — files a task/notification for staff; demand-side approval that fits the Customer-Zero phase. Raise again after 5.3 if the friction log shows upgrade asks.

## In-product customer onboarding: number purchase + Twilio secondary KYC profiles — parked 2026-07-10

**Prompt:** Subhash, mid-Customer-Zero, after personally hitting the manual Twilio console work (three-account setup, Trust Hub KYC forms, number purchase blocked on compliance): "Can we also bring all the steps to konnexa for profile creation and document submission of the customer even the no provisioning?" Follow-up settled the surface: platform-admin first or customer self-serve?

**The idea:** two features, one checklist surface:
1. **Number search + purchase in-product** — Twilio REST (search `AvailablePhoneNumbers` → purchase into the org's subaccount). The hard half (assignment + webhook wiring) already exists in `twilio_numbers.py`; purchase is the documented gap ("Buying brand-new numbers … is a separate" — its docstring). Highest value, smallest build.
2. **Customer KYC via Trust Hub Secondary Customer Profiles** — the ISV-designed flow: Konnexa collects the client's business details + documents, creates a *secondary* profile via the Trust Hub API under Konnexa's primary (created 2026-07-10 for all three env accounts), submits for review, tracks status per org. Customer never touches the Twilio console.
   Limits that stay manual/tracked-only: India DLT (operator portals, no API — checklist + store Entity/Template IDs, already gating campaigns), WhatsApp senders (semi-automatable, Meta review in loop), review latency (Twilio's/Meta's/DLT's clock, not ours).

**Surface decision (2026-07-10, Subhash agreed):** platform-admin first — money (number purchase with no automated billing) and compliance-rejection risk want a staff gate; volume is one customer; plumbing is a week old. ONE piece customer-side from day one: document upload + "request a number" on an owner-visible onboarding checklist (the docs are theirs; chasing them over email is instant friction). Request/execute split: owner requests in the app, staff executes in platform-admin. Architecture hedge: build org-scoped service functions (`submit_org_profile(org)`, `purchase_number(org, criteria)`) called from platform-admin routes — self-serve later is UI + entitlement check over the same functions, not a rebuild. Natural composition with the parked "interactive per-org onboarding checklists" idea above (2026-07-08) — this supplies the automated steps for that checklist.

**Why parked:** the Customer-Zero friction log is actively generating the evidence that ranks this against the persona gaps (follow-up engine, segments, agent reports). Billing automation is a prerequisite for the self-serve stage.

**Wake-up trigger:** Customer Zero friction log complete; strongest signal = number purchase (staff stage) as first post-MVP ops story, likely alongside the second client's onboarding. Self-serve stage waits for billing automation + signup volume outpacing concierge capacity.

## AI voice agent on the auto-dialler (idea, 2026-07-16 — user request: "just log it")

An org configures an AI agent (not a human) as the "caller" on a dialler
campaign: the dialler places the call, an AI voice agent (STT ↔ LLM ↔ TTS
loop over the Twilio media stream) runs the sales pitch/qualification, and
outcomes land as dispositions + AI notes + follow-up tasks.

**Can Konnexa do it today?** No — the dialler bridges calls to HUMAN agents
via the browser softphone. But the hard substrate already exists: per-org
Twilio voice + conference dialler + AMD, the campaign/recipient model,
disposition codes, the AI-notes pipeline (Sarvam STT + Anthropic), and
per-org entitlements to gate it as a paid add-on.

**Competition:** dedicated AI-voice-agent platforms exist and are hot
(Vapi, Bland, Retell globally; Sarvam/Gnani/Ori building Indian-language
voice agents; Exotel and Ozonetel ship AI voice bots). Our direct set
(NeoDove, TeleCRM) does NOT have autonomous AI calling — they are
human-telecaller tools. An "AI SDR that speaks Hindi" on top of our
existing dialler would leapfrog the direct competition rather than chase it.

**Prereqs before attempting:** Twilio Media Streams (websocket audio),
low-latency streaming STT/TTS (Sarvam streaming APIs), barge-in handling,
TRAI/consent compliance for automated calls, and a human-handoff path.
Revisit when Customer Zero proves the human loop and asks for scale.
