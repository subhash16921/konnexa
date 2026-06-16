# Konnexa Power Dialler — Technical Architecture

**Version:** 1.0 | **Date:** 2026-06-16 | **Sprint:** 3

---

## 1. Existing Patterns (what we follow)

- **Models**: `UUIDPrimaryKeyMixin` + `TimestampMixin` + `Base`, JSONB for flexible payloads
- **Routes**: FastAPI routers in `app/api/`, registered in `main.py`
- **Workers**: Azure Service Bus via `app/workers/service_bus.py`
- **Roles**: `Membership.role` is a `String(40)` — extend with `owner`, `admin`, `supervisor`, `agent`
- **Campaigns**: Already exist with `organization_id`, `status`, `template_id` — extend, not replace
- **CampaignRecipient**: Already has `contact_id`, `status`, `attempt_count` — extend

---

## 2. Database Schema

### 2a. Extend `campaigns` table

```sql
ALTER TABLE campaigns
  ADD COLUMN campaign_type            VARCHAR(20)   NOT NULL DEFAULT 'whatsapp',
  ADD COLUMN channel_account_id       UUID REFERENCES channel_accounts(id),
  ADD COLUMN calling_hours_start      TIME,
  ADD COLUMN calling_hours_end        TIME,
  ADD COLUMN campaign_timezone        VARCHAR(80),
  ADD COLUMN max_daily_attempts       INTEGER       NOT NULL DEFAULT 3,
  ADD COLUMN acw_timeout_seconds      INTEGER       NOT NULL DEFAULT 30,
  ADD COLUMN amd_enabled              BOOLEAN       NOT NULL DEFAULT FALSE,
  ADD COLUMN voicemail_recording_url  TEXT;
```

### 2b. Extend `campaign_recipients` table

```sql
ALTER TABLE campaign_recipients
  ADD COLUMN daily_attempt_count  INTEGER     NOT NULL DEFAULT 0,
  ADD COLUMN last_attempt_at      TIMESTAMPTZ,
  ADD COLUMN next_retry_at        TIMESTAMPTZ,
  ADD COLUMN is_dnc               BOOLEAN     NOT NULL DEFAULT FALSE;
```

### 2c. Extend `calls` table

```sql
ALTER TABLE calls
  ADD COLUMN agent_user_id     UUID REFERENCES users(id),
  ADD COLUMN campaign_call_id  UUID REFERENCES campaign_calls(id),
  ADD COLUMN conference_sid    VARCHAR(80),
  ADD COLUMN disposition       VARCHAR(40);
```

### 2d. New: `disposition_codes`

```
disposition_codes
─────────────────────────────────────────────────────────
id                UUID PK
organization_id   UUID FK organizations CASCADE
code              VARCHAR(40)   -- 'interested', 'callback', etc.
label             VARCHAR(100)  -- display label
is_default        BOOLEAN DEFAULT FALSE
triggers_dnc      BOOLEAN DEFAULT FALSE  -- auto-adds to DNC on select
retry_after_min   INTEGER NULL   -- NULL = do not retry
max_retries       INTEGER DEFAULT 0
sort_order        INTEGER DEFAULT 0
created_at, updated_at

INDEX: (organization_id)
```

### 2e. New: `dnc_entries`

```
dnc_entries
─────────────────────────────────────────────────────────
id                UUID PK
organization_id   UUID FK organizations CASCADE
phone             VARCHAR(40)   -- E.164 normalised
added_by_user_id  UUID FK users NULL
source            VARCHAR(40)   -- 'manual' | 'agent_flag' | 'csv_upload'
reason            VARCHAR(200) NULL
created_at, updated_at

UNIQUE: (organization_id, phone)
INDEX:  (organization_id, phone)
```

### 2f. New: `campaign_sessions`

```
campaign_sessions
─────────────────────────────────────────────────────────
id                UUID PK
organization_id   UUID FK organizations CASCADE
campaign_id       UUID FK campaigns CASCADE
agent_user_id     UUID FK users
status            VARCHAR(20)   -- 'active' | 'paused' | 'ended'
started_at        TIMESTAMPTZ
ended_at          TIMESTAMPTZ NULL
last_active_at    TIMESTAMPTZ
created_at, updated_at

INDEX:  (campaign_id, status)
INDEX:  (agent_user_id, status)
UNIQUE: (agent_user_id) WHERE status IN ('active', 'paused')  -- one session per agent
```

