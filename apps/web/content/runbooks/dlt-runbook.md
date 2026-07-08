<!-- SYNCED COPY — canonical source is docs/onboarding/dlt-runbook.md; edit there and re-copy. -->
# DLT Registration Runbook (India SMS)

Take a client org from zero to DLT-compliant SMS sending. DLT (Distributed Ledger
Technology) registration is mandated by TRAI for all A2P SMS in India — without it,
operators filter/drop messages and Konnexa hard-blocks SMS campaign activation
(422 `dlt_template_unregistered`).

**Owner:** Konnexa staff, driven jointly with the client (the client's business
documents are required; registration is in the CLIENT's name — Konnexa acts as
the telemarketer/aggregator side).

> ⚠️ **Dry-run status:** steps drafted 2026-07-07 from the Vodafone Idea (VIL)
> and Jio DLT portal flows; portal UIs change — verify each step against the
> live portal on first use and correct this document (Story 4.2 AC).

## Prerequisites

Collect from the client before opening any portal:

- [ ] Business PAN card (entity PAN, not a director's personal PAN)
- [ ] GST certificate (or entity registration proof where GST-exempt)
- [ ] Certificate of Incorporation / Udyam registration (as applicable)
- [ ] Letter of Authorization (LOA) on client letterhead, signed + stamped,
      authorizing the registration (portal-specific templates — download from
      the chosen portal's help section)
- [ ] Authorized signatory's name, designation, email, and mobile number
- [ ] The exact sender header(s) wanted (3–6 chars, alphabetic, e.g. `KNNEXA`)
- [ ] The SMS template texts the client will send (with `{#var#}` placeholders)

Konnexa-side:

- [ ] Twilio subaccount active for the org (platform org detail → Twilio: active)
- [ ] Decide which operator portal to register on — registration on ONE portal
      propagates to all operators via the shared DLT ledger. Common picks:
      - Vodafone Idea: https://www.vilpower.in
      - Jio: https://trueconnect.jio.com
      - Airtel: https://dltconnect.airtel.in

## Part A — Principal Entity registration (once per client)

1. Open the chosen portal → "Entity Registration" → *As Principal Entity*.
2. Select entity type (Private Ltd / Proprietorship / etc.) and enter PAN, GST,
   and registered business details exactly as on the documents.
3. Upload PAN, GST certificate, and the signed LOA (PDF, usually ≤2MB each).
4. Pay the one-time registration fee (₹5,900 incl. GST at VIL as of drafting —
   verify current amount on the portal).
5. Submit. Note the acknowledgement number.
6. **Timeline:** approval typically 1–7 working days. Rejections arrive by
   email with a reason — fix and resubmit (common: LOA format mismatch,
   PAN/GST name mismatch).
7. On approval you receive the **Principal Entity ID** (19-digit).
8. **Record it in Konnexa:** platform-admin → org detail → Edit → *DLT entity
   ID* → save. (Informational; template-level gating is what enforces.)

## Part B — Header (Sender ID) registration

1. Portal → Headers → "Add Header" → type *Promotional* or *Transactional/
   Service* (match the client's use; sales outreach = Promotional unless
   opt-in service messages).
2. Enter the 6-char header (e.g. `KNNEXA`). Promotional headers must be
   numeric-prefixed per current TRAI rules on some operators — verify on the
   portal.
3. Submit; **timeline** 1–3 working days.
4. On approval, record the header string — it goes on each template
   (Konnexa template editor → *DLT header*).

## Part C — Template registration (per message)

1. Portal → Templates → "Add Content Template".
2. Category: match Part B header type. Choose *Text*.
3. Paste the template with variables as `{#var#}` — every dynamic value must
   be a variable; literal text must match what Konnexa sends byte-for-byte
   (mismatch = operator scrubbing).
4. Attach the approved header.
5. Submit; **timeline** usually same day–2 working days.
6. On approval copy the **DLT Template ID** (19-digit).
7. **Record it in Konnexa:** Templates → edit the SMS template → *DLT template
   ID* (+ *DLT header*) → save. Campaign activation now passes the gate.

## Part D — Twilio wiring

1. Twilio Console (org's subaccount) → Messaging → Senders → Alpha Sender /
   India DLT settings: register the Entity ID + Template IDs with Twilio
   (Twilio relays them to operators as your aggregator). See Twilio's "India
   DLT" guide — fields: PE ID, Template ID, Sender ID.
2. Send a live test SMS through Konnexa (Inbox → compose, SMS channel) to a
   staff Indian number; confirm delivery and correct sender header.

## Failure / retry paths

| Symptom | Likely cause | Action |
|---|---|---|
| Entity rejected | LOA/document mismatch | Re-download portal LOA template, re-sign, resubmit |
| Header rejected | Name clash / trademark | Try alternate spelling; attach trademark proof if owned |
| Template approved but SMS scrubbed | Sent text ≠ registered text | Diff character-by-character (incl. punctuation/spaces); re-register |
| Delivery fails only on one operator | Ledger sync lag | Wait 24h; then raise ticket on that operator's portal |
| Konnexa blocks activation despite registration | dlt_template_id not saved on the template | Fill the field in the template editor |

## Done means

- [ ] Entity ID recorded on the org (platform org detail)
- [ ] Header approved and recorded on each SMS template
- [ ] Every campaign template has its DLT template ID saved
- [ ] One live SMS delivered end-to-end and screenshotted in the org's notes
