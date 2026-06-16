# Konnexa Power Dialer — Product Requirements Document

**Version:** 1.0 | **Date:** 2026-06-16 | **Sprint:** 3

---

## 1. Problem Statement

Konnexa's current voice capability (Sprints 1 & 2) handles inbound routing and browser-based calling. Sales teams using Konnexa for outbound campaigns have no structured way to run high-volume outbound calling. Agents dial manually, there is no campaign queue, no compliance guardrails, no supervisor oversight, and no outcome tracking. This makes Konnexa uncompetitive for any sales-focused customer.

---

## 2. Goals

| Goal | Metric |
|---|---|
| Enable structured outbound calling campaigns | Campaign created → agents dialling within 5 min |
| Increase agent talk time | Target >40 min talk time per agent per hour |
| Enforce compliance | Zero calls outside allowed hours; DNC violations = 0 |
| Give supervisors live visibility | <2s latency on real-time dashboard |
| Capture call outcomes | 100% of completed calls have a disposition logged |

---

## 3. User Roles & Permissions

| Role | Scope |
|---|---|
| **Owner** | Org setup, billing, create/remove Admins, all permissions below |
| **Admin** | Create/manage campaigns, upload contact lists, manage DNC list, configure dispositions, configure retry rules, manage users |
| **Supervisor** | Upload contact lists, configure retry rules, monitor agents live (Listen/Whisper/Barge), view real-time dashboard, run reports |
| **Agent** | Join campaign queue, make power dialler calls, log dispositions, view own stats only |

---

## 4. Feature Requirements

### 4.1 Campaign Management