### 2g. New: `campaign_calls`

```
campaign_calls
─────────────────────────────────────────────────────────
id                     UUID PK
organization_id        UUID FK organizations CASCADE
campaign_id            UUID FK campaigns CASCADE
session_id             UUID FK campaign_sessions CASCADE
campaign_recipient_id  UUID FK campaign_recipients CASCADE
call_id                UUID FK calls NULL   -- set after Twilio initiates
attempt_number         INTEGER
disposition_code       VARCHAR(40) NULL
disposition_note       TEXT NULL
acw_started_at         TIMESTAMPTZ NULL
acw_completed_at       TIMESTAMPTZ NULL
scheduled_callback_at  TIMESTAMPTZ NULL     -- set when disposition = 'callback_requested'
created_at, updated_at

INDEX: (campaign_id, created_at)
INDEX: (session_id)
INDEX: (call_id)
```

---

## 3. Redis State Design

```
# Per-campaign contact queue (FIFO)
campaign:{campaign_id}:queue          → List<campaign_recipient_id>

# In-flight guard (prevents double-dial of same recipient)
campaign:{campaign_id}:inflight       → Set<campaign_recipient_id>

# Live campaign stats counters
campaign:{campaign_id}:stats          → Hash
    total | dialled | connected | pending | dnc_skipped | exhausted

# Agent session state (TTL = 8h)
agent:{user_id}:dialler               → Hash
    session_id | campaign_id | status | current_call_id | current_campaign_call_id
    status values: idle | dialling | on_call | acw | paused

# ACW countdown — key expiry triggers next dial
acw:{campaign_call_id}                → String "1"  (TTL = acw_timeout_seconds)

# Real-time dashboard pub/sub channel
CHANNEL: org:{org_id}:dashboard       → JSON event stream
```

---

## 4. Power Dialler Engine — Call Flow

```
[Agent] POST /v1/dialler/sessions
    → Validate: no existing active/paused session for agent
    → Validate: campaign is active, calling hours OK
    → Create campaign_session record (DB)
    → Set agent Redis state: status=idle
    → Return session

[Engine] _dial_next(session_id)
    → Check calling hours (contact timezone → campaign timezone fallback)
    → RPOP from campaign:{campaign_id}:queue
    → Skip if phone in DNC or daily_attempt_count >= max_daily_attempts
    → SADD campaign:{campaign_id}:inflight
    → Create campaign_call record (DB)
    → Set agent Redis state: status=dialling
    → Call Twilio API to initiate outbound call:
        client.calls.create(
            to=contact_phone,
            from_=campaign_number,
            url="{base_url}/v1/webhooks/twilio/dialler/twiml/{campaign_call_id}",
            status_callback="{base_url}/v1/webhooks/twilio/dialler/status",
            machine_detection="DetectMessageEnd" if amd_enabled else "Disable",
            async_amd=True,
            async_amd_status_callback="{base_url}/v1/webhooks/twilio/dialler/amd",
        )
    → Publish dashboard event: agent_dialling

[Twilio] GET/POST /v1/webhooks/twilio/dialler/twiml/{campaign_call_id}
    → Return TwiML to enqueue contact into Conference:
        <Response>
          <Dial>
            <Conference name="{conference_name}"
                        startConferenceOnEnter="true"
                        endConferenceOnExit="true"
                        waitUrl=""/>
          </Dial>
        </Response>
    → Agent browser (Voice SDK) connects to same conference via separate TwiML

[Twilio Webhook] POST /v1/webhooks/twilio/dialler/status (CallStatus=in-progress)
    → Create/update Call record in DB
    → Link call_id to campaign_call record
    → Update campaign_recipient: last_attempt_at, daily_attempt_count++
    → Set agent Redis state: status=on_call
    → INCR campaign stats: dialled++, connected++
    → Publish: call_started { agent_id, call_id, contact_name }

[Twilio Webhook] POST /v1/webhooks/twilio/dialler/amd  (AMD result)
    → If AnsweredBy in ('machine_end_beep', 'machine_end_silence') AND amd_enabled:
        → Add supervisor to conference with voicemail TwiML via Twilio Conferences API
        → OR: update call with <Play>{voicemail_recording_url}</Play>
        → Hang up contact leg after play
        → Auto-set campaign_call.disposition_code = 'voicemail_left'
        → Skip ACW, call _dial_next(session_id)
    → INCR stats: dialled++  (no connected increment)

[Twilio Webhook] POST /v1/webhooks/twilio/dialler/status (CallStatus=completed/no-answer/busy)
    → Update Call record: duration_seconds, ended_at, status
    → Set agent Redis state: status=acw, acw_started_at=now
    → Start ACW timer: SET acw:{campaign_call_id} "1" EX {acw_timeout_seconds}
    → Publish: call_ended { agent_id, duration_seconds }
    → (Frontend receives SSE event and shows disposition screen)

[Agent] POST /v1/dialler/calls/{campaign_call_id}/disposition
    body: { code, note, scheduled_callback_at? }
    → Validate: agent owns this campaign_call, ACW active
    → Update campaign_call: disposition_code, note, acw_completed_at=now
    → If triggers_dnc: INSERT dnc_entries, SET recipient.is_dnc=True
    → If code == 'callback_requested': create Task (contact_id, assigned_to=agent, due_at=scheduled_callback_at)
    → Apply retry rule from disposition_codes:
        If retry_after_min and attempt_number < max_retries:
            SET recipient.next_retry_at = now + retry_after_min
            re-push to queue after delay (Azure Service Bus scheduled message)
        Else: mark recipient status='exhausted'
    → DEL acw:{campaign_call_id}
    → SREM campaign:{campaign_id}:inflight
    → Set agent Redis state: status=idle
    → Call _dial_next(session_id)

[Redis Keyspace Notification] acw:{campaign_call_id} expired
    → Worker detects expiry
    → If campaign_call.disposition_code is NULL:
        → Set campaign_call.disposition_code = 'timer_expired'
    → Set agent Redis state: status=idle
    → Call _dial_next(session_id)
```

