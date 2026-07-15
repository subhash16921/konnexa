# India Number Procurement Runbook (Twilio)

Get a usable Indian phone number (or the accepted alternative) onto a client
org's Twilio subaccount for voice and SMS. India is a **regulated market** —
local numbers are not instant-buy like US numbers, and inbound-SMS-capable
local numbers are effectively unavailable; plan around that.

**Owner:** Konnexa staff.

> ✅ **Dry-run status:** verified 2026-07-15 against the live PRD account
> (Customer Zero / CSK). Findings below (Story 4.2 AC). Re-verify the
> assisted-only status if Twilio announces self-serve India inventory.

## Dry-run findings (2026-07-15, PRD account)

- **India is NOT self-serve on Twilio.** `AvailablePhoneNumbers/IN` returns
  404 via the API and Console shows no India option in Buy a Number. Indian
  DIDs are provisioned through an **assisted process only**: open a support
  ticket with Twilio Sales/Support (see step 4).
- **Trust Hub approval is NOT the India regulatory bundle.** A Trust Hub
  Customer Profile (US A2P-oriented) does not satisfy India's requirements —
  the Regulatory Bundle in the Prerequisites section is a separate submission
  and still required.
- The Regulatory API's regulation object for IN returned **empty
  requirements**, consistent with assisted-only provisioning — the document
  checklist is confirmed during the support engagement, not by a self-serve
  form.
- **Number type: prefer *National* over city-specific *Local*** for a
  telecalling platform — one number works country-wide and avoids tying the
  client to a single city's identity.
- **Interim pattern validated:** US longcode (+1762…) on the PRD subaccount
  delivered SMS to Indian mobiles (2/2 `delivered` in Twilio logs) and
  completed outbound voice calls to India.

## Decide the shape first

| Need | Recommended setup |
|---|---|
| Outbound calls to India (dialler) | Any Twilio voice number works as caller ID is operator-assigned for India; buy a US/intl number OR procure an Indian DID for better answer rates |
| Inbound calls from India | Indian national/local DID (regulatory bundle required) |
| SMS to India (campaigns) | DLT route via alphanumeric header (see dlt-runbook.md) — the FROM is the DLT header, not a number |
| WhatsApp | Any number (see whatsapp-sender-runbook.md); doesn't need to be Indian |

Most sales-team orgs need: 1 Indian DID for inbound/outbound voice + DLT
header for SMS + that same (or any) number registered for WhatsApp.

## Prerequisites (regulatory bundle for Indian numbers)

Twilio requires an approved **Regulatory Bundle** + **Address** in the
subaccount before an Indian number can be provisioned:

- [ ] Client legal entity name + registered Indian address
- [ ] Proof of address (utility bill / bank statement ≤3 months, or GST cert)
- [ ] Authorized rep ID (PAN/passport/Aadhaar-masked as accepted by the form)
- [ ] Konnexa: access to the org's Twilio subaccount (Console → subaccount)

## Steps

1. Twilio Console → org subaccount → Phone Numbers → Regulatory Compliance →
   **Bundles** → create a bundle for country *India*, number type *Local* (or
   *National*), end-user type *Business*.
2. Attach documents + create the **Address** record with the client's
   registered address.
3. Submit bundle. **Timeline:** Twilio regulatory review typically 1–5
   working days; rejections state the failing document — fix and resubmit.
4. Open a ticket with Twilio Sales/Support requesting an Indian DID for the
   (sub)account — dry run confirmed there is **no self-serve inventory**
   (Console shows no India option; API 404s), so this step is always needed.
   Ask for: number type *National*, voice-capable, the target (sub)account
   SID, and an ETA in writing. Record the ticket number + actual lead time
   here on first completion.
5. Buy/assign the number INTO the subaccount, selecting the approved bundle +
   address.
6. Wire it in Konnexa: platform provisioning normally auto-configures webhooks
   for numbers bought through Konnexa; for a manually-bought number set:
   - Voice webhook → `{api_base_url}/v1/webhooks/twilio/voice` (POST)
   - Status callback → `{api_base_url}/v1/webhooks/twilio/status`
   (exact URLs shown in Konnexa Settings → Phone numbers)
7. In Konnexa Settings → Phone numbers → *Assign a number*: add the number
   with `voice` (+`sms` if applicable) channels.
8. Live test: inbound call from a staff mobile → rings an available agent in
   Konnexa; outbound click-to-call from a contact → connects, recording lands
   (if enabled), call visible in Calls screen.

## Interim pattern (while the bundle/inventory is pending)

Buy a US number (instant) on the subaccount for dialler/outbound testing and
WhatsApp registration; swap the caller workflows to the Indian DID when it
lands. Note: outbound calls to India from international numbers may see lower
answer rates and higher per-minute cost — set client expectations.

## Failure / retry paths

| Symptom | Likely cause | Action |
|---|---|---|
| Bundle rejected | Address/name mismatch | Documents must match the Address record exactly; resubmit |
| No Indian inventory in Console | Regional stock | Twilio support ticket; ask for ETA in writing |
| Number bought but calls fail with 21215 | Geo-permissions | Subaccount → Voice → Geo permissions → enable India |
| Inbound rings but no agent connects | No available agent / webhook wrong | Check agent availability status; verify voice webhook URL |
| High latency/one-way audio | Region routing | Set Twilio edge/region to `in1`/closest in the SDK config — verify current Konnexa setting |

## Done means

- [ ] Approved regulatory bundle + address on the subaccount
- [ ] Number live on the subaccount with correct webhooks
- [ ] Number assigned in Konnexa Settings with the right channels
- [ ] Inbound + outbound live-call test passed (note results in org notes)
