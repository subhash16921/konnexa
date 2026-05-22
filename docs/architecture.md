# Konnexa Architecture

## Product boundary

Konnexa V1 is a WhatsApp-first communication CRM for dental clinics. The core is a generic CRM platform, with dental workflows layered on top.

It should not be modeled as messages only. The primary chain is:

```text
Organization -> Contact -> Conversation -> Message
```

CRM work sits alongside that chain:

```text
Tasks, notes, appointment status, assignments, templates, campaigns, campaign history
```

## Locked stack

- Frontend: Next.js, TypeScript, Tailwind, shadcn-style components
- Backend: FastAPI, SQLAlchemy, Alembic, Pydantic
- Primary database: Azure Database for PostgreSQL
- Queue and async workflows: Azure Service Bus
- Cache, idempotency, rate limiting: Azure Managed Redis
- Hosting: Azure Container Apps
- Secrets: Azure Key Vault
- Monitoring: Application Insights

## Domain modules

Generic core:

- Identity and tenancy: organizations, users, memberships
- CRM: contacts, contact channels, notes, tasks, tags, assignments
- Communication: conversations, messages, message events
- Templates and campaigns: templates, campaigns, campaign recipients
- Operations: channel accounts, webhook events, audit logs

Dental module:

- Appointments and appointment events
- Recall rules and recall instances
- Treatment follow-ups
- Dental contact profile fields

## Design principles

- Contacts are the generic root entity; patients are a dental interpretation.
- Conversations are threads; messages are individual events in a thread.
- Tasks are not message statuses; they have their own lifecycle.
- Templates are reusable content; campaigns are executions.
- Raw webhook payloads are stored for audit and debugging.
- Workflow logic belongs in services and workers, not table side effects.

