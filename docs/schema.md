# Schema Notes

The initial schema lives in `apps/api/alembic/versions/202605230001_initial_domain_model.py`.

## Identity

- `organizations`: tenant root; maps 1:1 to a Twilio subaccount
- `users`: human users (agents, admins)
- `memberships`: user membership, role, and status per org

## CRM

- `contacts`: generic contact record (lead, customer, prospect)
- `contact_channels`: phone number (sms/voice), WhatsApp number, and future channel identities
- `notes`: staff-authored contact notes
- `tasks`: follow-up work with owner, status, priority, and due date
- `tags`, `contact_tags`: segmenting and filtering contacts
- `assignments`: ownership for contacts, conversations, tasks, or calls

## Communication

- `channel_accounts`: Twilio subaccount + provisioned phone numbers per org and channel type
- `conversations`: message thread per contact per channel (whatsapp | sms | voice)
- `messages`: inbound/outbound text messages (WhatsApp and SMS)
- `message_events`: delivery, read, failure, and provider status events

## Voice

- `calls`: individual call records (inbound and outbound, PSTN and WebRTC)
  - Tracks direction, status, from/to numbers, duration, recording, and Twilio call SID
  - Links to contact and optionally to a conversation

## Templates and campaigns

- `templates`: reusable message content with provider template metadata (WhatsApp / SMS)
- `campaigns`: one broadcast execution against an audience
- `campaign_recipients`: per-contact execution and delivery history

## Operations

- `webhook_events`: raw Twilio payloads plus processing status
- `audit_logs`: cross-domain audit trail