---

## 5. Supervisor Monitoring (Twilio Conference)

```
POST /v1/dialler/calls/{call_id}/monitor
body: { "mode": "listen" | "whisper" | "barge" }

→ Validate: supervisor role, call is in_progress, no existing monitor on this call
→ Fetch conference_sid from Call record
→ Add supervisor to conference via Twilio Participants API:

    listen:   muted=True,  coach=None
    whisper:  muted=False, coach={agent_call_participant_sid}
    barge:    muted=False, coach=None

→ Store supervisor_participant_sid on call record

PATCH /v1/dialler/calls/{call_id}/monitor
body: { "mode": "listen" | "whisper" | "barge" }
→ Update existing participant via Twilio API to change mode mid-call

DELETE /v1/dialler/calls/{call_id}/monitor
→ Remove supervisor participant from conference
```

---

## 6. Real-Time Dashboard (SSE)

```
GET /v1/dialler/dashboard/stream   (text/event-stream)
    → Auth: supervisor or admin only
    → Subscribe to Redis Pub/Sub: org:{org_id}:dashboard
    → Stream events:

Event schema (published on any state change):
  { "type": "agent_status",     "agent_id": "...", "status": "on_call",  "campaign_id": "..." }
  { "type": "call_started",     "agent_id": "...", "call_id": "...",     "contact_name": "..." }
  { "type": "call_ended",       "agent_id": "...", "duration_seconds": 92 }
  { "type": "stats_updated",    "campaign_id": "...", "dialled": 42,     "connected": 31 }
  { "type": "session_started",  "agent_id": "...", "campaign_id": "..." }
  { "type": "session_ended",    "agent_id": "...", "session_id": "..." }

GET /v1/dialler/dashboard
    → Returns snapshot: all active sessions + agent states + campaign stats
    → Reads from Redis hashes (sub-50ms response)
```

---

## 7. API Endpoints

