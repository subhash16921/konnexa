# Architecture Memlog — Konnexa MVP (Built to Billable)

Decisions made after the spine was ratified. Each entry names the AD it refines.

## 2026-07-07 — AD-5: STT provider selection (PROVISIONAL — pending measured bake-off)

**Candidates (decided with user):** Sarvam AI (batch job API, `saaras:v3`) and Deepgram (`/v1/listen`, `nova-3` + `language=multi`). Both implemented behind `settings.stt_provider` in `app/services/transcription.py` (story 2.1).

**Provisional default: `sarvam`.** Rationale:

- **Cost (NFR-5, ≤₹3/call total AI):** Sarvam ₹0.50/min → ₹2.50 STT for a 5-min call, leaving LLM headroom. Deepgram nova-3 multilingual ~$0.0092/min ≈ ₹0.81/min → ≈₹4.05 for the same call — STT alone busts the envelope.
- **Fit:** Sarvam is built for Indian-language + code-mixed (Hinglish) telephony audio; that is exactly our input.
- **Kept fallback:** Deepgram is sync and historically fast — the latency-safe fallback if Sarvam batch turnaround fails the budget.

**Status: pending measured bake-off** (deferred by user decision 2026-07-07 until real recordings + API keys exist). The deferred run (`scripts/stt_bakeoff.py`) must fill in:

1. **Hinglish accuracy** — side-by-side transcripts on ≥5 real phone-quality recordings (hi / Hinglish / en), judged manually.
2. **Latency** — Sarvam batch-job turnaround vs the ≤20s/5-min-call pipeline budget (FR-6). This is the #1 open risk: batch turnaround is unpublished.
3. **Measured ₹/call** — actuals from `cost_estimate_inr` vs the list-price estimates above.

**Overturn procedure:** flip `stt_provider` default in `app/core/config.py` + append the measured entry here. Nothing else changes (AD-5 interface holds).