- Admin/Supervisor can create a voice campaign with: name, description, assigned agents, channel account (Twilio number), calling hours (start/end time + timezone), and max daily attempts per contact.
- Campaign states: `draft → active → paused → completed → archived`.
- Admin/Supervisor can pause/resume/stop a campaign at any time.
- Campaign is scoped to the org (multi-tenant — each org's campaigns are fully isolated).
- Campaign shows live stats: total contacts, called, connected, pending, DNC-skipped.

### 4.2 Contact List Management & DNC

- Admin/Supervisor uploads a CSV contact list per campaign. Required columns: `name`, `phone`. Optional: `email`, `notes`, and any custom fields.
- System validates phone number format on upload and flags invalid entries before import.
- **DNC List**: Org-level DNC list maintained per org. Admin can upload a DNC CSV or add numbers manually. Numbers on the DNC list are automatically skipped when a campaign runs — never dialled.
- **National DNC**: System displays a reminder that the org is responsible for scrubbing against the National Do Not Call Registry before upload. Konnexa enforces the org's own DNC list.
- Agents can flag a contact as DNC during a call — contact is immediately added to the org DNC list and no further dials are made.

### 4.3 Calling Hours Enforcement

- Each campaign has a `calling_hours_start`, `calling_hours_end`, and `timezone`.
- System uses the contact's local timezone if available; falls back to campaign timezone.
- If an agent attempts to start a session outside calling hours, the system blocks dialling and shows a clear message.
- Campaign engine does not auto-dial outside calling hours even if a session is active.
- Industry standard floor: 8:00 AM – 9:00 PM local time (TCPA). System defaults to this range. Admin can restrict further but cannot exceed it.

### 4.4 Power Dialler Engine

- Agent joins a campaign session by clicking "Start Dialling".
- System automatically dials the next available contact from the campaign queue the moment the agent is free (previous call ended + disposition submitted or ACW timer expired).
- Dialling ratio: **1:1** (one call per agent at a time) — zero abandoned calls by design.
- Call is placed via Twilio Voice using the org's Twilio subaccount and the campaign's assigned number.
- If the contact does not answer, the system applies the configured retry rule and moves to the next contact.
- Agent can pause their own session (e.g., for a break) — system stops auto-dialling for that agent only.
- Agent can end their session at any time.
- **One active campaign session per agent at a time.** A campaign supports N agents drawing from the same shared queue. If an agent attempts to join a second campaign while already in one, the system blocks with the message: *"Leave your current campaign session first."*

### 4.5 Answering Machine Detection (AMD) & Voicemail Drop

- AMD is a **campaign-level opt-in toggle** — off by default.
- When enabled, Twilio AMD listens to the first 2–4 seconds of each call and classifies as human or machine.
- On machine detection: system auto-drops the campaign's pre-recorded voicemail message, sets disposition to `Voicemail Left`, and moves to the next contact. No agent action required.
- Admin uploads one voicemail audio recording per campaign (MP3 or WAV, max 60 seconds).
- UI displays a false-positive rate warning: *"AMD may occasionally misclassify a live person as voicemail. Review connect rates if you see unexpectedly low human answers."*
- AMD adds approximately 3–5 seconds of detection delay per unanswered call.

### 4.6 Disposition & After Call Work (ACW)

- After each call ends, the dialler pauses and presents the agent with a **Disposition screen** before the next call.
- Agent selects one disposition from a dropdown (configured per org by Admin). Default dispositions:
  - Interested
  - Not Interested
  - Callback Requested
  - Voicemail Left
  - No Answer
  - Busy
  - Wrong Number
  - DNC Request
- Agent can optionally add a short note (free text, max 500 characters).
- **Callback Requested flow**: When agent selects `Callback Requested`, a date + time picker appears. On submission, the system creates a Task in Konnexa's Tasks module linked to the contact and assigned to the agent. At the scheduled time, the contact is re-inserted into the campaign queue for that agent.
- **ACW Timer**: Configurable per campaign (default: 30 seconds). Timer counts down on screen. When it hits zero, the next call auto-dials. Agent can submit the disposition early to dial immediately.
- ACW is **mandatory** — the next call cannot start until disposition is logged or the timer expires. On timer expiry without submission, disposition is recorded as `No Disposition / Timer Expired`.
- Admin can add, edit, and remove disposition codes per org.

### 4.7 Retry Rules

- Admin and Supervisor can configure retry rules per campaign, per disposition:
  - e.g., *No Answer → retry after 60 min, max 3 attempts*
  - e.g., *Busy → retry after 5 min, max 5 attempts*
  - e.g., *Interested → do not retry*
- Contacts that have reached the max attempt count are marked `exhausted` and skipped.
- Retry scheduling respects calling hours — retries are only queued within the campaign's allowed hours.

### 4.8 Supervisor Monitoring

- Supervisor sees all active agent sessions in real-time.
- For any active call, Supervisor can activate one of three modes:
  - **Listen** — join silently; neither agent nor contact hears the supervisor.
  - **Whisper** — speak to the agent only; contact cannot hear.
  - **Barge** — join as a 3-way call; all three parties can speak.
- Supervisor can switch between modes during a single call.
- Only one supervisor can monitor a given call at a time.
- Implemented via **Twilio Conference** rooms — agent, contact, and supervisor are conferenced with appropriate participant permissions per mode.

### 4.9 Real-Time Dashboard (Supervisor / Admin)

Live view refreshed every 2–5 seconds via Server-Sent Events:

| Metric | Display |
|---|---|
| Agents online / in session / on call / in ACW / paused | Status table |
| Current call duration per agent | Live timer |
| Calls made today | Counter |
| Connect rate (answered / dialled) | Percentage |
| Average talk time | Minutes |
| Average ACW time | Seconds |
| Campaign progress (contacted / total) | Progress bar |
| Disposition breakdown | Bar chart |

### 4.10 Multi-Tenancy

- All campaign data, contact lists, DNC lists, dispositions, and call records are strictly org-scoped.
- Owner can view billing-level usage (calls made, minutes consumed) across all campaigns in the org.
- No cross-org data leakage at any layer — enforced at the API and database level.

---

## 5. Compliance Requirements

| Requirement | Implementation |
|---|---|
| TCPA calling hours | Enforced at engine level; non-configurable floor of 8 AM – 9 PM local time |
| DNC list | Org-level DNC scrubbed before every dial |
| In-call opt-out | Agent can flag DNC disposition; immediately blocks all future dials to that number |
| Abandoned call rate | Power dialler 1:1 ratio = 0% by design |
| AMD false positives | UI warning displayed; AMD is opt-in only |
| Audit trail | All calls logged with timestamp, number dialled, agent, campaign, disposition, and attempt number |

---

## 6. Non-Functional Requirements

- Real-time dashboard latency: < 5 seconds
- CSV upload: support up to 50,000 contacts per campaign
- Concurrent sessions: support 50 simultaneous agent sessions per org
- Call setup time (agent free → next dial initiated): < 3 seconds
- All call records stored in `calls` table; all webhook events in `webhook_events`

---

## 7. Out of Scope (Sprint 3)

- CRM integration (HubSpot, Salesforce) — future sprint
- Predictive / Preview dialler modes — future sprint
- National DNC registry API integration — org's responsibility at upload time
- SMS/WhatsApp campaigns — separate existing workflow
- Call recording playback in UI — recording URL stored, playback UI later
- Advanced reporting / analytics exports — future sprint

---

## 8. Sprint 3 Plan

### Backend Stories

| # | Story |
|---|---|
| B1 | Campaign voice type + session model — extend `campaigns` table; add `campaign_sessions`, `campaign_calls` tables |
| B2 | CSV upload endpoint + phone validation + DNC scrubbing — `POST /v1/campaigns/{id}/contacts/upload` |
| B3 | Org DNC list CRUD — `GET/POST/DELETE /v1/organizations/{id}/dnc` |
| B4 | Power dialler engine — Redis-backed queue per campaign; pop next contact on agent-free event |
| B5 | Calling hours enforcement — middleware check on dial; timezone-aware using contact's local timezone |
| B6 | Disposition + ACW API — `POST /v1/calls/{id}/disposition`; ACW timer state in Redis |
| B7 | Callback scheduling — on `Callback Requested` disposition, create Task via Tasks service; re-queue contact at scheduled time |
| B8 | Retry rule configuration + scheduler — per-disposition rules in DB; Azure Service Bus schedules retries |
| B9 | AMD integration — Twilio AMD on outbound calls; voicemail drop via `<Play>` TwiML on machine detection |
| B10 | Supervisor monitoring — Twilio Conference-based listen/whisper/barge; `POST /v1/calls/{id}/monitor` |
| B11 | Real-time agent status — SSE endpoint for dashboard feed; agent state in Redis |
| B12 | Campaign stats aggregation — live counters in Redis; persisted to DB on campaign pause/complete |

### Frontend Stories

| # | Story |
|---|---|
| F1 | Campaign list + create/edit form (name, agents, number, calling hours, AMD toggle, voicemail upload) |
| F2 | Contact list upload UI + DNC management (CSV drag-drop, validation errors inline, manual DNC add) |
| F3 | Agent dialler interface (contact info card, call controls, disposition dropdown, ACW countdown timer, callback datetime picker) |
| F4 | Supervisor real-time dashboard (agent status table, live metrics, listen/whisper/barge controls per active call) |
| F5 | Campaign detail + progress view (stats, disposition breakdown chart, contact list with per-contact status and attempt count) |

### Database Migrations

| # | Migration |
|---|---|
| M1 | Add `campaign_type` enum (`sms`, `whatsapp`, `voice`) to `campaigns` |
| M2 | Add `calling_hours_start`, `calling_hours_end`, `timezone`, `max_daily_attempts`, `amd_enabled` to `campaigns` |
| M3 | Add `campaign_sessions` table (`id`, `campaign_id`, `agent_id`, `org_id`, `status`, `started_at`, `ended_at`) |
| M4 | Add `campaign_calls` table (`id`, `session_id`, `campaign_id`, `contact_id`, `call_id`, `attempt_number`, `disposition`, `acw_note`, `created_at`) |
| M5 | Add `disposition_codes` table (`id`, `org_id`, `code`, `label`, `is_default`, `triggers_dnc`, `retry_after_minutes`, `max_retries`) |
| M6 | Add `dnc_entries` table (`id`, `org_id`, `phone`, `added_by`, `added_at`, `reason`) |
| M7 | Add `call_disposition` and `campaign_call_id` columns to `calls` table |

### Suggested Build Order

```
M1–M7  (migrations first)
  → B1  (campaign + session model)
  → B2 + B3  (contact upload + DNC)
  → B4 + B5  (dialler engine + hours enforcement)
  → B6 + B7  (disposition + ACW + callback)
  → B8  (retry rules)
  → B9  (AMD + voicemail drop)
  → B10 (supervisor monitoring)
  → B11 + B12 (real-time dashboard feed + stats)

F1 → F2 → F3 → F4 → F5  (frontend, parallel with backend after B1)
```

---

## 9. Open for Future Sprints

- CRM sync (HubSpot, Salesforce) — push call outcomes and dispositions automatically
- Predictive dialler mode — algorithm-driven multi-line dialling for high-volume teams
- National DNC registry API scrub — auto-scrub uploaded lists against the federal registry
- Voicemail drop library — multiple voicemail recordings per campaign (A/B testing)
- Advanced reporting — export to CSV, date-range filters, per-agent leaderboard
- Call recording playback — in-browser playback of Twilio recordings

---

*Sources: [Kixie Power Dialer Checklist](https://www.kixie.com/sales-blog/power-dialer-feature-checklist-for-2025-must-haves-for-modern-sales-teams/) · [JustCall Dialer Comparison](https://justcall.io/blog/power-dialer-vs-predictive-dialer.html) · [Talkdesk AMD Overview](https://support.talkdesk.com/hc/en-us/articles/9865745786267-Answering-Machine-Detection-AMD-Overview) · [Five9 Disposition Best Practices](https://five9consultant.com/five9-call-disposition-best-practices/) · [OnSIP Monitor/Whisper/Barge](https://www.onsip.com/voip-resources/smb-tips/call-monitoring-features-monitor-whisper-and-barge-explained) · [JustCall TCPA Guide](https://justcall.io/blog/know-about-automated-dialing-laws-before-calling.html)*
