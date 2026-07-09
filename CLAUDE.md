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
- Contacts at the core — vertical-specific fields never leak into platform tables
- Conversations are threads; messages belong to conversations
- Tasks have their own lifecycle — do not hide follow-up work in message status
- Campaigns are executions; templates are reusable content
- Always store raw webhook payloads (`webhook_events`)
- Platform core = generic; target customers are SMB sales teams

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

Feature branches are always created from `main`. Each feature branch raises **separate PRs**
directly against DEV, SVT, and main in sequence. DEV and SVT are never promoted into each
other — they only ever receive code directly from feature branches.

```
main  (source of truth)
  │
  └── features/ID-<n>_your-feature   (cut from main)
        │
        ├── PR → DEV    ← PR validation triggers → on merge: CI builds → CD deploys to DEV
        │                  test in DEV, if ok ↓
        ├── PR → SVT    ← PR validation triggers → on merge: CI builds → CD deploys to SVT
        │                  test in SVT, if ok ↓
        └── PR → main   ← PR validation triggers → on merge: CI builds → CD deploys to PRD
```

Each environment builds its own image independently from the feature branch at merge time.
Two developers can have their feature branches merged to DEV simultaneously — SVT and main
are unaffected until each developer explicitly raises a PR against those branches.

### Rules
- **Always branch from `main`**: `git checkout main && git checkout -b features/ID-<n>_your-feature`
- **Branch naming**: the repo ruleset only allows creating `features/`, `releases/`, `hotfix/`, `bugfix/` branches with an `ID-<n>` prefix — e.g. `features/ID-29_add-sms-templates`. Plain `feature/…` is rejected on push.
- **Never commit directly** to `DEV`, `SVT`, or `main` — all changes go via PR
- **Never raise a PR from DEV → SVT or SVT → main** — always from the feature branch
- **PR validation**: triggers automatically on PR creation (lint + tests)
- **Merge to DEV**: triggers CI (Docker build + push to DEV ACR) then CD (deploy to DEV)
- **Merge to SVT**: triggers CI (Docker build + push to SVT ACR) then CD (deploy to SVT)
- **Merge to main**: triggers CI (Docker build + push to PRD ACR) then CD (deploy to PRD)

### Checklist for every new feature
1. `git checkout main && git pull`
2. `git checkout -b features/ID-<n>_<name>`
3. Develop and test locally
4. Push branch → open PR targeting `DEV` → merge → verify in DEV
5. Open PR from same branch targeting `SVT` → merge → verify in SVT
6. Open PR from same branch targeting `main` → merge → deployed to PRD

### Pipeline files
- `.github/workflows/pr-validate.yml` — path-filtered lint + test on PR
- `.github/workflows/ci.yml` — Docker build + push on merge to DEV/SVT/main
- `.github/workflows/cd.yml` — deploy from build manifest on CI success

## Related docs
- `docs/cicd-design.md` — CI/CD pipeline design, Azure OIDC setup, secrets
- `docs/infra-design.md` — Terraform strategy, backend state, module structure, next steps
