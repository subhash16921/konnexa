# Konnexa — Claude Code Context

## What this is
Multi-channel CPaaS (Communications Platform as a Service). Voice calling (PSTN + WebRTC), SMS, and WhatsApp on a single platform. Multi-tenant: each client organisation gets its own Twilio subaccount. Not vertical-specific — the core is generic.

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
- Azure Key Vault (secrets — including Twilio credentials)
- Application Insights (monitoring via OpenTelemetry)

## Twilio multi-tenancy
Each `Organization` gets one Twilio subaccount. Credentials (`account_sid`, `auth_token`) are stored in Azure Key Vault; only the `twilio_subaccount_sid` is stored in the database. Phone numbers are provisioned per org via the Twilio Numbers API.

## Domain model

```
Organization → Contact → Conversation → Message
                       → Call
                       → Tasks, Notes
```

### Modules
`organizations` `users` `memberships` `contacts` `contact_channels` `conversations` `messages` `message_events` `calls` `notes` `tasks` `tags` `contact_tags` `assignments` `templates` `campaigns` `campaign_recipients` `channel_accounts` `webhook_events` `audit_logs`

## Channel types
- `whatsapp` — WhatsApp Business via Twilio
- `sms` — SMS via Twilio
- `voice` — PSTN calls and in-browser WebRTC via Twilio Voice

## V1 workflows
1. Inbound message routing (WhatsApp / SMS)
2. Outbound message send
3. Inbound call handling (route to agent)
4. Outbound call (click-to-call)
5. Bulk template campaign (WhatsApp / SMS)
6. Missed call follow-up task

## V1 screens
Dashboard · Inbox · Contacts · Calls · Tasks · Templates · Campaigns · Settings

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
- Provider SDK: `twilio` Python library
- Run API: `uvicorn app.main:app --reload` from `apps/api/`
- Run web: `npm run dev` from `apps/web/`

## Branching strategy

Feature branches are always created from `main`. The promotion flow is:

```
feature/your-feature   (cut from main)
        │
        │  PR → DEV
        │  ├── PR validation triggers automatically (lint + tests)
        │  └── On merge → CI builds Docker images → CD deploys to DEV
        │
        │  PR → SVT  (from DEV after DEV validation)
        │  ├── PR validation triggers automatically
        │  └── On merge → CI builds Docker images → CD deploys to SVT
        │
        │  PR → main  (from SVT after SVT sign-off)
        │  ├── PR validation triggers automatically
        │  └── On merge → CI builds Docker images → CD deploys to PRD
```

### Rules
- **Always branch from `main`**: `git checkout main && git checkout -b feature/your-feature`
- **Branch naming**: `feature/`, `fix/`, `chore/` prefix — e.g. `feature/add-sms-templates`
- **Never commit directly** to `DEV`, `SVT`, or `main` — all changes go via PR
- **PR to DEV**: triggers `pr-validate.yml` (ruff + pytest for API changes, eslint + tsc for web changes)
- **Merge to DEV**: triggers `ci.yml` (Docker build + push to ACR) then `cd.yml` (deploy to DEV Container Apps)
- **Merge to SVT**: same CI/CD flow → deploys to SVT
- **Merge to main**: same CI/CD flow → deploys to PRD

### Keeping branches in sync
After merging to `main`, keep DEV and SVT up to date:
```bash
git push origin main:DEV main:SVT
```

### Pipeline files
- `.github/workflows/pr-validate.yml` — path-filtered lint + test on PR
- `.github/workflows/ci.yml` — Docker build + push on merge to DEV/SVT/main
- `.github/workflows/cd.yml` — deploy from build manifest on CI success

## Related docs
- `docs/cicd-design.md` — CI/CD pipeline design, Azure OIDC setup, secrets
- `docs/infra-design.md` — Terraform strategy, backend state, module structure, next steps
