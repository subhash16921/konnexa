# V1 Workflows

## New inquiry follow-up

1. Create or match `contact` by WhatsApp identity in `contact_channels`.
2. Open or reuse an active `conversation`.
3. Store inbound `message` and raw `webhook_event`.
4. Assign conversation or contact to staff through `assignments`.
5. Create a `task` when staff action is needed.

## Appointment reminder

1. Find upcoming `appointments`.
2. Select approved reminder `template`.
3. Create outbound `message` or campaign recipient execution.
4. Store provider status in `message_events`.
5. Update reminder-related task state when required.

## No-show follow-up

1. Appointment status changes to `no_show`.
2. Write `appointment_event`.
3. Create follow-up `task`.
4. Send no-show recovery template if consent and policy allow it.

## Treatment follow-up

1. Create `treatment_followups` after a treatment appointment.
2. Queue due follow-ups through Azure Service Bus.
3. Send template or create staff task depending on treatment rule.

## 6-month recall reminder

1. `recall_rules` define the interval and template.
2. Completed appointment creates or refreshes `recall_instances`.
3. Due recall instances feed campaign or task creation.

## Bulk template campaign

1. Staff selects a segment through contact, tag, appointment, or recall filters.
2. Create `campaign`.
3. Materialize selected contacts into `campaign_recipients`.
4. Send through the WhatsApp channel account.
5. Track delivery and replies through messages and message events.

