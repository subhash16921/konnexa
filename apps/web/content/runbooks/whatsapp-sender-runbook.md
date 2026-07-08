<!-- SYNCED COPY — canonical source is docs/onboarding/whatsapp-sender-runbook.md; edit there and re-copy. -->
# WhatsApp Sender Runbook (Twilio + Meta)

Take a client org from zero to sending/receiving WhatsApp through their Konnexa
number. WhatsApp Business Platform requires Meta Business verification and a
registered sender — both happen through the Twilio Console against the org's
subaccount.

**Owner:** Konnexa staff; the client must complete Meta Business Manager steps
(business verification is in their name).

> ⚠️ **Dry-run status:** drafted 2026-07-07 from the Twilio WhatsApp
> self-service onboarding flow; Meta review UX changes frequently — verify on
> first live use and correct this document (Story 4.2 AC).

## Prerequisites

Client-side:

- [ ] Meta Business Manager account (business.facebook.com) with the client's
      business verified, or ready to verify: legal name, address, and a
      verification document (GST/CIN/utility bill matching the legal name)
- [ ] Client admin access to that Business Manager (they will click "Approve"
      on the Twilio connection request)
- [ ] Display name for WhatsApp (shown to end users; must relate to the
      business name — Meta rejects generic/brand-infringing names)

Konnexa-side:

- [ ] Org's Twilio subaccount active
- [ ] A voice+SMS-capable Indian number already on the subaccount (see
      number-procurement-india.md) **or** decide to use a non-Indian number
      for WhatsApp only (permitted — WhatsApp numbers don't need to be local)
- [ ] Org holds `whatsapp:inbound` / `whatsapp:outbound` entitlements

## Steps

1. Twilio Console → switch into the org's **subaccount** → Messaging →
   Senders → WhatsApp senders → "New WhatsApp Sender".
2. Choose the number. Note: a number used for WhatsApp keeps SMS/voice
   capability, but the WhatsApp registration ties it to ONE WABA.
3. Connect Meta: the wizard opens a Meta embedded signup — the CLIENT logs in
   with their Business Manager credentials and selects/creates the WhatsApp
   Business Account (WABA).
4. Set the display name + business category, submit.
5. **Meta review:** display-name approval is usually minutes–48h. Business
   verification (if not already done) is 1–14 days — chase the client to
   upload documents in Business Manager → Security Centre.
6. When the sender shows **Online** in Twilio Console, wire Konnexa:
   - Konnexa Settings → Phone numbers: number already assigned with the
     `whatsapp` channel (add it if missing).
   - Webhook is already pointed at `/v1/webhooks/twilio` by provisioning; for
     WhatsApp senders, set the sender's inbound webhook in Twilio Console →
     WhatsApp sender → Endpoint configuration to the same URL (shown in
     Settings → Phone numbers → "SMS / WhatsApp" webhook).
7. **Conversation-window note for the team:** outside the 24-hour customer
   service window, only APPROVED templates can be sent. Register templates:
   Twilio Console → Content Template Builder → submit for WhatsApp approval;
   mirror the approved name in Konnexa's template editor (*Provider template
   name* field).
8. Live test: send an inbound "hi" from a staff phone → confirm it lands in
   Konnexa Inbox; reply from Inbox → confirm delivery (inside the window).
9. Template test: fire a small campaign to 1–2 staff numbers using an
   approved template.

## Failure / retry paths

| Symptom | Likely cause | Action |
|---|---|---|
| Display name rejected | Doesn't match business / generic | Resubmit with the legal/trading name; add website evidence |
| Business verification stuck | Document name mismatch | Upload GST certificate matching Business Manager legal name exactly |
| Sender stuck "Pending" >48h | Meta review backlog | Raise Twilio support ticket from the subaccount |
| Inbound works, outbound template fails 63016 | Template not approved / name mismatch | Check Content Template status; fix *Provider template name* in Konnexa |
| Quality rating drops / messaging limits hit | User blocks/reports | Slow sends, improve opt-in; limits recover automatically |

## Done means

- [ ] Sender Online in Twilio Console
- [ ] Inbound + outbound verified end-to-end in Konnexa Inbox
- [ ] ≥1 approved template mirrored in Konnexa templates
- [ ] Client told about the 24h window + template rules (send them this doc's §7)
