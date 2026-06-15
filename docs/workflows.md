# V1 Workflows

## Inbound message routing (WhatsApp / SMS)

1. Twilio delivers webhook to `/v1/webhooks/twilio`.
2. Match or create `contact` by channel value in `contact_channels`.
3. Open or reuse an active `conversation` for that channel type.
4. Store inbound `message` and raw `webhook_event`.
5. Assign conversation to an available agent through `assignments`.
6. Create a `task` when staff action is needed.

## Outbound message send

1. Agent composes message in inbox or campaign triggers it.
2. Create outbound `message` record with status `queued`.
3. Call Twilio Messages API via the org's subaccount credentials.
4. Update `message.status` from Twilio status callback.
5. Store delivery events in `message_events`.

## Inbound call handling

1. Twilio receives inbound call, delivers webhook to `/v1/webhooks/twilio/voice`.
2. Create `call` record with direction `inbound`.
3. Serve TwiML to enqueue or connect to an available agent.
4. On answer, update `call.status` to `in_progress`, set `answered_at`.
5. On complete, store `duration_seconds`, `recording_url`, and `ended_at`.
6. If no answer, create a missed-call follow-up `task`.

## Outbound call (click-to-call)

1. Agent clicks Call on a contact.
2. Create `call` record with direction `outbound`.
3. Use Twilio Voice REST API to initiate call from the org's number.
4. Connect agent via Twilio Voice JS SDK (WebRTC bridge).
5. On complete, update call record with duration and recording.

## Bulk template campaign (WhatsApp / SMS)

1. Staff selects audience using contact and tag filters.
2. Create `campaign` with selected `template`.
3. Materialize contacts into `campaign_recipients`.
4. Worker sends each recipient through the appropriate channel account.
5. Track delivery via `message_events` and update `campaign_recipients.status`.

## Missed call follow-up task

1. Inbound call reaches `no_answer` or `busy` terminal status.
2. Worker creates a `task` linked to the contact with priority `high`.
3. Task body references the call SID for context.