```
# Campaign (extend existing campaigns router)
PATCH  /v1/campaigns/{id}                          -- add voice fields

# Contact list management
POST   /v1/campaigns/{id}/contacts/upload          -- CSV upload
GET    /v1/campaigns/{id}/contacts                 -- list with per-contact status

# DNC management
GET    /v1/organizations/{id}/dnc                  -- list entries
POST   /v1/organizations/{id}/dnc                  -- add single entry
DELETE /v1/organizations/{id}/dnc/{phone}          -- remove entry
POST   /v1/organizations/{id}/dnc/upload           -- CSV bulk upload

# Disposition codes
GET    /v1/organizations/{id}/disposition-codes
POST   /v1/organizations/{id}/disposition-codes
PATCH  /v1/organizations/{id}/disposition-codes/{code_id}
DELETE /v1/organizations/{id}/disposition-codes/{code_id}

# Agent session
POST   /v1/dialler/sessions                        -- join campaign, start dialling
PATCH  /v1/dialler/sessions/{id}                   -- pause | resume | end
GET    /v1/dialler/sessions/me                     -- current agent session state

# Dialler engine
POST   /v1/dialler/calls/{campaign_call_id}/disposition  -- submit disposition + ACW

# Supervisor
GET    /v1/dialler/dashboard                       -- snapshot
GET    /v1/dialler/dashboard/stream                -- SSE stream
POST   /v1/dialler/calls/{call_id}/monitor         -- start monitoring
PATCH  /v1/dialler/calls/{call_id}/monitor         -- change mode
DELETE /v1/dialler/calls/{call_id}/monitor         -- stop monitoring

# Twilio webhooks (extend existing webhooks router)
POST   /v1/webhooks/twilio/dialler/twiml/{campaign_call_id}   -- Conference TwiML
POST   /v1/webhooks/twilio/dialler/status                     -- call status callback
POST   /v1/webhooks/twilio/dialler/amd                        -- AMD result callback
```

---

## 8. Role Permissions

```python
# app/core/permissions.py
ROLE_HIERARCHY = {"owner": 4, "admin": 3, "supervisor": 2, "agent": 1, "staff": 1}

def require_role(*roles: str) -> Depends:
    # FastAPI dependency — checks membership.role against allowed list
```

| Endpoint | Allowed Roles |
|---|---|
| `POST /dialler/sessions` | agent, supervisor, admin, owner |
| `POST /dialler/calls/{id}/disposition` | agent, supervisor, admin, owner |
| `POST /dialler/calls/{id}/monitor` | supervisor, admin, owner |
| `GET /dialler/dashboard/stream` | supervisor, admin, owner |
| Campaign CRUD | admin, owner |
| DNC + Disposition config | admin, owner |
| Retry rules | admin, supervisor, owner |

---

## 9. New Files

```
Backend
├── app/models/dialler.py               DispositionCode, DNCEntry, CampaignSession, CampaignCall
├── app/api/dialler.py                  All dialler routes (sessions, disposition, monitoring, dashboard)
├── app/services/dialler.py             Engine: _dial_next, disposition logic, conference monitoring
├── app/workers/dialler_worker.py       ACW expiry listener (Redis keyspace), retry scheduler
├── app/core/permissions.py             Role hierarchy + require_role dependency
└── alembic/versions/202606160001_power_dialler.py

Frontend
├── app/campaigns/[id]/page.tsx         Campaign detail + progress view
├── app/campaigns/[id]/dialler/page.tsx Agent dialler interface
├── app/(supervisor)/dashboard/page.tsx Supervisor real-time dashboard
└── components/dialler/
    ├── DiallerInterface.tsx            Main call UI (contact card, controls)
    ├── DispositionPanel.tsx            Disposition dropdown + ACW countdown
    ├── AgentStatusTable.tsx            Live agent rows for supervisor
    ├── CampaignStatsBar.tsx            Progress bar + live metrics
    └── MonitorControls.tsx             Listen / Whisper / Barge buttons
```

---

## 10. Build Order

```
Week 1 — Foundation
  M1  Alembic migration (all new tables + column additions)
  B1  SQLAlchemy models: dialler.py
  B2  Campaign voice fields + validation (extend campaigns router)
  B3  CSV upload endpoint + phone normalisation + DNC scrubbing
  B4  DNC CRUD + Disposition codes CRUD
  F1  Campaign create/edit form (voice type + calling hours + AMD toggle)
  F2  CSV upload UI + DNC management page

Week 2 — Engine
  B5  Redis queue loader (populate queue on campaign activate)
  B6  Power dialler engine service (_dial_next, Twilio outbound call)
  B7  Twilio webhook handlers (TwiML, status, AMD)
  B8  Disposition + ACW endpoint + Task creation for callbacks
  B9  Retry rule application + Azure Service Bus retry scheduling
  F3  Agent dialler interface + disposition panel + ACW timer

Week 3 — Supervisor + Real-time
  B10 Twilio Conference monitoring (listen/whisper/barge)
  B11 SSE dashboard stream + Redis pub/sub publisher
  B12 Dashboard snapshot endpoint
  F4  Supervisor dashboard + monitor controls
  F5  Campaign detail + progress view
```

---

*Related: [power-dialer-prd.md](power-dialer-prd.md)*
