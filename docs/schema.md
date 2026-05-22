# Schema Notes

The initial schema lives in `apps/api/alembic/versions/202605230001_initial_domain_model.py`.

## Identity

- `organizations`: tenant root
- `users`: human users
- `memberships`: user membership, role, and tenant status

## CRM

- `contacts`: generic lead or patient record
- `contact_channels`: phone, WhatsApp, and future channel identities
- `contact_profiles_dental`: optional dental profile extension
- `notes`: staff-authored contact notes
- `tasks`: follow-up work with owner, status, priority, and due date
- `tags`, `contact_tags`: segmenting and filtering
- `assignments`: ownership for contacts, conversations, or tasks

## Communication

- `channel_accounts`: provider account configuration
- `conversations`: WhatsApp thread or future channel thread
- `messages`: inbound/outbound messages
- `message_events`: delivery, read, failure, and provider status events

## Templates and campaigns

- `templates`: reusable message content and provider template metadata
- `campaigns`: one execution against an audience
- `campaign_recipients`: per-contact execution and delivery history

## Dental

- `appointments`: booking state and appointment timing
- `appointment_events`: status transitions and audit trail
- `recall_rules`: recurring recall configuration such as 6-month cleaning
- `recall_instances`: due recall work for a contact
- `treatment_followups`: post-treatment follow-up work

## Operations

- `webhook_events`: raw provider payloads plus processing status
- `audit_logs`: cross-domain audit trail

