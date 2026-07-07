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
