# Konnexa Architecture

## Product boundary

Konnexa V1 is a multi-channel CPaaS — Voice, SMS, and WhatsApp on one platform. It is multi-tenant: each client organisation gets an isolated Twilio subaccount.

The primary data chain is:

```text
Organization -> Contact -> Conversation -> Message
                       -> Call
```

CRM work sits alongside that chain:

```text
Tasks, notes, assignments, templates, campaigns
```

## Locked stack

- Frontend: Next.js, TypeScript, Tailwind, shadcn-style components
- Backend: FastAPI, SQLAlchemy, Alembic, Pydantic
- CPaaS provider: Twilio (Voice, SMS, WhatsApp)
- Primary database: Azure Database for PostgreSQL
- Queue and async workflows: Azure Service Bus
- Cache, idempotency, rate limiting: Azure Managed Redis
- Hosting: Azure Container Apps
- Secrets: Azure Key Vault (stores Twilio subaccount credentials)
- Monitoring: Application Insights

## Domain modules

- Identity and tenancy: organizations, users, memberships
- CRM: contacts, contact channels, notes, tasks, tags, assignments
- Communication: conversations, messages, message events
- Voice: calls
- Templates and campaigns: templates, campaigns, campaign recipients
- Operations: channel accounts, webhook events, audit logs

## Twilio multi-tenancy

Each `Organization` maps to one Twilio subaccount. The `channel_accounts` table stores the `twilio_subaccount_sid` and phone numbers provisioned to that org. Auth tokens are never stored in the database — they live in Azure Key Vault referenced by a secret name.

## Channel types

| Value | Description |
|---|---|
| `whatsapp` | WhatsApp Business via Twilio |
| `sms` | SMS via Twilio |
| `voice` | PSTN inbound/outbound and in-browser WebRTC via Twilio Voice SDK |

## Design principles

- Contacts are the root entity — no vertical-specific fields at the core.
- Conversations are threads per channel; messages are events in a thread.
- Calls are first-class records, not a message type.
- Tasks have their own lifecycle — do not encode follow-up work in message status.
- Templates are reusable content; campaigns are executions.
- Raw Twilio webhook payloads are stored in `webhook_events` for audit and replay.
- Workflow logic belongs in services and workers, not table side effects.

