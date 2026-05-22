# Konnexa — Claude Code Context

## What this is
WhatsApp-first communication CRM for dental clinics. Not a chatbot, not an EMR — a clinic communication system.

## Stack

**Backend** (`apps/api`)
- FastAPI 0.115 + Uvicorn
- SQLAlchemy 2.0 + Alembic (migrations in `apps/api/alembic/versions/`)
- Pydantic v2 + pydantic-settings
- psycopg (PostgreSQL driver)
- azure-servicebus, redis, azure-monitor-opentelemetry

**Frontend** (`apps/web`)
- Next.js 15 + React 19 + TypeScript 5.6
- Tailwind CSS 3.4 + shadcn/ui (Radix UI + CVA)

**Infrastructure**
- Azure Container Apps (hosting)
- Azure Database for PostgreSQL
- Azure Service Bus (async workflows)
- Azure Managed Redis (cache / idempotency / rate limit)
- Azure Key Vault (secrets)
- Application Insights (monitoring via OpenTelemetry)

## Domain model

```
Organization → Contact → Conversation → Message
                       → Tasks, Notes
                       → Appointments, Recalls, FollowUps
```

### Core modules (generic)
`organizations` `users` `memberships` `contacts` `contact_channels` `conversations` `messages` `message_events` `notes` `tasks` `tags` `contact_tags` `assignments` `templates` `campaigns` `campaign_recipients` `channel_accounts` `webhook_events` `audit_logs`

### Dental module (on top)
`appointments` `appointment_events` `recall_rules` `recall_instances` `treatment_followups`

## V1 workflows
1. New inquiry follow-up
2. Appointment booking status
3. Appointment reminder
4. No-show follow-up
5. Treatment follow-up
6. 6-month recall reminder
7. Bulk template campaign to selected patients

## V1 screens
Dashboard · Inbox · Patient detail · Tasks · Templates · Campaigns · Settings

## Architecture rules
- Contacts (not patients) at the core — dental-specific fields live in dental tables
- Conversations are threads; messages belong to conversations
- Tasks have their own lifecycle — do not hide follow-up work in message status
- Campaigns are executions; templates are reusable content
- Always store raw webhook payloads (`webhook_events`)
- Platform core = generic; GTM/workflows = dental-specific

## Repo layout
```
apps/api/      FastAPI backend
apps/web/      Next.js frontend
docs/          Architecture and schema docs
infra/         Infrastructure config
scripts/       Utility scripts
docker-compose.local.yml
```

## Dev notes
- Python 3.11+
- Linter: ruff (line-length 100)
- Run API: `uvicorn app.main:app --reload` from `apps/api/`
- Run web: `npm run dev` from `apps/web/`
