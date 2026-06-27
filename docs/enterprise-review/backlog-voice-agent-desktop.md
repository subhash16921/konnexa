# Enterprise Review — Voice / Agent-Desktop backlog

Findings deferred from polish work, to be folded into the application-layer
enterprise review (Voice/softphone). Graded against CCaaS agent-desktop norms
(Genesys, Five9, Amazon Connect CCP, Twilio Flex, Webex, NiCE, 8x8, Talkdesk).

## 1. Persistent, app-wide agent / softphone widget  *(P1 — ✅ DONE 2026-06-27, PR #43)*

**Shipped:** softphone moved into the app shell as one persistent, docked
(bottom-right), collapsible widget on every page; always-visible presence;
auto-expands on incoming/active call; device + presence persist across
navigation; click-to-call via SoftphoneContext (Contacts "Call", Calls "Call
back"/"New call"). Matches the embedded-softphone / utility-bar standard.

<details><summary>Original finding</summary>
**Standard:** the softphone + an always-visible **presence control** (Available /
Break / Offline) are a **persistent, docked widget** shown on every page, not a
panel toggled open per page. ([Webex Agent Desktop](https://help.webex.com/en-us/article/itebdl/Get-started-with-Agent-Desktop),
[Google CCAI](https://docs.cloud.google.com/contact-center/ccai-platform/docs/agent-desktop-overview),
[NiCE](https://www.nice.com/glossary/what-is-an-agent-desktop))

**Current:** the softphone is a page-local panel on `/calls` toggled by "New call".
Agent status only shows while that panel is open. We made it stay open after a
call (incremental), but the real fix is a global docked widget + presence bar so
the agent always sees and controls their state.

**Action:** lift the `Softphone` into the app shell (layout) as a persistent
docked widget; surface presence in a top/side bar; keep call history on `/calls`.
</details>

## 2. Event-driven call-status updates (SSE), not polling  *(P1 — ✅ DONE 2026-06-27, PR #45)*

**Shipped:** per-org Redis channel `org:{id}:calls`; backend publishes Call events
on create + on the Dial-action completion (status/duration); `GET
/v1/voice/calls/stream` streams them (keepalive 15s); the Calls page consumes an
EventSource and upserts. Polling removed. Reuses the dialler SSE pattern.

<details><summary>Original finding</summary>
**Standard:** real-time call state is pushed via WebSocket/SSE; polling is
"easy but inefficient." ([Polling vs WebSocket vs SSE](https://dev.to/vishwark/realtime-communication-in-frontend-polling-vs-websocket-vs-sse-566l))

**Current:** after a call ends we poll `/api/calls` a few times to catch the
Twilio completion callback (status + duration). Works, but is below standard.

**Action:** reuse the existing dialler SSE pattern (`/api/dialler/dashboard/stream`)
to push call-status/duration updates to the Calls view (and the agent widget) when
the Twilio status callback lands — drop the polling.
</details>

## 3. Not-Ready / Break **reason codes**  *(P2 — ✅ DONE 2026-06-27, PR #46)*
Shipped: going on Break prompts for an AUX code (Lunch/Meeting/Training/Personal/
Short break — 5, activity-specific), persisted on `membership.availability_reason`.

<details><summary>Original finding</summary>
**Standard:** Not-Ready/Break states carry reason codes (Break, Lunch, Training,
Meeting) for adherence reporting. ([Cisco UCCX reason codes](https://comstice.com/blog/post/cisco-uccx-reason-codes))
**Current:** a single flat "break" state, no reason. **Action:** add configurable
reason codes per org; record on the availability change.
</details>
*(Follow-up: org-configurable reason-code list — currently a fixed default set.)*

## 4. After-Call Work (ACW) / wrap-up state  *(P2 — ✅ DONE 2026-06-27, PR #48)*
Shipped: after an outbound call the agent enters a wrap-up state to log a
disposition (7 codes) + notes, then Done → ready; ACW timer auto-returns at 120s.
Backend POST /v1/voice/calls/{id}/disposition (republished via SSE); disposition
shown in call history. Follow-up: ACW for inbound calls (needs linking the browser
leg to the server-created Call).

<details><summary>Original finding</summary>
**Standard:** after a call, the agent enters an **ACW/wrap-up** state (disposition,
notes) before becoming routable again. ([Amazon Connect agent states](https://docs.aws.amazon.com/connect/latest/adminguide/metrics-agent-status.html))
**Current:** none for the softphone path (the power-dialler has ACW concepts).
**Action:** add an ACW state + disposition capture to the softphone call lifecycle.
</details>

## 5. Explicit "On call / Busy" system state during a call  *(P2 — ✅ DONE 2026-06-27, PR #46)*
Shipped: header badge shows "On call" + timer with a cyan dot during a call; idle
shows real presence (Available / On break · reason / Offline), replacing the
ambiguous line-idle "Ready".

<details><summary>Original finding</summary>
**Standard:** while on a call the agent's *system* state reads Busy/On-Contact
(engaged), layered over their *set* presence, reverting after. Amazon Connect
shows the agent "simultaneously not-ready and On contact." ([Connect agent status](https://docs.aws.amazon.com/connect/latest/adminguide/metrics-agent-status.html))
**Current:** during a call the widget shows the call timer/badge (engaged) while the
presence toggle keeps the set state — close, but no explicit "On call" system state.
**Action:** surface a distinct Busy/On-Call indicator during active calls.

## 6. Configurable outbound-while-Not-Ready policy  *(P2 — current default already standard-compliant; build deferred)*
Break allows outbound (correct default per Amazon Connect); Offline blocks it. The
*optional* org toggle to block outbound in chosen Not-Ready states is deferred until
an org requests it — no behavior gap today.

<details><summary>Original finding</summary>
**Standard:** outbound calls while Break/Not-Ready are allowed by default (Break
gates *inbound* only); some orgs configure stricter blocking. ([Connect](https://docs.aws.amazon.com/connect/latest/adminguide/metrics-agent-status.html))
**Current:** Break allows outbound (correct default); Offline blocks it. No policy
toggle. **Action:** add an org policy to optionally block outbound in chosen
Not-Ready states.
</details>

---
*Already shipped, standard-aligned:* presence never controls the live call
(pending-state pattern), call-back / click-to-call from history, call-history
status + duration via the Twilio Dial action callback.
